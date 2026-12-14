/**
 * 零依赖原生 SVG 交互式图表模块：
 * - renderTrendChart: 余额/电量折线图 + 阈值虚线 + 充值标记点 + 悬浮 Tooltip
 * - renderDailyChart: 每日消耗柱状图 + 悬浮 Tooltip
 */
(function (global) {
  function fmtTime(ts, showDate) {
    const d = new Date(ts * 1000);
    const mm = String(d.getMonth() + 1).padStart(2, "0");
    const dd = String(d.getDate()).padStart(2, "0");
    const hh = String(d.getHours()).padStart(2, "0");
    const mi = String(d.getMinutes()).padStart(2, "0");
    return showDate ? `${mm}-${dd} ${hh}:${mi}` : `${hh}:${mi}`;
  }

  function fmtFullTime(ts) {
    const d = new Date(ts * 1000);
    const y = d.getFullYear();
    const mm = String(d.getMonth() + 1).padStart(2, "0");
    const dd = String(d.getDate()).padStart(2, "0");
    const hh = String(d.getHours()).padStart(2, "0");
    const mi = String(d.getMinutes()).padStart(2, "0");
    return `${y}-${mm}-${dd} ${hh}:${mi}`;
  }

  function positionTooltip(wrap, tip, clientX, clientY) {
    const rect = wrap.getBoundingClientRect();
    let x = clientX - rect.left + 12;
    let y = clientY - rect.top - 12;
    tip.style.display = "block";
    if (x + tip.offsetWidth > rect.width - 6) {
      x = Math.max(4, clientX - rect.left - tip.offsetWidth - 12);
    }
    if (y < 4) y = 4;
    if (y + tip.offsetHeight > rect.height - 4) {
      y = Math.max(4, rect.height - tip.offsetHeight - 4);
    }
    tip.style.left = x + "px";
    tip.style.top = y + "px";
  }

  function renderTrendChart(container, historyData, mode) {
    const points = (historyData && historyData.points) || [];
    const filtered = mode === "kwh"
      ? points.filter(p => p.kwh !== null && p.kwh !== undefined)
      : points;

    if (filtered.length < 2) {
      const msg = filtered.length === 0
        ? "暂无历史记录，完成查询后将自动记录并绘制趋势图"
        : "已有 1 条记录，至少需要 2 条不同时间的检查记录才能绘制趋势曲线";
      container.innerHTML = `<div class="chart-empty">${msg}</div>`;
      return;
    }

    const W = 600, H = 220;
    const pad = { top: 16, right: 16, bottom: 28, left: 46 };
    const cw = W - pad.left - pad.right;
    const ch = H - pad.top - pad.bottom;

    const unit = mode === "kwh" ? "度" : "元";
    const vals = filtered.map(p => (mode === "kwh" ? Number(p.kwh) : Number(p.balance)));
    const threshold = mode === "balance" ? Number(historyData.thresholdYuan || 0) : null;

    let minV = Math.min(...vals);
    let maxV = Math.max(...vals);
    if (threshold !== null && threshold > 0) {
      minV = Math.min(minV, threshold);
      maxV = Math.max(maxV, threshold);
    }
    const spanV = maxV - minV;
    const padV = spanV > 0 ? spanV * 0.14 : Math.max(1, maxV * 0.2);
    minV = Math.max(0, minV - padV);
    maxV = maxV + padV;

    const minT = filtered[0].ts;
    const maxT = filtered[filtered.length - 1].ts;
    const spanT = Math.max(1, maxT - minT);
    const showDate = spanT > 20 * 3600;

    const sx = ts => pad.left + ((ts - minT) / spanT) * cw;
    const sy = v => pad.top + ch - ((v - minV) / (maxV - minV)) * ch;

    // Y 轴网格
    const yTicks = 4;
    let gridHtml = "";
    for (let i = 0; i <= yTicks; i++) {
      const v = minV + ((maxV - minV) * i) / yTicks;
      const y = sy(v).toFixed(1);
      gridHtml += `<line x1="${pad.left}" y1="${y}" x2="${W - pad.right}" y2="${y}" stroke="var(--chart-grid)" stroke-width="1"/>`;
      gridHtml += `<text x="${pad.left - 8}" y="${Number(y) + 4}" text-anchor="end" font-size="11" fill="var(--muted)">${v.toFixed(1)}</text>`;
    }

    // X 轴时间刻度
    const xCount = Math.min(4, filtered.length);
    let xTicksHtml = "";
    for (let i = 0; i < xCount; i++) {
      const t = minT + (spanT * i) / Math.max(1, xCount - 1);
      const x = sx(t).toFixed(1);
      xTicksHtml += `<text x="${x}" y="${H - 6}" text-anchor="${i === 0 ? "start" : i === xCount - 1 ? "end" : "middle"}" font-size="11" fill="var(--muted)">${fmtTime(t, showDate)}</text>`;
    }

    // 折线与面积渐变
    const coords = filtered.map((p, i) => [sx(p.ts), sy(vals[i])]);
    const linePts = coords.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
    const areaPath =
      `M ${coords[0][0].toFixed(1)},${(pad.top + ch).toFixed(1)} ` +
      coords.map(([x, y]) => `L ${x.toFixed(1)},${y.toFixed(1)}`).join(" ") +
      ` L ${coords[coords.length - 1][0].toFixed(1)},${(pad.top + ch).toFixed(1)} Z`;

    // 阈值虚线
    let thresholdHtml = "";
    if (threshold !== null && threshold >= minV && threshold <= maxV) {
      const ty = sy(threshold).toFixed(1);
      thresholdHtml =
        `<line x1="${pad.left}" y1="${ty}" x2="${W - pad.right}" y2="${ty}" stroke="var(--warn)" stroke-width="1.5" stroke-dasharray="5 4"/>` +
        `<text x="${W - pad.right}" y="${Number(ty) - 4}" text-anchor="end" font-size="11" fill="var(--warn)">阈值 ${threshold.toFixed(1)}元</text>`;
    }

    const strokeColor = mode === "kwh" ? "var(--accent)" : "var(--primary)";
    const gradId = "grad_" + mode + "_" + Math.random().toString(36).slice(2, 7);

    // 数据点圆点（默认全部显示；充值事件用更大的绿点突出）
    const rechargeMap = new Map();
    for (const r of (historyData.recharges || [])) {
      rechargeMap.set(r.ts, r);
    }
    let dotsHtml = "";
    let rechargeHtml = "";
    filtered.forEach((p, idx) => {
      const [cx, cy] = coords[idx];
      const r = rechargeMap.get(p.ts);
      if (r) {
        rechargeHtml += `<circle class="trend-dot trend-dot-recharge" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="4.5" fill="var(--success)" stroke="var(--surface)" stroke-width="1.5"/>`;
      } else {
        dotsHtml += `<circle class="trend-dot" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="3" fill="${strokeColor}" stroke="var(--surface)" stroke-width="1.5"/>`;
      }
    });

    container.innerHTML = `
      <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
        <defs>
          <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${strokeColor}" stop-opacity="0.26"/>
            <stop offset="100%" stop-color="${strokeColor}" stop-opacity="0.01"/>
          </linearGradient>
        </defs>
        ${gridHtml}
        ${xTicksHtml}
        <path d="${areaPath}" fill="url(#${gradId})"/>
        <polyline points="${linePts}" fill="none" stroke="${strokeColor}" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>
        ${thresholdHtml}
        ${dotsHtml}
        ${rechargeHtml}
        <line class="hover-line" x1="0" y1="${pad.top}" x2="0" y2="${pad.top + ch}" stroke="var(--muted)" stroke-width="1" stroke-dasharray="3 3" style="display:none"/>
        <circle class="hover-dot" cx="0" cy="0" r="5" fill="${strokeColor}" stroke="var(--surface)" stroke-width="2" style="display:none"/>
        <rect class="hit-area" x="${pad.left}" y="${pad.top}" width="${cw}" height="${ch}" fill="transparent"/>
      </svg>
      <div class="chart-tooltip"></div>
    `;

    const svg = container.querySelector("svg");
    const hit = container.querySelector(".hit-area");
    const hLine = container.querySelector(".hover-line");
    const hDot = container.querySelector(".hover-dot");
    const tip = container.querySelector(".chart-tooltip");

    hit.addEventListener("mousemove", ev => {
      const rect = svg.getBoundingClientRect();
      const svgX = ((ev.clientX - rect.left) / rect.width) * W;
      let best = 0;
      let bestDist = Infinity;
      for (let i = 0; i < coords.length; i++) {
        const d = Math.abs(coords[i][0] - svgX);
        if (d < bestDist) {
          bestDist = d;
          best = i;
        }
      }
      const p = filtered[best];
      const [cx, cy] = coords[best];
      hLine.setAttribute("x1", cx.toFixed(1));
      hLine.setAttribute("x2", cx.toFixed(1));
      hLine.style.display = "block";
      hDot.setAttribute("cx", cx.toFixed(1));
      hDot.setAttribute("cy", cy.toFixed(1));
      hDot.style.display = "block";

      const r = rechargeMap.get(p.ts);
      const lines = [
        `<strong>${fmtFullTime(p.ts)}</strong>`,
        `余额：${Number(p.balance).toFixed(2)} 元`,
      ];
      if (p.kwh !== null && p.kwh !== undefined) {
        lines.push(`电量：${Number(p.kwh).toFixed(2)} 度`);
      }
      if (r) {
        lines.push(`<span style="color:#4ade80">⚡ 检测到充值 +${Number(r.deltaYuan).toFixed(2)} 元</span>`);
      }
      tip.innerHTML = lines.join("<br>");
      positionTooltip(container, tip, ev.clientX, ev.clientY);
    });

    hit.addEventListener("mouseleave", () => {
      hLine.style.display = "none";
      hDot.style.display = "none";
      tip.style.display = "none";
    });
  }

  function renderDailyChart(container, daily, mode) {
    const items = (daily || []).filter(d => {
      const v = mode === "kwh" ? d.kwh : d.yuan;
      return v !== null && v !== undefined;
    });

    if (!items.length) {
      container.innerHTML = '<div class="chart-empty">暂无按日消耗数据（需至少两次有差值的检查）</div>';
      return;
    }

    // 最多展示最近 14 天，保持柱子清晰
    const slice = items.slice(-14);
    const W = 400, H = 220;
    const pad = { top: 18, right: 12, bottom: 28, left: 40 };
    const cw = W - pad.left - pad.right;
    const ch = H - pad.top - pad.bottom;
    const unit = mode === "kwh" ? "度" : "元";
    const vals = slice.map(d => Number(mode === "kwh" ? d.kwh : d.yuan));
    const maxV = Math.max(0.5, ...vals) * 1.15;

    const yTicks = 3;
    let gridHtml = "";
    for (let i = 0; i <= yTicks; i++) {
      const v = (maxV * i) / yTicks;
      const y = (pad.top + ch - (v / maxV) * ch).toFixed(1);
      gridHtml += `<line x1="${pad.left}" y1="${y}" x2="${W - pad.right}" y2="${y}" stroke="var(--chart-grid)" stroke-width="1"/>`;
      gridHtml += `<text x="${pad.left - 6}" y="${Number(y) + 4}" text-anchor="end" font-size="11" fill="var(--muted)">${v.toFixed(1)}</text>`;
    }

    const slot = cw / slice.length;
    const barW = Math.max(8, Math.min(28, slot * 0.58));
    const fillColor = mode === "kwh" ? "var(--accent)" : "var(--primary)";
    let barsHtml = "";
    slice.forEach((d, i) => {
      const v = vals[i];
      const bh = Math.max(2, (v / maxV) * ch);
      const x = pad.left + i * slot + (slot - barW) / 2;
      const y = pad.top + ch - bh;
      barsHtml += `<rect class="bar-item" data-idx="${i}" x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}" rx="4" fill="${fillColor}" opacity="0.85"/>`;
      if (slice.length <= 7 || i === 0 || i === slice.length - 1 || i % Math.ceil(slice.length / 5) === 0) {
        const label = d.date.slice(5);
        barsHtml += `<text x="${(x + barW / 2).toFixed(1)}" y="${H - 6}" text-anchor="middle" font-size="10" fill="var(--muted)">${label}</text>`;
      }
    });

    container.innerHTML = `
      <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
        ${gridHtml}
        ${barsHtml}
      </svg>
      <div class="chart-tooltip"></div>
    `;

    const tip = container.querySelector(".chart-tooltip");
    container.querySelectorAll(".bar-item").forEach(bar => {
      bar.addEventListener("mousemove", ev => {
        const d = slice[Number(bar.getAttribute("data-idx"))];
        const lines = [`<strong>${d.date}</strong>`, `消费：${Number(d.yuan).toFixed(2)} 元`];
        if (d.kwh !== null && d.kwh !== undefined) {
          lines.push(`耗电：${Number(d.kwh).toFixed(2)} 度`);
        }
        tip.innerHTML = lines.join("<br>");
        positionTooltip(container, tip, ev.clientX, ev.clientY);
      });
      bar.addEventListener("mouseleave", () => { tip.style.display = "none"; });
    });
  }

  global.UestcCharts = { renderTrendChart, renderDailyChart };
})(window);
