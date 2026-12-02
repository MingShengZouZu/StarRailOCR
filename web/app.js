(() => {
  const $ = (id) => document.getElementById(id);

  // 检测 Toolbox 内嵌态（CONTRACT.md §5.1 & §8.3）
  const isEmbedded = new URLSearchParams(location.search).get("embedded") === "1" || window.self !== window.top;
  if (isEmbedded) {
    document.documentElement.classList.add("sr-embedded");
    document.querySelector(".titlebar")?.classList.remove("pywebview-drag-region");
  } else {
    document.body.classList.add("desktop-frameless");
  }

  let currentMode = "full";
  let isRunning = false;
  let logsVisible = false;
  let pollTimer = null;
  let toastTimer = null;
  let lastStatus = null;
  let promptedSetup = false;

  function showToast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, 3000);
  }

  async function api(path, opts = {}) {
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...opts,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  function fmtNum(n) {
    if (n === null || n === undefined || Number.isNaN(Number(n))) return "--";
    return Number(n).toLocaleString("zh-CN");
  }

  function openSettings() {
    const hub = lastStatus?.hub || {};
    $("input-hub-root").value = hub.dataRoot || hub.suggestedRoot || "";
    const svcs = hub.services || {};
    const online = [];
    if (svcs.magicdata) online.push("StarRailMagicData");
    if (svcs.calc) online.push("StarRailCalc");
    $("settings-sync-info").textContent = online.length
      ? `当前已检测到 ${online.join(" / ")} 在线，可立即同步上次结果。`
      : "将上次扫描结果重新写入共享目录并推送到已打开的工具。";
    $("settings-modal").hidden = false;
  }

  function closeSettings() {
    $("settings-modal").hidden = true;
  }

  function renderStatus(st) {
    lastStatus = st;
    if (st.version) $("tb-version").textContent = `v${st.version}`;

    // 游戏状态（简洁展示，悬停看分辨率）
    const gw = st.gameWindow || {};
    const dotGame = $("dot-game");
    dotGame.className = "dot " + (gw.found ? "ok" : "warn");
    $("txt-game").textContent = gw.found ? "游戏已就绪" : "未检测到游戏";
    $("pill-game").title = gw.found
      ? `已检测到《崩坏：星穹铁道》（${gw.width}×${gw.height}），点击重新检测`
      : "暂未检测到游戏窗口，点击重新检测";

    // 管理员权限提示
    $("admin-notice").hidden = Boolean(st.isAdmin);

    // 首次未配置共享目录时，仅弹出一次设置框引导
    const hub = st.hub || {};
    if (!hub.configured && !promptedSetup) {
      promptedSetup = true;
      openSettings();
    }

    if (st.lastSummary) renderSummary(st.lastSummary);
  }

  function renderSummary(sum) {
    if (!sum) return;
    const st = sum.stamina || null;
    const inv = sum.inventory || null;

    if (st && st.power !== undefined) {
      $("val-power").textContent = `${st.power} / ${st.powerMax ?? 300}`;
      $("val-reserved").textContent = fmtNum(st.reservedPower);
      const fuel = st.fuel ?? 0;
      const fuelVal = st.fuelPowerValue ?? fuel * 60;
      $("val-fuel").textContent = `${fuel}（+${fmtNum(fuelVal)}）`;
      $("val-total-power").textContent = fmtNum(st.totalAvailablePower);
      $("val-jade").textContent = st.stellarJade !== undefined && st.stellarJade !== null
        ? fmtNum(st.stellarJade)
        : "--";
    }

    if (inv && inv.count !== undefined) {
      const creditText = inv.credits !== null && inv.credits !== undefined
        ? fmtNum(inv.credits)
        : "--";
      $("val-bag").textContent = `${inv.count} 种 / ${creditText}`;
    }

    const ts = inv?.updatedAt || st?.updatedAt;
    $("summary-meta").textContent = ts
      ? `更新于 ${ts.replace("T", " ").slice(0, 16)}`
      : "暂无记录";
  }

  function renderScanState(s) {
    isRunning = Boolean(s.running);

    const btn = $("btn-start");
    if (isRunning) {
      btn.classList.add("danger");
      $("btn-start-ico").textContent = "■";
      $("btn-start-txt").textContent = "停止扫描";
    } else {
      btn.classList.remove("danger");
      $("btn-start-ico").textContent = "✦";
      $("btn-start-txt").textContent = "一键开始扫描";
    }

    document.querySelectorAll(".mode-btn").forEach((b) => { b.disabled = isRunning; });
    $("btn-resync").disabled = isRunning;

    if (isRunning) {
      $("progress-title").textContent = s.statusText || "正在扫描…";
    } else if (s.exitCode === 0 && s.finishedAt) {
      $("progress-title").textContent = "扫描完成";
    } else if (s.exitCode === 130) {
      $("progress-title").textContent = "已停止";
    } else if (s.exitCode && s.exitCode !== 0) {
      $("progress-title").textContent = "扫描未完成，可展开日志查看原因";
    } else {
      $("progress-title").textContent = "等待开始";
    }

    const states = s.stepStates || {};
    document.querySelectorAll(".step-item").forEach((el) => {
      const idx = el.dataset.step;
      const st = states[idx] || "pending";
      el.className = "step-item" + (st !== "pending" ? ` ${st}` : "");
      const dot = el.querySelector(".step-dot");
      dot.textContent = st === "done" ? "✓" : (st === "failed" ? "!" : idx);
    });

    if (Array.isArray(s.logs)) {
      const box = $("log-box");
      const text = s.logs.join("\n");
      if (box.textContent !== text) {
        box.textContent = text;
        if (!box.hidden) box.scrollTop = box.scrollHeight;
      }
    }

    if (s.summary) renderSummary(s.summary);
  }

  async function refreshAll() {
    try {
      const [st, sc] = await Promise.all([api("/api/status"), api("/api/scan/state")]);
      renderStatus(st);
      renderScanState(sc);
      if (sc.running) startFastPoll();
    } catch (e) {
      showToast("刷新失败：" + e.message);
    }
  }

  function startFastPoll() {
    if (pollTimer) return;
    pollTimer = setInterval(async () => {
      try {
        const sc = await api("/api/scan/state");
        renderScanState(sc);
        if (!sc.running) {
          clearInterval(pollTimer);
          pollTimer = null;
          const st = await api("/api/status");
          renderStatus(st);
          if (sc.exitCode === 0) showToast("扫描完成");
        }
      } catch (_) {}
    }, 600);
  }

  // 模式切换
  document.querySelectorAll(".mode-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (isRunning) return;
      currentMode = btn.dataset.mode;
      document.querySelectorAll(".mode-btn").forEach((b) => b.classList.toggle("active", b === btn));
    });
  });

  // 开始 / 停止
  $("btn-start").addEventListener("click", async () => {
    if (isRunning) {
      try {
        await api("/api/scan/stop", { method: "POST" });
        showToast("正在停止…");
      } catch (e) {
        showToast("停止失败：" + e.message);
      }
      return;
    }

    try {
      await api("/api/scan/start", {
        method: "POST",
        body: JSON.stringify({ mode: currentMode }),
      });
      startFastPoll();
      const sc = await api("/api/scan/state");
      renderScanState(sc);
    } catch (e) {
      showToast("启动失败：" + e.message);
    }
  });

  // 日志折叠
  $("btn-toggle-logs").addEventListener("click", () => {
    logsVisible = !logsVisible;
    const box = $("log-box");
    box.hidden = !logsVisible;
    $("btn-toggle-logs").textContent = logsVisible ? "收起日志 ▴" : "查看日志 ▾";
    if (logsVisible) box.scrollTop = box.scrollHeight;
  });

  // 游戏状态点击重测
  $("pill-game").addEventListener("click", async () => {
    await refreshAll();
    showToast(lastStatus?.gameWindow?.found ? "已检测到游戏窗口" : "暂未检测到游戏窗口");
  });

  // 设置弹窗
  $("btn-settings").addEventListener("click", openSettings);
  $("btn-settings-close").addEventListener("click", closeSettings);
  $("settings-modal").addEventListener("click", (e) => {
    if (e.target === $("settings-modal")) closeSettings();
  });

  $("btn-hub-browse").addEventListener("click", async () => {
    try {
      const initialDir = $("input-hub-root").value.trim();
      // 遵循 CONTRACT.md §5.1：不强依赖 window.pywebview，统一走本地后端原生目录对话框
      const res = await api("/api/dialog/pick-folder", {
        method: "POST",
        body: JSON.stringify({ initialDir }),
      });
      if (res.path) $("input-hub-root").value = res.path;
    } catch (e) {
      showToast("打开目录选择器失败：" + e.message);
    }
  });

  $("btn-hub-save").addEventListener("click", async () => {
    const val = $("input-hub-root").value.trim();
    if (!val) {
      showToast("请先选择目录");
      return;
    }
    try {
      await api("/api/hub/root", { method: "POST", body: JSON.stringify({ dataRoot: val }) });
      closeSettings();
      showToast("已保存共享数据目录");
      await refreshAll();
    } catch (e) {
      showToast("保存失败：" + e.message);
    }
  });

  $("btn-resync").addEventListener("click", async () => {
    try {
      const res = await api("/api/sync", { method: "POST" });
      showToast(res.message || "同步完成");
      await refreshAll();
    } catch (e) {
      showToast("同步失败：" + e.message);
    }
  });

  // 窗口控制
  $("win-min").addEventListener("click", () => window.pywebview?.api?.minimize?.());
  $("win-close").addEventListener("click", () => window.pywebview?.api?.close?.());

  refreshAll();
  setInterval(() => {
    if (!isRunning) api("/api/status").then(renderStatus).catch(() => {});
  }, 5000);
})();
