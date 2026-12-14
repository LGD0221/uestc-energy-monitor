#!/usr/bin/env python3
"""Smoke-test a packaged uestc-energy executable or onedir bundle in an isolated temp dir."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib import request


def _copy_target(target: Path, temp_dir: Path) -> Path:
    if target.is_file():
        copied = temp_dir / target.name
        shutil.copy2(target, copied)
        return copied
    raise FileNotFoundError(f"Executable not found: {target}")


def _copy_bundle(target: Path, temp_dir: Path) -> Path:
    bundle_dir = target.parent
    dest_dir = temp_dir / bundle_dir.name
    shutil.copytree(bundle_dir, dest_dir)
    return dest_dir / target.name


def run_smoke(exe_path: Path, is_onedir: bool) -> None:
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "src"))
    from uestc_energy import __version__

    with tempfile.TemporaryDirectory(prefix="uestc-smoke-", ignore_cleanup_errors=True) as tmp:
        tmp_path = Path(tmp)
        isolated_exe = _copy_bundle(exe_path, tmp_path) if is_onedir else _copy_target(exe_path, tmp_path)
        child_env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}

        # 1. version check
        ver = subprocess.run(
            [str(isolated_exe), "version"],
            cwd=str(tmp_path),
            env=child_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        if ver.returncode != 0:
            raise AssertionError(
                f"version exited {ver.returncode}: stdout={ver.stdout!r}, stderr={ver.stderr!r}"
            )
        expected = f"uestc-energy {__version__}"
        if expected not in (ver.stdout or ""):
            raise AssertionError(f"Expected {expected!r} in version output, got: {ver.stdout!r}")

        # 2. help check
        help_res = subprocess.run(
            [str(isolated_exe), "help"],
            cwd=str(tmp_path),
            env=child_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        if help_res.returncode != 0:
            raise AssertionError(
                f"help exited {help_res.returncode}: stdout={help_res.stdout!r}, stderr={help_res.stderr!r}"
            )
        if "uestc-energy" not in (help_res.stdout or ""):
            raise AssertionError(f"Unexpected help output: {help_res.stdout!r}")

        # 3. web mode startup + static assets + API bootstrap + graceful quit check
        proc = subprocess.Popen(
            [str(isolated_exe), "web", "--no-browser", "--port", "0"],
            cwd=str(tmp_path),
            env=child_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        try:
            url = ""
            deadline = time.monotonic() + 25.0
            lines: list[str] = []
            assert proc.stdout is not None
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    rest = proc.stdout.read()
                    raise RuntimeError(
                        f"Packaged web mode exited early ({proc.returncode}): {''.join(lines) + rest}"
                    )
                line = proc.stdout.readline()
                if line:
                    lines.append(line)
                    match = re.search(r"(http://127\.0\.0\.1:\d+/\?token=[A-Za-z0-9_-]+)", line)
                    if match:
                        url = match.group(1)
                        break
            if not url:
                raise TimeoutError(f"Timed out waiting for Web URL. Output: {''.join(lines)}")

            base_url, token = url.split("/?token=", 1)

            with request.urlopen(url, timeout=10) as resp:
                html = resp.read().decode("utf-8")
                if resp.status != 200 or "UESTC" not in html:
                    raise AssertionError(f"Unexpected index.html response: status={resp.status}")

            for asset in ("/static/styles.css", "/static/charts.js", "/static/app.js"):
                with request.urlopen(base_url + asset, timeout=10) as resp:
                    body = resp.read().decode("utf-8")
                    if resp.status != 200 or not body.strip():
                        raise AssertionError(f"Static asset check failed for {asset}: status={resp.status}")

            req = request.Request(
                base_url + "/api/bootstrap",
                headers={"X-Session-Token": token},
            )
            with request.urlopen(req, timeout=10) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                if payload.get("version") != __version__:
                    raise AssertionError(f"Bootstrap version mismatch: {payload.get('version')!r}")

            quit_req = request.Request(
                base_url + "/api/app/quit",
                data=b"{}",
                method="POST",
                headers={"X-Session-Token": token, "Content-Type": "application/json"},
            )
            with request.urlopen(quit_req, timeout=10) as resp:
                if resp.status != 200:
                    raise AssertionError(f"Unexpected quit status: {resp.status}")

            proc.wait(timeout=10)
            if proc.returncode != 0:
                raise AssertionError(f"Expected clean exit code 0, got {proc.returncode}")

            print(f"Smoke test passed for {exe_path} ({'onedir' if is_onedir else 'onefile'})")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path, help="Path to built executable")
    parser.add_argument("--onedir", action="store_true", help="Copy the whole bundle folder before testing")
    args = parser.parse_args()
    run_smoke(args.exe.resolve(), is_onedir=args.onedir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
