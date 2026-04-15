(function () {
  const onDashboard = !!document.getElementById('videoFeed');
  const onUploadPage = !!document.getElementById('uploadForm');

  function setBadge(el, text, mode) {
    if (!el) return;
    el.textContent = text;
    el.classList.remove('ok', 'warning', 'error');
    if (mode) el.classList.add(mode);
  }

  function normalizeState(state) {
    var s = (state || '').toUpperCase();
    if (s === 'CRITICAL' || s === 'OVERFLOW') return 'CRITICAL';
    if (s === 'WARNING') return 'WARNING';
    return 'NORMAL';
  }

  function poolLabelToFeet(label) {
    switch ((label || '').toUpperCase()) {
      case 'EMPTY': return '0 ft';
      case 'NORMAL': return '0-1 ft';
      case 'WARNING': return '1-2 ft';
      case 'CRITICAL': return '2-3 ft';
      case 'OVERFLOW': return 'OVERFLOW';
      default: return '-- ft';
    }
  }

  function poolLabelToMeters(label) {
    switch ((label || '').toUpperCase()) {
      case 'EMPTY': return '0 m';
      case 'NORMAL': return '0-1 m';
      case 'WARNING': return '1-2 m';
      case 'CRITICAL': return '2-3 m';
      case 'OVERFLOW': return 'OVERFLOW';
      default: return '-- m';
    }
  }

  async function refreshVideoStatus() {
    const videoStatus = document.getElementById('videoStatus');
    const displayStatus = document.getElementById('displayStreamStatus');
    const aiStatus = document.getElementById('aiStreamStatus');
    if (!videoStatus) return;
    try {
      const r = await fetch('/video_status');
      const j = await r.json();
      setBadge(videoStatus, j.display_connected ? 'Display stream connected' : 'Display stream disconnected', j.display_connected ? 'ok' : 'error');
      if (displayStatus) displayStatus.textContent = j.display_connected ? 'Connected' : 'Disconnected';
      if (aiStatus) aiStatus.textContent = j.ai_connected ? 'Connected' : 'Disconnected';
    } catch (e) {
      setBadge(videoStatus, 'Stream status error', 'error');
    }
  }

  async function refreshAiCurrent() {
    const levelEl = document.getElementById('riverLevelText');
    if (!levelEl) return;
    try {
      const r = await fetch('/ai/current');
      const j = await r.json();
      const stateEl = document.getElementById('stateBadge');
      const liveAiStatus = document.getElementById('liveAiStatus');
      const liveAiBadge = document.getElementById('liveAiBadge');
      levelEl.textContent = j.display_text || 'No detected';
      const state = normalizeState(j.display_state || j.state || 'NORMAL');
      let mode = 'ok';
      if (state === 'WARNING') mode = 'warning';
      else if (state === 'CRITICAL') mode = 'error';
      setBadge(stateEl, state, mode);
      const meterEl = document.getElementById('riverLevelMeter');
      if (meterEl) {
        meterEl.textContent = poolLabelToMeters(j.display_text);
      }
      const liveActive = !!j.live_ai_enabled;
      if (liveAiStatus) liveAiStatus.textContent = liveActive ? 'Active' : 'Inactive';
      if (liveAiBadge) setBadge(liveAiBadge, liveActive ? 'ACTIVE' : 'INACTIVE', liveActive ? 'ok' : 'error');
      // --- AI Box overlay on San Juan River cam ---
      var cam1Box = document.getElementById('cam1AiBox');
      if (cam1Box) {
        var cam1AiMode = 'ai-ok';
        if (state === 'WARNING') cam1AiMode = 'ai-warning';
        else if (state === 'CRITICAL') cam1AiMode = 'ai-error';
        cam1Box.classList.remove('ai-ok', 'ai-warning', 'ai-error');
        cam1Box.classList.add(cam1AiMode);
        var cam1AiStateEl = document.getElementById('cam1AiState');
        var cam1AiLevelEl = document.getElementById('cam1AiLevel');
        var cam1AiConfEl = document.getElementById('cam1AiConf');
        if (cam1AiStateEl) cam1AiStateEl.textContent = state;
        if (cam1AiLevelEl) cam1AiLevelEl.textContent = poolLabelToMeters(j.display_text);
        if (cam1AiConfEl) cam1AiConfEl.textContent = (j.confidence_pct != null && j.confidence_pct > 0) ? j.confidence_pct.toFixed(1) + '%' : '--%';
      }
    } catch (e) {
      const stateEl = document.getElementById('stateBadge');
      setBadge(stateEl, 'NORMAL', 'ok');
    }
  }

  function initLiveButtons() {
    const startBtn = document.getElementById('liveStartBtn');
    const stopBtn = document.getElementById('liveStopBtn');
    if (startBtn) startBtn.addEventListener('click', async () => {
      startBtn.disabled = true;
      startBtn.textContent = 'Starting...';
      try {
        await fetch('/ai/live/start', { method: 'POST' });
        await refreshAiCurrent();
      } catch (e) {}
      startBtn.textContent = 'Start Live AI';
      startBtn.disabled = false;
    });
    if (stopBtn) stopBtn.addEventListener('click', async () => {
      stopBtn.disabled = true;
      stopBtn.textContent = 'Stopping...';
      try {
        await fetch('/ai/live/stop', { method: 'POST' });
        await refreshAiCurrent();
      } catch (e) {}
      stopBtn.textContent = 'Stop Live AI';
      stopBtn.disabled = false;
    });
  }

  function initUploadForm() {
    const form = document.getElementById('uploadForm');
    if (!form) return;
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const resultText = document.getElementById('uploadResultText');
      const stateText = document.getElementById('uploadState');
      const stateBadge = document.getElementById('uploadStateBadge');
      const err = document.getElementById('uploadError');
      const submitBtn = form.querySelector('button[type="submit"]');
      if (err) err.classList.add('hidden');
      if (submitBtn) { submitBtn.disabled = true; submitBtn.textContent = 'Analyzing...'; }
      const fd = new FormData(form);
      const confEl = document.getElementById('uploadConfidence');
      const modeEl = document.getElementById('uploadDetectionMode');
      const scoresWrap = document.getElementById('uploadScores');
      const scoresList = document.getElementById('uploadScoresList');
      try {
        const resp = await fetch('/ai/upload', { method: 'POST', body: fd });
        const j = await resp.json();
        if (!j.success) throw new Error(j.error || 'Upload failed');
        const state = normalizeState(j.display_state || j.state);
        let mode = 'ok';
        if (state === 'WARNING') mode = 'warning';
        else if (state === 'CRITICAL') mode = 'error';
        if (resultText) setBadge(resultText, j.display_text || 'No detected', mode);
        if (stateText) stateText.textContent = state;
        if (stateBadge) setBadge(stateBadge, state, mode);
        if (confEl) confEl.textContent = (j.confidence_pct != null) ? j.confidence_pct.toFixed(1) + '%' : '--';
        if (modeEl) modeEl.textContent = j.detection_mode || '--';
        if (scoresWrap && scoresList && j.all_scores && Object.keys(j.all_scores).length > 0) {
          scoresList.innerHTML = '';
          var sorted = Object.entries(j.all_scores).sort(function(a, b) { return b[1] - a[1]; });
          sorted.forEach(function(entry) {
            var div = document.createElement('div');
            var span = document.createElement('span');
            span.textContent = entry[0];
            var strong = document.createElement('strong');
            strong.textContent = entry[1].toFixed(1) + '%';
            if (entry[0] === j.display_text) strong.style.color = 'var(--primary)';
            div.appendChild(span);
            div.appendChild(strong);
            scoresList.appendChild(div);
          });
          scoresWrap.style.display = '';
        } else if (scoresWrap) {
          scoresWrap.style.display = 'none';
        }
      } catch (error) {
        if (resultText) setBadge(resultText, 'No detected', '');
        if (stateText) stateText.textContent = '--';
        if (stateBadge) setBadge(stateBadge, '--', '');
        if (confEl) confEl.textContent = '--';
        if (modeEl) modeEl.textContent = '--';
        if (scoresWrap) scoresWrap.style.display = 'none';
        if (err) { err.textContent = error.message; err.classList.remove('hidden'); }
      } finally {
        if (submitBtn) { submitBtn.disabled = false; submitBtn.textContent = 'Analyze Image'; }
      }
    });
  }

  function initRoiSelector() {
    const img = document.getElementById('videoFeed');
    const wrap = document.querySelector('.videoWrap');
    const selectBtn = document.getElementById('selectRoiBtn');
    const saveBtn = document.getElementById('saveRoiBtn');
    const clearBtn = document.getElementById('clearRoiBtn');
    const roiBox = document.getElementById('roiBox');
    const selection = document.getElementById('roiSelection');
    if (!img || !wrap) return;

    let armed = false;
    let drawing = false;
    let startX = 0, startY = 0, pendingRect = null;

    function wrapRect() { return wrap.getBoundingClientRect(); }
    function renderBox(rect, target) {
      if (!rect || rect.w <= 0 || rect.h <= 0) { target.classList.add('hidden'); return; }
      target.style.left = rect.x + 'px';
      target.style.top = rect.y + 'px';
      target.style.width = rect.w + 'px';
      target.style.height = rect.h + 'px';
      target.classList.remove('hidden');
    }
    async function loadSavedRoi() {
      try {
        const r = await fetch('/ai/roi/get');
        const roiData = await r.json();
        if (!roiData.enabled || !img.naturalWidth || !img.naturalHeight) { roiBox.classList.add('hidden'); return; }
        const refW = roiData.ref_w || img.naturalWidth;
        const refH = roiData.ref_h || img.naturalHeight;
        const sx = img.clientWidth / refW;
        const sy = img.clientHeight / refH;
        renderBox({ x: roiData.x * sx, y: roiData.y * sy, w: roiData.w * sx, h: roiData.h * sy }, roiBox);
      } catch (e) { roiBox.classList.add('hidden'); }
    }
    if (selectBtn) {
      selectBtn.addEventListener('click', () => {
        armed = true;
        drawing = false;
        pendingRect = null;
        selection.classList.add('hidden');
        if (saveBtn) saveBtn.disabled = true;
        selectBtn.textContent = 'Drag on image...';
      });
    }
    wrap.addEventListener('mousedown', (e) => {
      if (!armed) return;
      const rect = wrapRect();
      const x = e.clientX - rect.left;
      const y = e.clientY - rect.top;
      if (x < 0 || y < 0 || x > rect.width || y > rect.height) return;
      drawing = true;
      startX = x; startY = y;
      pendingRect = { x: startX, y: startY, w: 0, h: 0 };
      renderBox(pendingRect, selection);
      e.preventDefault();
    });
    window.addEventListener('mousemove', (e) => {
      if (!drawing || !pendingRect) return;
      const rect = wrapRect();
      const curX = Math.max(0, Math.min(rect.width, e.clientX - rect.left));
      const curY = Math.max(0, Math.min(rect.height, e.clientY - rect.top));
      const x = Math.min(startX, curX), y = Math.min(startY, curY), w = Math.abs(curX - startX), h = Math.abs(curY - startY);
      pendingRect = { x, y, w, h };
      renderBox(pendingRect, selection);
    });
    window.addEventListener('mouseup', () => {
      if (!drawing) return;
      drawing = false;
      armed = false;
      if (selectBtn) selectBtn.textContent = 'Select ROI';
      if (saveBtn) saveBtn.disabled = !(pendingRect && pendingRect.w > 10 && pendingRect.h > 10);
    });
    if (saveBtn) saveBtn.addEventListener('click', async () => {
      if (!pendingRect || !img.naturalWidth || !img.naturalHeight) return;
      const sx = img.naturalWidth / img.clientWidth;
      const sy = img.naturalHeight / img.clientHeight;
      const payload = { x: Math.round(pendingRect.x * sx), y: Math.round(pendingRect.y * sy), w: Math.round(pendingRect.w * sx), h: Math.round(pendingRect.h * sy), frame_w: img.naturalWidth, frame_h: img.naturalHeight };
      const resp = await fetch('/ai/roi/save', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      const j = await resp.json();
      if (j.success) {
        selection.classList.add('hidden');
        saveBtn.disabled = true;
        pendingRect = null;
        loadSavedRoi();
      } else {
        alert(j.error || 'Failed to save ROI');
      }
    });
    if (clearBtn) clearBtn.addEventListener('click', async () => {
      await fetch('/ai/roi/clear', { method: 'POST' });
      roiBox.classList.add('hidden');
      selection.classList.add('hidden');
      if (saveBtn) saveBtn.disabled = true;
      pendingRect = null; drawing = false; armed = false;
      if (selectBtn) selectBtn.textContent = 'Select ROI';
    });
    img.addEventListener('load', loadSavedRoi);
    window.addEventListener('resize', loadSavedRoi);
    loadSavedRoi();
  }



  function initUsbRoiSelector() {
    var img = document.getElementById('usbCam2Feed');
    var wrap = document.getElementById('usbCam2VideoWrap');
    var selectBtn = document.getElementById('usbSelectRoiBtn');
    var saveBtn = document.getElementById('usbSaveRoiBtn');
    var clearBtn = document.getElementById('usbClearRoiBtn');
    var roiBox = document.getElementById('usbRoiBox');
    var selection = document.getElementById('usbRoiSelection');
    if (!img || !wrap) return;

    var armed = false;
    var drawing = false;
    var startX = 0, startY = 0, pendingRect = null;

    function wrapRect() { return wrap.getBoundingClientRect(); }
    function renderBox(rect, target) {
      if (!rect || rect.w <= 0 || rect.h <= 0) { target.classList.add('hidden'); return; }
      target.style.left = rect.x + 'px';
      target.style.top = rect.y + 'px';
      target.style.width = rect.w + 'px';
      target.style.height = rect.h + 'px';
      target.classList.remove('hidden');
    }
    async function loadSavedUsbRoi() {
      try {
        var r = await fetch('/usb/roi/get');
        var roiData = await r.json();
        if (!roiData.enabled || !img.naturalWidth || !img.naturalHeight) { roiBox.classList.add('hidden'); return; }
        var refW = roiData.ref_w || img.naturalWidth;
        var refH = roiData.ref_h || img.naturalHeight;
        var sx = img.clientWidth / refW;
        var sy = img.clientHeight / refH;
        renderBox({ x: roiData.x * sx, y: roiData.y * sy, w: roiData.w * sx, h: roiData.h * sy }, roiBox);
      } catch (e) { roiBox.classList.add('hidden'); }
    }
    if (selectBtn) {
      selectBtn.addEventListener('click', function() {
        armed = true;
        drawing = false;
        pendingRect = null;
        selection.classList.add('hidden');
        if (saveBtn) saveBtn.disabled = true;
        selectBtn.textContent = 'Drag on image...';
      });
    }
    wrap.addEventListener('mousedown', function(e) {
      if (!armed) return;
      var rect = wrapRect();
      var x = e.clientX - rect.left;
      var y = e.clientY - rect.top;
      if (x < 0 || y < 0 || x > rect.width || y > rect.height) return;
      drawing = true;
      startX = x; startY = y;
      pendingRect = { x: startX, y: startY, w: 0, h: 0 };
      renderBox(pendingRect, selection);
      e.preventDefault();
    });
    window.addEventListener('mousemove', function(e) {
      if (!drawing || !pendingRect) return;
      var rect = wrapRect();
      var curX = Math.max(0, Math.min(rect.width, e.clientX - rect.left));
      var curY = Math.max(0, Math.min(rect.height, e.clientY - rect.top));
      var x = Math.min(startX, curX), y = Math.min(startY, curY), w = Math.abs(curX - startX), h = Math.abs(curY - startY);
      pendingRect = { x: x, y: y, w: w, h: h };
      renderBox(pendingRect, selection);
    });
    window.addEventListener('mouseup', function() {
      if (!drawing) return;
      drawing = false;
      armed = false;
      if (selectBtn) selectBtn.textContent = 'Select ROI';
      if (saveBtn) saveBtn.disabled = !(pendingRect && pendingRect.w > 10 && pendingRect.h > 10);
    });
    if (saveBtn) saveBtn.addEventListener('click', async function() {
      if (!pendingRect || !img.naturalWidth || !img.naturalHeight) return;
      var sx = img.naturalWidth / img.clientWidth;
      var sy = img.naturalHeight / img.clientHeight;
      var payload = { x: Math.round(pendingRect.x * sx), y: Math.round(pendingRect.y * sy), w: Math.round(pendingRect.w * sx), h: Math.round(pendingRect.h * sy), frame_w: img.naturalWidth, frame_h: img.naturalHeight };
      var resp = await fetch('/usb/roi/save', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      var j = await resp.json();
      if (j.success) {
        selection.classList.add('hidden');
        saveBtn.disabled = true;
        pendingRect = null;
        loadSavedUsbRoi();
      } else {
        alert(j.error || 'Failed to save ROI');
      }
    });
    if (clearBtn) clearBtn.addEventListener('click', async function() {
      await fetch('/usb/roi/clear', { method: 'POST' });
      roiBox.classList.add('hidden');
      selection.classList.add('hidden');
      if (saveBtn) saveBtn.disabled = true;
      pendingRect = null; drawing = false; armed = false;
      if (selectBtn) selectBtn.textContent = 'Select ROI';
    });
    img.addEventListener('load', loadSavedUsbRoi);
    window.addEventListener('resize', loadSavedUsbRoi);
    loadSavedUsbRoi();
  }


  function initCalibrationControls() {
    const img = document.getElementById('aiDebugPreview');
    const overlay = document.getElementById('aiCalibrationOverlay');
    const badge = document.getElementById('calibrationBadge');
    const selectedEl = document.getElementById('calibrationSelected');
    const pendingEl = document.getElementById('calibrationPending');
    const savedEl = document.getElementById('calibrationSaved');
    const saveBtn = document.getElementById('saveCalibrationBtn');
    const clearBtn = document.getElementById('clearCalibrationBtn');
    const markBtns = Array.from(document.querySelectorAll('.calib-mark-btn'));
    if (!img || !overlay || !saveBtn || !clearBtn || !markBtns.length) return;

    let selectedLevel = null;
    let pending = {};
    let savedKeys = [];

    function getRenderBox() {
      const rect = img.getBoundingClientRect();
      const naturalW = img.naturalWidth || rect.width;
      const naturalH = img.naturalHeight || rect.height;
      const scale = Math.min(rect.width / naturalW, rect.height / naturalH);
      const renderW = naturalW * scale;
      const renderH = naturalH * scale;
      const padX = (rect.width - renderW) / 2;
      const padY = (rect.height - renderH) / 2;
      return { rect, naturalW, naturalH, scale, renderW, renderH, padX, padY };
    }

    function renderMarkers() {
      overlay.innerHTML = '';
      const box = getRenderBox();
      const addMarker = (level, item, kind) => {
        if (!item || typeof item.x_norm !== 'number' || typeof item.y_norm !== 'number') return;
        const x = box.padX + (item.x_norm * box.renderW);
        const y = box.padY + (item.y_norm * box.renderH);
        const el = document.createElement('div');
        el.className = 'calib-marker ' + kind;
        el.style.left = x + 'px';
        el.style.top = y + 'px';
        el.textContent = String(level);
        const label = document.createElement('div');
        label.className = 'calib-marker-label';
        label.textContent = kind === 'saved' ? 'saved' : 'pending';
        el.appendChild(label);
        overlay.appendChild(el);
      };
      Object.entries(pending).forEach(([level, item]) => addMarker(level, item, 'pending'));
    }

    function renderState() {
      if (selectedEl) selectedEl.textContent = selectedLevel ? String(selectedLevel) : 'None';
      if (pendingEl) pendingEl.textContent = String(Object.keys(pending).length);
      if (savedEl) savedEl.textContent = savedKeys.length ? savedKeys.join(', ') : '--';
      markBtns.forEach((btn) => {
        btn.classList.toggle('active-calib', selectedLevel === btn.dataset.level);
        btn.classList.toggle('marked', Object.prototype.hasOwnProperty.call(pending, btn.dataset.level));
        btn.classList.toggle('saved-mark', savedKeys.includes(btn.dataset.level));
      });
      renderMarkers();
    }

    async function loadCalibration() {
      try {
        const r = await fetch('/ai/calibration/get');
        const j = await r.json();
        savedKeys = Object.keys(j.marks || {}).sort((a, b) => Number(b) - Number(a));
        setBadge(badge, j.enabled ? 'Calibrated' : 'Not calibrated', j.enabled ? 'ok' : 'warning');
        renderState();
      } catch (e) {
        setBadge(badge, 'Error', 'error');
      }
    }

    markBtns.forEach((btn) => {
      btn.addEventListener('click', () => {
        selectedLevel = btn.dataset.level;
        renderState();
      });
    });

    img.addEventListener('click', (e) => {
      if (!selectedLevel || !img.clientHeight || !img.clientWidth) return;
      const box = getRenderBox();
      const x = (e.clientX - box.rect.left) - box.padX;
      const y = (e.clientY - box.rect.top) - box.padY;
      if (x < 0 || y < 0 || x > box.renderW || y > box.renderH) return;
      pending[selectedLevel] = { x_norm: x / box.renderW, y_norm: y / box.renderH };
      renderState();
    });

    saveBtn.addEventListener('click', async () => {
      try {
        const resp = await fetch('/ai/calibration/save', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ points: pending })
        });
        const j = await resp.json();
        if (!resp.ok || !j.success) throw new Error(j.error || 'Save failed');
        pending = {};
        selectedLevel = null;
        await loadCalibration();
        refreshAiCurrent();
      } catch (err) {
        alert(err.message);
      }
    });

    clearBtn.addEventListener('click', async () => {
      pending = {};
      selectedLevel = null;
      savedKeys = [];
      await fetch('/ai/calibration/clear', { method: 'POST' });
      await loadCalibration();
      refreshAiCurrent();
    });

    img.addEventListener('load', renderMarkers);
    window.addEventListener('resize', renderMarkers);
    loadCalibration();
  }

  function refreshAiDebugPreview() {
    const img = document.getElementById('aiDebugPreview');
    if (!img) return;
    img.src = '/ai/debug/latest/raw?ts=' + Date.now();
  }

  async function refreshPtzStatus() {
    const badge = document.getElementById('ptzBadge');
    const text = document.getElementById('ptzStatusText');
    if (!badge || !text) return;
    try {
      const r = await fetch('/ptz/status');
      const j = await r.json();
      text.textContent = j.status || (j.connected ? 'PTZ connected' : 'PTZ not connected');
      setBadge(badge, j.connected ? 'Connected' : 'Not connected', j.connected ? 'ok' : 'warning');
    } catch (e) {
      text.textContent = 'PTZ status error';
      setBadge(badge, 'Error', 'error');
    }
  }

  function initPtzControls() {
    const connectBtn = document.getElementById('ptzConnectBtn');
    const stopBtn = document.getElementById('ptzStopBtn');
    const buttons = document.querySelectorAll('.ptz-btn[data-dir]');
    if (connectBtn) connectBtn.addEventListener('click', async () => { await fetch('/ptz/connect', { method: 'POST' }); refreshPtzStatus(); });
    if (stopBtn) stopBtn.addEventListener('click', async () => { await fetch('/ptz/stop', { method: 'POST' }); });
    buttons.forEach((btn) => {
      const dir = btn.dataset.dir;
      const start = async (e) => {
        e.preventDefault();
        await fetch('/ptz/move', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ direction: dir }) });
      };
      const stop = async () => { await fetch('/ptz/stop', { method: 'POST' }); };
      btn.addEventListener('mousedown', start);
      btn.addEventListener('mouseup', stop);
      btn.addEventListener('mouseleave', stop);
      btn.addEventListener('touchstart', start, { passive: false });
      btn.addEventListener('touchend', stop);
      btn.addEventListener('touchcancel', stop);
    });
  }

  async function refreshNetworkStatus() {
    const badge = document.getElementById('networkModeBadge');
    const modeText = document.getElementById('networkModeText');
    const ipText = document.getElementById('networkIpText');
    const connText = document.getElementById('networkActiveConnText');
    const savedText = document.getElementById('networkSavedRouterText');
    const notice = document.getElementById('networkHelperNotice');
    if (!badge) return;
    try {
      const r = await fetch('/network/status');
      const j = await r.json();
      const status = j.wifi_status || (j.connected ? 'CONNECTED' : 'DISCONNECTED');
      setBadge(badge, status, j.connected ? 'ok' : 'error');
      if (modeText) modeText.textContent = status;
      if (ipText) ipText.textContent = j.ip || '--';
      if (connText) connText.textContent = j.active_connection || '--';
      if (savedText) savedText.textContent = j.router_ssid || '--';
      if (notice) {
        if (j.helper_installed) {
          notice.textContent = j.message || 'This system uses router Wi‑Fi only. Use Scan Wi‑Fi to connect and save a network profile.';
        } else {
          notice.textContent = 'Wi‑Fi helper scripts are not installed. The Scan/Reconnect buttons will not work until the earlier network scripts are installed.';
        }
      }
    } catch (e) {
      setBadge(badge, 'ERROR', 'error');
      if (modeText) modeText.textContent = 'Error';
      if (ipText) ipText.textContent = '--';
      if (connText) connText.textContent = '--';
    }
  }

  function initNetworkControls() {
    const routerBtn = document.getElementById('switchRouterBtn');
    const refreshBtn = document.getElementById('refreshNetworkBtn');
    const scanBtn = document.getElementById('scanWifiBtn');
    const connectBtn = document.getElementById('connectRouterBtn');
    const select = document.getElementById('routerScanList');
    const password = document.getElementById('routerPasswordField');
    const notice = document.getElementById('networkHelperNotice');

    async function doAction(url, label, body) {
      if (notice) notice.textContent = label + '...';
      try {
        const opts = { method: 'POST' };
        if (body) {
          opts.headers = { 'Content-Type': 'application/json' };
          opts.body = JSON.stringify(body);
        }
        const resp = await fetch(url, opts);
        const j = await resp.json();
        if (!resp.ok || !j.success) throw new Error(j.error || 'Operation failed');
        if (j.saved_ssid && password) password.value = '';
        if (notice) notice.textContent = label + ' complete. Refreshing Wi‑Fi status...';
        await refreshNetworkStatus();
      } catch (err) {
        if (notice) notice.textContent = err.message;
      }
    }

    async function scanWifi() {
      if (notice) notice.textContent = 'Scanning nearby Wi‑Fi networks...';
      try {
        const resp = await fetch('/network/scan', { method: 'POST' });
        const j = await resp.json();
        if (!resp.ok || !j.success) throw new Error(j.error || 'Scan failed');
        if (select) {
          select.innerHTML = '';
          if (!j.networks || !j.networks.length) {
            const opt = document.createElement('option');
            opt.value = '';
            opt.textContent = 'No networks found';
            select.appendChild(opt);
          } else {
            const placeholder = document.createElement('option');
            placeholder.value = '';
            placeholder.textContent = 'Choose a network';
            select.appendChild(placeholder);
            j.networks.forEach((net) => {
              const opt = document.createElement('option');
              opt.value = net.ssid;
              let label = net.ssid;
              if (net.signal !== undefined && net.signal !== '') label += ` (${net.signal}%)`;
              if (net.security) label += ` • ${net.security}`;
              if (net.active) label += ' • current';
              opt.textContent = label;
              if (net.ssid && document.getElementById('networkSavedRouterText') && document.getElementById('networkSavedRouterText').textContent === net.ssid) {
                opt.selected = true;
              }
              select.appendChild(opt);
            });
          }
        }
        if (notice) notice.textContent = `Scan complete. ${j.networks.length} network(s) found.`;
      } catch (err) {
        if (notice) notice.textContent = err.message;
      }
    }

    if (scanBtn) scanBtn.addEventListener('click', scanWifi);
    if (connectBtn) connectBtn.addEventListener('click', () => {
      const ssid = select ? select.value.trim() : '';
      const pwd = password ? password.value : '';
      if (!ssid) {
        if (notice) notice.textContent = 'Choose an SSID first.';
        return;
      }
      doAction('/network/connect', `Saving and connecting to ${ssid}`, { ssid: ssid, password: pwd });
    });
    if (routerBtn) routerBtn.addEventListener('click', () => doAction('/network/reconnect', 'Reconnecting to saved Wi‑Fi'));
    if (refreshBtn) refreshBtn.addEventListener('click', refreshNetworkStatus);
  }

  // ── USB Camera support ──

  let _knownUsbIndices = new Set();

  function _createUsbCameraCard(cam, cameraNumber) {
    const idx = cam.device_index;
    const wrapper = document.createElement('div');
    wrapper.className = 'usb-cam-layout';
    wrapper.id = 'usbCam-' + idx;
    wrapper.innerHTML =
      "<div class='usb-cam-video'>" +
        "<div class='card-head'>" +
          "<h2>Live Camera " + cameraNumber + "</h2>" +
          "<div id='usbStatus-" + idx + "' class='badge'>" + (cam.connected ? 'Connected' : 'Disconnected') + "</div>" +
        "</div>" +
        "<div class='videoWrap'>" +
          "<img id='usbFeed-" + idx + "' src='/usb/" + idx + "/feed' alt='Live Camera " + cameraNumber + "' />" +
        "</div>" +
      "</div>" +
      "<div class='usb-cam-detection'>" +
        "<div class='card-head'>" +
          "<h2>Current Detection</h2>" +
        "</div>" +
        "<div class='state-banner' id='usbBanner-" + idx + "'>" +
          "<div class='state-info'>" +
            "<div class='state-label'>Detected River Level</div>" +
            "<div id='usbLevelText-" + idx + "' class='state-value badge'>No detected</div>" +
            "<div id='usbStateBadge-" + idx + "' class='badge state-badge-inline'>--</div>" +
          "</div>" +
        "</div>" +
        "<div class='metric'>" +
          "<div class='metric-label'>Water Level</div>" +
          "<div id='usbLevelMeter-" + idx + "' class='metric-value'>-- ft</div>" +
        "</div>" +
      "</div>";
    return wrapper;
  }

  function _updateUsbCard(cam) {
    var idx = cam.device_index;
    var statusEl = document.getElementById('usbStatus-' + idx);
    if (statusEl) {
      setBadge(statusEl, cam.connected ? 'Connected' : 'Disconnected', cam.connected ? 'ok' : 'error');
    }
  }

  async function _refreshUsbDetection(idx) {
    try {
      var r = await fetch('/usb/' + idx + '/current');
      var j = await r.json();
      var levelEl = document.getElementById('usbLevelText-' + idx);
      var badgeEl = document.getElementById('usbStateBadge-' + idx);
      if (levelEl) levelEl.textContent = j.display_text || 'No detected';
      if (badgeEl) {
        var state = normalizeState(j.display_state || j.state);
        var mode = 'ok';
        if (state === 'WARNING') mode = 'warning';
        else if (state === 'CRITICAL') mode = 'error';
        setBadge(badgeEl, state, mode);
      }
      var meterEl = document.getElementById('usbLevelMeter-' + idx);
      if (meterEl) {
        meterEl.textContent = poolLabelToFeet(j.display_text);
      }
    } catch (e) {}
  }

  var _cam2ActiveIndex = null;

  async function refreshUsbCameras() {
    var placeholder = document.getElementById('usbCam2Placeholder');
    var feed = document.getElementById('usbCam2Feed');
    var statusBadge = document.getElementById('usbCam2Status');
    var levelEl = document.getElementById('usbCam2LevelText');
    var badgeEl = document.getElementById('usbCam2StateBadge');
    var section = document.getElementById('usbCamerasSection');
    var grid = document.getElementById('usbCamerasGrid');

    try {
      var r = await fetch('/usb/status');
      var j = await r.json();
      var cameras = j.cameras || [];

      if (cameras.length > 0) {
        var cam = cameras[0];
        var idx = cam.device_index;

        if (_cam2ActiveIndex !== idx && feed) {
          feed.src = '/usb/' + idx + '/feed';
          _cam2ActiveIndex = idx;
        }
        if (placeholder) placeholder.style.display = 'none';
        if (feed) feed.style.display = '';
        if (statusBadge) setBadge(statusBadge, cam.connected ? 'Connected' : 'Disconnected', cam.connected ? 'ok' : 'error');

        try {
          var dr = await fetch('/usb/' + idx + '/current');
          var dj = await dr.json();
          if (levelEl) levelEl.textContent = dj.display_text || 'No detected';
          if (badgeEl) {
            var state = normalizeState(dj.display_state || dj.state);
            var mode = 'ok';
            if (state === 'WARNING') mode = 'warning';
            else if (state === 'CRITICAL') mode = 'error';
            setBadge(badgeEl, state, mode);
          }
          var cam2Meter = document.getElementById('usbCam2LevelMeter');
          if (cam2Meter) {
            cam2Meter.textContent = poolLabelToFeet(dj.display_text);
          }
          var cam2Conf = document.getElementById('usbCam2Confidence');
          if (cam2Conf) {
            cam2Conf.textContent = (dj.confidence_pct != null && dj.confidence_pct > 0) ? dj.confidence_pct.toFixed(1) + '%' : '--';
          }
          // --- AI Box overlay on Marketplace cam ---
          var aiBox = document.getElementById('usbCam2AiBox');
          if (aiBox) {
            var aiState = normalizeState(dj.display_state || dj.state);
            var aiMode = 'ai-ok';
            if (aiState === 'WARNING') aiMode = 'ai-warning';
            else if (aiState === 'CRITICAL') aiMode = 'ai-error';
            aiBox.classList.remove('ai-ok', 'ai-warning', 'ai-error');
            aiBox.classList.add(aiMode);
            var aiStateEl = document.getElementById('usbCam2AiState');
            var aiLevelEl = document.getElementById('usbCam2AiLevel');
            var aiConfEl = document.getElementById('usbCam2AiConf');
            if (aiStateEl) aiStateEl.textContent = aiState;
            if (aiLevelEl) aiLevelEl.textContent = poolLabelToFeet(dj.display_text);
            if (aiConfEl) aiConfEl.textContent = (dj.confidence_pct != null && dj.confidence_pct > 0) ? dj.confidence_pct.toFixed(1) + '%' : '--%';
          }
        } catch (e2) {}

        // Extra cameras beyond the first go into the dynamic section
        if (cameras.length > 1 && section && grid) {
          section.style.display = '';
          var extraCameras = cameras.slice(1);
          var currentIndices = new Set(extraCameras.map(function(c) { return c.device_index; }));

          extraCameras.forEach(function(ec, i) {
            var existing = document.getElementById('usbCam-' + ec.device_index);
            if (!existing) {
              var card = _createUsbCameraCard(ec, i + 3);
              grid.appendChild(card);
              _knownUsbIndices.add(ec.device_index);
            }
            _updateUsbCard(ec);
            _refreshUsbDetection(ec.device_index);
          });

          _knownUsbIndices.forEach(function(ki) {
            if (!currentIndices.has(ki)) {
              var el = document.getElementById('usbCam-' + ki);
              if (el) el.remove();
              _knownUsbIndices.delete(ki);
            }
          });
        } else if (section) {
          section.style.display = 'none';
        }
      } else {
        if (placeholder) placeholder.style.display = '';
        if (feed) { feed.style.display = 'none'; feed.src = ''; }
        if (statusBadge) setBadge(statusBadge, 'No camera', '');
        if (levelEl) levelEl.textContent = 'No detected';
        if (badgeEl) setBadge(badgeEl, '--', '');
        if (section) section.style.display = 'none';
        _cam2ActiveIndex = null;
      }
    } catch (e) {}
  }

  function initUsbScanButton() {
    var btn = document.getElementById('usbScanBtn');
    if (btn) {
      btn.addEventListener('click', async function() {
        btn.textContent = 'Scanning...';
        btn.disabled = true;
        try {
          await fetch('/usb/scan', { method: 'POST' });
          await refreshUsbCameras();
        } catch (e) {}
        btn.textContent = 'Scan USB';
        btn.disabled = false;
      });
    }
  }

  if (onDashboard) {
    refreshVideoStatus();
    refreshAiCurrent();
    refreshPtzStatus();
    refreshNetworkStatus();
    refreshUsbCameras();
    setInterval(refreshVideoStatus, 5000);
    setInterval(refreshAiCurrent, 2000);
    setInterval(refreshPtzStatus, 10000);
    setInterval(refreshNetworkStatus, 10000);
    setInterval(refreshAiDebugPreview, 15000);
    setInterval(refreshUsbCameras, 5000);
    refreshAiDebugPreview();
    initLiveButtons();
    initRoiSelector();
    initUsbRoiSelector();
    initCalibrationControls();
    initPtzControls();
    initNetworkControls();
    initUsbScanButton();
  }
  if (onUploadPage) initUploadForm();
})();
