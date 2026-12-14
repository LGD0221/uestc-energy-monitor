"""SQLite 历史电费持久化与统计引擎：记录历次查询、识别充值跳变、估算日均耗电与可用天数。"""

from __future__ import annotations

import contextlib
import csv
import io
import sqlite3
import threading
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from . import config

RANGE_SECONDS = {
    "24h": 24 * 3600,
    "7d": 7 * 86400,
    "30d": 30 * 86400,
    "all": 0,
}

# 相邻两条记录余额或电量正向跳变超过该阈值视为一次充值事件
RECHARGE_DELTA_THRESHOLD = 0.5


class HistoryStore:
    """基于标准库 sqlite3 的轻量历史记录存储与分析器。"""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.RLock()
        self._initialized_path: Path | None = None

    @property
    def path(self) -> Path:
        return self._path or config.history_path()

    def _connect(self) -> sqlite3.Connection:
        db_path = self.path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        if self._initialized_path != db_path:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS readings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts INTEGER NOT NULL,
                    username TEXT NOT NULL,
                    balance REAL NOT NULL,
                    kwh REAL,
                    room TEXT,
                    meter TEXT
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_readings_user_ts ON readings (username, ts)"
            )
            conn.commit()
            self._initialized_path = db_path
        return conn

    def record(
        self,
        username: str,
        balance: float,
        kwh: float | None = None,
        room: str | None = None,
        meter: str | None = None,
        ts: int | None = None,
    ) -> None:
        username = str(username or "").strip()
        if not username:
            return
        now = int(ts if ts is not None else time.time())
        with self._lock:
            with contextlib.closing(self._connect()) as conn:
                conn.execute(
                    "INSERT INTO readings (ts, username, balance, kwh, room, meter) VALUES (?, ?, ?, ?, ?, ?)",
                    (now, username, float(balance), None if kwh is None else float(kwh), room, meter),
                )
                conn.commit()

    def query(
        self,
        username: str,
        range_key: str = "7d",
        now: int | None = None,
    ) -> list[dict[str, Any]]:
        username = str(username or "").strip()
        if not username:
            return []
        span = RANGE_SECONDS.get(range_key, RANGE_SECONDS["7d"])
        cutoff = (int(now if now is not None else time.time()) - span) if span > 0 else 0
        with self._lock:
            with contextlib.closing(self._connect()) as conn:
                if cutoff > 0:
                    rows = conn.execute(
                        "SELECT ts, balance, kwh, room, meter FROM readings WHERE username = ? AND ts >= ? ORDER BY ts ASC, id ASC",
                        (username, cutoff),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT ts, balance, kwh, room, meter FROM readings WHERE username = ? ORDER BY ts ASC, id ASC",
                        (username,),
                    ).fetchall()
        return [
            {
                "ts": int(r["ts"]),
                "balance": float(r["balance"]),
                "kwh": None if r["kwh"] is None else float(r["kwh"]),
                "room": r["room"],
                "meter": r["meter"],
            }
            for r in rows
        ]

    @staticmethod
    def _compute_consumption(points: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], float, float | None, float]:
        """遍历有序序列，剔除充值正向跳变，返回 (recharges, daily_list, total_yuan, total_kwh, active_days)。"""
        recharges: list[dict[str, Any]] = []
        daily_yuan: dict[str, float] = defaultdict(float)
        daily_kwh: dict[str, float] = defaultdict(float)
        has_kwh_delta = False
        total_yuan = 0.0
        total_kwh = 0.0
        active_seconds = 0.0

        for prev, curr in zip(points, points[1:]):
            dt = curr["ts"] - prev["ts"]
            if dt <= 0:
                continue
            d_bal = curr["balance"] - prev["balance"]
            d_kwh = (
                curr["kwh"] - prev["kwh"]
                if curr.get("kwh") is not None and prev.get("kwh") is not None
                else None
            )

            # 检测充值跳变（余额或电量明显上升）
            if d_bal >= RECHARGE_DELTA_THRESHOLD or (d_kwh is not None and d_kwh >= RECHARGE_DELTA_THRESHOLD):
                recharges.append({
                    "ts": curr["ts"],
                    "prevBalance": round(prev["balance"], 2),
                    "newBalance": round(curr["balance"], 2),
                    "deltaYuan": round(max(0.0, d_bal), 2),
                    "deltaKwh": round(max(0.0, d_kwh), 2) if d_kwh is not None else None,
                })
                continue

            active_seconds += dt
            day_key = datetime.fromtimestamp(curr["ts"]).strftime("%Y-%m-%d")
            if d_bal < 0:
                spent = -d_bal
                total_yuan += spent
                daily_yuan[day_key] += spent
            else:
                daily_yuan.setdefault(day_key, daily_yuan[day_key])

            if d_kwh is not None and d_kwh < 0:
                used_kwh = -d_kwh
                total_kwh += used_kwh
                daily_kwh[day_key] += used_kwh
                has_kwh_delta = True

        all_days = sorted(set(daily_yuan.keys()) | set(daily_kwh.keys()))
        daily_list = [
            {
                "date": day,
                "yuan": round(daily_yuan.get(day, 0.0), 2),
                "kwh": round(daily_kwh[day], 2) if has_kwh_delta else None,
            }
            for day in all_days
        ]
        active_days = active_seconds / 86400.0
        return recharges, daily_list, total_yuan, (total_kwh if has_kwh_delta else None), active_days

    def analyze(
        self,
        username: str,
        threshold_yuan: float = 10.0,
        range_key: str = "7d",
        now: int | None = None,
    ) -> dict[str, Any]:
        """返回前端图表与 KPI 所需的完整分析结构。"""
        now_ts = int(now if now is not None else time.time())
        points = self.query(username, range_key=range_key, now=now_ts)
        recharges, daily_list, _, _, _ = self._compute_consumption(points)

        # 日均估算优先采用近 7 日窗口；若近 7 日不足 2 条则退回全部历史
        recent_7d = self.query(username, range_key="7d", now=now_ts)
        basis = recent_7d if len(recent_7d) >= 2 else self.query(username, range_key="all", now=now_ts)
        _, _, basis_yuan, basis_kwh, basis_days = self._compute_consumption(basis)

        latest = points[-1] if points else (basis[-1] if basis else None)
        avg_daily_yuan: float | None = None
        avg_daily_kwh: float | None = None
        est_days_left: float | None = None
        days_to_threshold: float | None = None

        # 至少跨度 1 小时（1/24 天）才做日均推算，避免短间隔噪声放大
        if basis_days >= (1.0 / 24.0) and basis_yuan > 0:
            avg_daily_yuan = round(basis_yuan / basis_days, 2)
            if basis_kwh is not None and basis_kwh > 0:
                avg_daily_kwh = round(basis_kwh / basis_days, 2)
            if latest is not None and avg_daily_yuan > 0:
                est_days_left = round(max(0.0, latest["balance"] / avg_daily_yuan), 1)
                margin = latest["balance"] - float(threshold_yuan)
                days_to_threshold = round(max(0.0, margin / avg_daily_yuan), 1)

        return {
            "username": username,
            "range": range_key,
            "thresholdYuan": float(threshold_yuan),
            "points": points,
            "recharges": recharges,
            "daily": daily_list,
            "summary": {
                "currentBalance": latest["balance"] if latest else None,
                "currentKwh": latest["kwh"] if latest else None,
                "lastCheckAt": latest["ts"] if latest else 0,
                "room": latest["room"] if latest else None,
                "meter": latest["meter"] if latest else None,
                "avgDailyYuan": avg_daily_yuan,
                "avgDailyKwh": avg_daily_kwh,
                "estimatedDaysLeft": est_days_left,
                "daysToThreshold": days_to_threshold,
                "totalPoints": len(points),
                "rechargeCount": len(recharges),
            },
        }

    def export_csv(self, username: str, range_key: str = "all", now: int | None = None) -> str:
        points = self.query(username, range_key=range_key, now=now)
        buf = io.StringIO()
        buf.write("\ufeff")  # UTF-8 BOM 避免 Excel 打开中文乱码
        writer = csv.writer(buf)
        writer.writerow(["时间", "学号", "余额(元)", "剩余电量(度)", "房间", "电表"])
        for pt in points:
            ts_str = datetime.fromtimestamp(pt["ts"]).strftime("%Y-%m-%d %H:%M:%S")
            writer.writerow([
                ts_str,
                username,
                f"{pt['balance']:.2f}",
                "" if pt["kwh"] is None else f"{pt['kwh']:.2f}",
                pt.get("room") or "",
                pt.get("meter") or "",
            ])
        return buf.getvalue()

    def backup_to(self, dest_path: Path) -> int:
        """使用 SQLite online backup API 导出一致的独立数据库文件（自动合入 WAL），返回记录条数。"""
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            with contextlib.closing(self._connect()) as src_conn:
                with contextlib.closing(sqlite3.connect(str(dest_path))) as dst_conn:
                    src_conn.backup(dst_conn)
                    row = dst_conn.execute("SELECT COUNT(*) FROM readings").fetchone()
                    return int(row[0]) if row else 0

    def import_from(self, src_path: Path) -> int:
        """从另一个 SQLite 历史库安全合入 readings（按 (ts, username) 去重），返回新增条数。"""
        with contextlib.closing(sqlite3.connect(str(src_path), timeout=10.0)) as src_conn:
            src_conn.row_factory = sqlite3.Row
            table = src_conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='readings'"
            ).fetchone()
            if not table:
                raise ValueError("历史数据库缺少 readings 表")
            rows = src_conn.execute(
                "SELECT ts, username, balance, kwh, room, meter FROM readings ORDER BY ts ASC, id ASC"
            ).fetchall()

        if not rows:
            return 0

        inserted = 0
        with self._lock:
            with contextlib.closing(self._connect()) as dst_conn:
                existing_keys = {
                    (int(r[0]), str(r[1]))
                    for r in dst_conn.execute("SELECT ts, username FROM readings").fetchall()
                }
                to_insert = []
                for r in rows:
                    key = (int(r["ts"]), str(r["username"]).strip())
                    if not key[1] or key in existing_keys:
                        continue
                    existing_keys.add(key)
                    to_insert.append((
                        key[0],
                        key[1],
                        float(r["balance"]),
                        None if r["kwh"] is None else float(r["kwh"]),
                        r["room"],
                        r["meter"],
                    ))
                if to_insert:
                    dst_conn.executemany(
                        "INSERT INTO readings (ts, username, balance, kwh, room, meter) VALUES (?, ?, ?, ?, ?, ?)",
                        to_insert,
                    )
                    dst_conn.commit()
                    inserted = len(to_insert)
        return inserted
