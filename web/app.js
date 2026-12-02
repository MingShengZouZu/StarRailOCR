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
  let updatePollTimer = null;
  let toastTimer = null;
  let lastStatus = null;
  let lastUpdateCheck = null;
  let releasePageUrl = "https://github.com/MingShengZouZu/StarRailOCR/releases/latest";
  let promptedSetup = false;

  function fmtBytes(n) {
    const v = Number(n || 0);
    if (v <= 0) return "--";
    if (v < 1024) return `${v} B`;
    if (v < 1024 * 1024) return `${(v / 1024).toFixed(1)} KB`;
    return `${(v / (1024 * 1024)).toFixed(2)} MB`;
  }

  function fmtSpeed(bps) {
    const v = Number(bps || 0);
    if (v <= 0) return "--";
    if (v < 1024) return `${v} B/s`;
    if (v < 1024 * 1024) return `${(v / 1024).toFixed(1)} KB/s`;
    return `${(v / (1024 * 1024)).toFixed(2)} MB/s`;
  }

  function effectiveEmbedded() {
    return Boolean(isEmbedded || lastStatus?.embedded);
  }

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

  function applyEmbeddedUpdateGuard() {
    const emb = effectiveEmbedded();
    $("update-actions").hidden = emb;
    $("embedded-update-tip").hidden = !emb;
    if (emb) {
      $("update-dot").hidden = true;
      $("update-progress-box").hidden = true;
      $("update-status-desc").textContent = "由 StarRailToolbox 统一管理版本与更新。";
    }
  }

  function renderUpdateProgress(p) {
    if (!p || p.stage === "idle") return;
    $("update-progress-box").hidden = false;
    $("dl-stage-label").textContent = p.stageLabel || p.stage;

    const indeterminate =
      p.stage === "connecting" ||
      p.stage === "verifying" ||
      p.stage === "extracting" ||
      (p.stage === "downloading" && (!p.totalBytes || p.totalBytes <= 0));

    const fill = $("dl-fill");
    fill.classList.toggle("indeterminate", indeterminate);
    const pct = Number(p.percent || 0);
    if (!indeterminate) {
      fill.style.width = `${Math.max(0, Math.min(100, pct))}%`;
      $("dl-percent").textContent = `${pct.toFixed(1)}%`;
    } else {
      $("dl-percent").textContent = p.stage === "connecting" ? "连接中" : (p.stage === "verifying" ? "校验中" : (p.stage === "extracting" ? "应用中" : "下载中"));
    }

    $("dl-bytes").textContent = p.totalBytes > 0
      ? `${fmtBytes(p.downloadedBytes)} / ${fmtBytes(p.totalBytes)}`
      : (p.downloadedBytes > 0 ? fmtBytes(p.downloadedBytes) : "-- / --");
    $("dl-speed").textContent = p.stage === "downloading" ? fmtSpeed(p.speedBps) : "--";
    $("dl-mirror").textContent = p.mirror || "--";

    const errEl = $("dl-error");
    if (p.error) {
      errEl.textContent = p.error;
      errEl.hidden = false;
    } else {
      errEl.hidden = true;
    }

    const active = ["connecting", "downloading", "verifying", "extracting"].includes(p.stage);
    $("btn-update-cancel").hidden = !active;
    $("btn-update-retry").hidden = p.stage !== "error";
    if (p.releaseUrl) releasePageUrl = p.releaseUrl;
    $("btn-open-release").hidden = !(p.stage === "error" || (lastUpdateCheck && lastUpdateCheck.hasUpdate && !lastUpdateCheck.hasPatch));
    $("btn-check-update").disabled = active;
    $("btn-apply-update").disabled = active;
  }

  function startUpdatePoll() {
    if (updatePollTimer) return;
    updatePollTimer = setInterval(async () => {
      try {
        const p = await api("/api/app/update-progress");
        renderUpdateProgress(p);
        if (p.done || p.stage === "done" || p.stage === "error") {
          clearInterval(updatePollTimer);
          updatePollTimer = null;
          if (p.done) {
            $("update-dot").hidden = true;
            showToast("更新已应用，请重启 StarRailOCR 生效");
          }
        }
      } catch (_) {}
    }, 250);
  }

  async function checkAppUpdate(silent = true) {
    if (effectiveEmbedded()) return;
    if (!silent) {
      $("btn-check-update").disabled = true;
      $("update-status-desc").textContent = "正在检查最新版本…";
    }
    try {
      const info = await api("/api/app/check-update");
      lastUpdateCheck = info;
      if (!info.ok) {
        if (!silent) $("update-status-desc").textContent = info.error || "检查更新失败";
        return;
      }
      if (info.hasUpdate) {
        $("update-dot").hidden = false;
        $("update-status-desc").textContent = info.hasPatch
          ? `发现新版本 v${info.latestVersion}（支持轻量增量更新）`
          : `发现新版本 v${info.latestVersion}（需下载完整绿色包）`;
        $("btn-apply-update").hidden = !info.hasPatch;
        if (info.releaseUrl) releasePageUrl = info.releaseUrl;
        $("btn-open-release").hidden = Boolean(info.hasPatch);
      } else {
        $("update-dot").hidden = true;
        $("btn-apply-update").hidden = true;
        $("btn-open-release").hidden = true;
        if (!silent) $("update-status-desc").textContent = `当前 v${info.currentVersion} 已是最新版本。`;
      }
    } catch (e) {
      if (!silent) $("update-status-desc").textContent = "检查更新失败：" + e.message;
    } finally {
      if (!silent) $("btn-check-update").disabled = false;
    }
  }

  async function triggerPatchUpdate(rotateMirror = false) {
    if (effectiveEmbedded()) {
      showToast("内嵌态请通过 StarRailToolbox 统一更新");
      return;
    }
    try {
      await api("/api/app/update", {
        method: "POST",
        body: JSON.stringify({ embedded: effectiveEmbedded(), rotateMirror }),
      });
      startUpdatePoll();
      const p = await api("/api/app/update-progress");
      renderUpdateProgress(p);
    } catch (e) {
      showToast(e.message || "启动更新失败");
    }
  }

  function openSettings() {
    const hub = lastStatus?.hub || {};
    $("input-hub-root").value = hub.dataRoot || hub.suggestedRoot || "";
    if (lastStatus?.version) $("update-cur-ver").textContent = `v${lastStatus.version}`;

    // §8.6 卡片 ②：展示 StarRailCore 底库版本与 core-meta 就绪徽章
    const core = hub.core || {};
    const badge = $("core-meta-badge");
    const hasCoreMeta = Boolean(core.packs?.["core-meta"] || core.hasCoreMeta);
    if (hasCoreMeta) {
      badge.textContent = core.version ? `Core v${core.version} · core-meta ✓` : "core-meta ✓";
      badge.classList.add("ok");
    } else {
      badge.textContent = "内置词典（Core 可选）";
      badge.classList.remove("ok");
    }

    const svcs = hub.services || {};
    const online = [];
    if (svcs.magicdata) online.push("StarRailMagicData");
    if (svcs.calc) online.push("StarRailCalc");
    $("settings-sync-info").textContent = online.length
      ? `已检测到 ${online.join(" / ")} 在线，可立即同步上次结果。`
      : "与生态内其他模块共享背包与开拓力数据（建议选非 C 盘）。";
    applyEmbeddedUpdateGuard();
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
    const tips = [];

    if (st && st.power !== undefined) {
      const pMax = st.powerMax ?? 300;
      const fuel = st.fuel ?? 0;
      const fuelVal = st.fuelPowerValue ?? fuel * 60;
      $("val-power").textContent = `${st.power}`;
      $("val-power-max").textContent = `/${pMax}`;
      $("val-reserved").textContent = fmtNum(st.reservedPower);
      $("val-fuel").textContent = `${fuel}`;
      $("val-jade").textContent = st.stellarJade !== undefined && st.stellarJade !== null
        ? fmtNum(st.stellarJade)
        : "--";
      tips.push(`折合可用总开拓力：${fmtNum(st.totalAvailablePower)}（含燃料 +${fmtNum(fuelVal)}）`);
    }

    if (inv && inv.count !== undefined) {
      const creditText = inv.credits !== null && inv.credits !== undefined
        ? fmtNum(inv.credits)
        : "--";
      $("val-bag").textContent = `${inv.count} 种 · ${creditText}`;
      tips.push(`养成材料 ${inv.count} 种 / 信用点 ${creditText}`);
    }

    const ts = inv?.updatedAt || st?.updatedAt;
    if (ts) tips.unshift(`上次 OCR 扫描：${ts.replace("T", " ").slice(0, 16)}`);
    $("resource-strip").title = tips.length ? tips.join("\n") : "暂无扫描记录";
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

  // 应用更新事件绑定（§5.4 & §8.6：禁止 WebView2 使用 target="_blank"，统一经后端 webbrowser.open）
  $("btn-check-update").addEventListener("click", () => checkAppUpdate(false));
  $("btn-apply-update").addEventListener("click", () => triggerPatchUpdate(false));
  $("btn-update-retry").addEventListener("click", () => triggerPatchUpdate(true));
  $("btn-update-cancel").addEventListener("click", async () => {
    try {
      await api("/api/app/update-cancel", { method: "POST", body: JSON.stringify({}) });
      showToast("已取消更新");
    } catch (_) {}
  });
  $("btn-open-release").addEventListener("click", async () => {
    try {
      await api("/api/open-url", { method: "POST", body: JSON.stringify({ url: releasePageUrl }) });
    } catch (e) {
      showToast("打开下载页失败：" + e.message);
    }
  });

  // 窗口控制
  $("win-min").addEventListener("click", () => window.pywebview?.api?.minimize?.());
  $("win-close").addEventListener("click", () => window.pywebview?.api?.close?.());

  function hydrateCoreResourceIcons() {
    // §8.6 图标两级标准：优先尝试加载 StarRailCore 底库原版图标，缺失时静默保留内置 16×16 单色线性 SVG
    document.querySelectorAll(".res-ico[data-core-icon]").forEach((slot) => {
      const iconId = slot.dataset.coreIcon;
      if (!iconId) return;
      const img = new Image();
      img.alt = "";
      img.onload = () => {
        slot.innerHTML = "";
        slot.appendChild(img);
      };
      img.src = `/api/core-icon/${encodeURIComponent(iconId)}.png`;
    });
  }

  hydrateCoreResourceIcons();
  applyEmbeddedUpdateGuard();
  refreshAll().then(() => {
    applyEmbeddedUpdateGuard();
    // 独立态延迟异步检查更新，严禁阻塞首屏渲染（§4.3 & §5.4）
    if (!effectiveEmbedded()) {
      setTimeout(() => checkAppUpdate(true), 2500);
    }
  });
  setInterval(() => {
    if (!isRunning) api("/api/status").then(renderStatus).catch(() => {});
  }, 5000);
})();
