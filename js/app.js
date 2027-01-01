/* 밤숨체크 웹 v2 — 화면 · 기록 · 도움말 · 요약 내보내기
   원본 음성 0 B · 음성 전송 없음 · 익명 수치만 기록(Supabase INSERT 전용) */
(function (global) {
  'use strict';

  var S = global.BamStore;
  var A = global.BamAudio;
  var T = global.BamTelemetry;

  /* 마이크 권한 팝업을 기다리는 동안에는 짧은 실패 타이머를 걸지 않는다.
     아이폰 Safari 는 [취소]/[허용] 팝업을 띄운 채 사용자를 기다리는데, 예전 4초 워치독이
     팝업이 열려 있는 동안 “마이크가 응답하지 않아요”를 먼저 띄웠다. 넉넉히 25초만 기다린다. */
  var MIC_WAIT_TIMEOUT_MS = 25000;
  var TELEMETRY_HEARTBEAT_MS = (T && T.heartbeatMs) || 300000;

  var state = null;
  var viewNight = null;
  var rec = null;            /* 측정 중 런타임 */
  var wakeState = 'idle';    /* idle | pending | held | unsupported | released | denied */
  var memoDebounce = null;
  var toastTimer = null;
  var audioWatchTimer = null;
  var startBannerTimer = null;

  /* ---------- 작은 도우미 ---------- */
  function el(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function setText(node, txt) {
    if (!node) return;
    if (node.__t !== txt) { node.__t = txt; node.textContent = txt; }
  }
  function fmtHM(d) { return S.pad2(d.getHours()) + ':' + S.pad2(d.getMinutes()); }
  function shortDate(ymd) { var p = String(ymd).split('-'); return S.pad2(+p[1]) + '/' + S.pad2(+p[2]); }
  function longDate(ymd) { var p = String(ymd).split('-'); return (+p[1]) + '월 ' + (+p[2]) + '일'; }
  function dayTag(idx) { return idx === 0 ? 'D-2' : idx === 1 ? 'D-1' : '오늘'; }
  function dayTagForDate(ymd) {
    var today = S.currentNightDate();
    if (ymd === today) return '오늘';
    if (ymd === S.addDays(today, -1)) return 'D-1';
    if (ymd === S.addDays(today, -2)) return 'D-2';
    return '';
  }
  function threeDates() {
    var today = S.currentNightDate();
    return [S.addDays(today, -2), S.addDays(today, -1), today];
  }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }

  function showToast(msg) {
    var t = el('toast');
    if (!t) return;
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.hidden = true; }, 3400);
  }

  function prefersReduced() {
    return !!(global.matchMedia && global.matchMedia('(prefers-reduced-motion: reduce)').matches);
  }
  function scrollToEl(node) {
    if (!node) return;
    try { node.scrollIntoView({ behavior: prefersReduced() ? 'auto' : 'smooth', block: 'start' }); } catch (e) { node.scrollIntoView(); }
  }

  /* ---------- 권장 수면 시간 · 원형 링 · 소리 감지 점 ---------- */
  var TARGET_KEY = 'bamsum.targetSleepHours';
  var targetHours = 8;
  var SVG_NS = 'http://www.w3.org/2000/svg';

  function loadTargetHours() {
    try {
      var v = parseInt(global.localStorage.getItem(TARGET_KEY), 10);
      if (v === 6 || v === 7 || v === 8 || v === 9) targetHours = v;
    } catch (e) { /* noop */ }
  }

  function saveTargetHours(v) {
    if (v !== 6 && v !== 7 && v !== 8 && v !== 9) return;
    targetHours = v;
    try { global.localStorage.setItem(TARGET_KEY, String(v)); } catch (e) { /* noop */ }
    updateTargetUi();
  }

  function updateTargetUi() {
    document.querySelectorAll('.target-pill').forEach(function (b) {
      var on = parseInt(b.getAttribute('data-hours'), 10) === targetHours;
      b.classList.toggle('is-on', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    var echo = el('targetHoursEcho');
    if (echo) echo.textContent = targetHours + '시간';
    var note = el('sleepTargetNote');
    if (note) note.textContent = '권장 수면 ' + targetHours + '시간 기준 · 야간 화면에서 남은 시간만큼 원형 링이 줄어들어요';
    var tl = el('bsTargetLabel');
    if (tl) tl.textContent = '권장 수면 ' + targetHours + '시간';
    renderBattery();
  }

  /* ---------- 소리 민감도 (낮음 / 보통 / 높음) ---------- */
  var SENS_KEY = 'bamsum.micSensitivity';
  var SENS_LABEL = { low: '낮음', normal: '보통', high: '높음' };
  var micSensitivity = 'normal';

  function loadSensitivity() {
    try {
      var v = global.localStorage.getItem(SENS_KEY);
      if (v && Object.prototype.hasOwnProperty.call(SENS_LABEL, v)) micSensitivity = v;
    } catch (e) { /* noop */ }
    applyMicSensitivity();
  }

  function applyMicSensitivity() {
    if (A && A.setSensitivity) A.setSensitivity(micSensitivity);
    document.querySelectorAll('.sens-pill').forEach(function (b) {
      var on = b.getAttribute('data-sens') === micSensitivity;
      b.classList.toggle('is-on', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    var echo = el('micSensEcho');
    if (echo) echo.textContent = SENS_LABEL[micSensitivity] || '보통';
    var sensWrap = document.querySelector('.sens-pills');
    if (sensWrap) sensWrap.setAttribute('data-sens', micSensitivity);
    var sensCycle = el('sensCycleBtn');
    if (sensCycle) sensCycle.setAttribute('aria-label', '소리 민감도 다음 단계로 바꾸기 — 지금 ' + (SENS_LABEL[micSensitivity] || '보통'));
    if (!rec) setText(el('bsCal'), '배경 소음 — dB · 대기 중 · 민감도 ' + (SENS_LABEL[micSensitivity] || '보통'));
    updateCoughCalUi();
  }

  function setMicSensitivity(v) {
    if (!Object.prototype.hasOwnProperty.call(SENS_LABEL, v)) return;
    micSensitivity = v;
    try { global.localStorage.setItem(SENS_KEY, v); } catch (e) { /* noop */ }
    if (rec && rec.session) rec.session.sensitivity = v;
    applyMicSensitivity();
    showToast('소리 민감도를 ‘' + SENS_LABEL[v] + '’로 설정했어요.');
  }

  /* ---------- 내 기침 1번 맞춰 보기 (선택 · 원본 음성 0 B · 숫자만) ---------- */
  var USER_PROFILE_KEY = 'bamsum.userProfile';
  var userProfile = null;
  var coughCal = null;        /* 진행 중인 맞춤 측정 { id, phase, done, watchdog } */
  var coughCalSeq = 0;
  var coughCalViewPhase = 'idle';

  function profileEchoText() {
    if (userProfile) return '맞춤 적용됨 · 기침 기준 ' + Math.round(userProfile.coughPeakAbsDb) + ' dB';
    var pk = (A && A.CFG && A.CFG.coughPeakAbsDb != null) ? A.CFG.coughPeakAbsDb : -46;
    return '기본 기준 사용 중 · 기침 ' + Math.round(pk) + ' dB';
  }

  function syncCalSteps() {
    var sheet = el('coughCalSheet');
    var phase = (!sheet || sheet.hidden) ? 'idle' : coughCalViewPhase;
    var cur = phase === 'floor' ? 0 : phase === 'listen' ? 1 : phase === 'success' ? 2 : -1;
    var pairs = [['calStepFloor', 0], ['calStepCough', 1], ['calStepSave', 2]];
    pairs.forEach(function (p) {
      var node = el(p[0]);
      if (!node) return;
      var idx = p[1];
      node.classList.toggle('is-on', phase !== 'success' && cur === idx);
      node.classList.toggle('is-done', phase === 'success' || (cur >= 0 && cur > idx));
    });
  }

  function updateCoughCalUi() {
    var echo = el('coughCalEcho');
    if (echo) echo.textContent = profileEchoText();
    var rst = el('coughCalReset');
    if (rst) rst.hidden = !userProfile;
    var calRow = el('coughCalRow');
    if (calRow) calRow.classList.toggle('is-applied', !!userProfile);
    var sheet = el('coughCalSheet');
    var sheetOpen = !!(sheet && !sheet.hidden);
    var btn = el('coughCalBtn');
    if (btn) {
      btn.textContent = userProfile ? '다시 맞추기' : '맞춰 보기';
      var off = !!(rec || starting || coughCal);
      btn.disabled = off;
      btn.setAttribute('aria-disabled', off ? 'true' : 'false');
    }
    var hint = el('coughCalHintBtn');
    if (hint) {
      hint.hidden = !!(rec || starting || scaffoldOn() || coughCal || sheetOpen);
      hint.textContent = userProfile
        ? '내 기침 맞춤 적용됨 (' + Math.round(userProfile.coughPeakAbsDb) + ' dB) ›'
        : '내 기침 1번 맞춰 보기 (선택) ›';
    }
    syncCalSteps();
  }

  function loadUserProfile() {
    var raw = null;
    try { raw = global.localStorage.getItem(USER_PROFILE_KEY); } catch (e) { raw = null; }
    var clean = null;
    if (raw) {
      try { clean = A.setUserProfile(JSON.parse(raw)); } catch (e) { clean = null; }
      if (!clean) { try { global.localStorage.removeItem(USER_PROFILE_KEY); } catch (e) { /* noop */ } }
    } else if (A && A.setUserProfile) {
      A.setUserProfile(null);
    }
    userProfile = clean || null;
    updateCoughCalUi();
  }

  function persistUserProfile(measured) {
    var p = A.buildPersonalProfile(measured);
    if (!p) return null;
    p.at = Date.now();
    var clean = A.setUserProfile(p);
    userProfile = clean || null;
    if (clean) { try { global.localStorage.setItem(USER_PROFILE_KEY, JSON.stringify(clean)); } catch (e) { /* noop */ } }
    updateCoughCalUi();
    return clean;
  }

  function resetUserProfile() {
    userProfile = null;
    if (A && A.setUserProfile) A.setUserProfile(null);
    try { global.localStorage.removeItem(USER_PROFILE_KEY); } catch (e) { /* noop */ }
    updateCoughCalUi();
    showToast('내 기침 맞춤을 초기화했어요 — 기본 기준으로 돌아갔어요.');
  }

  function setCoughCalMsg(msg, kind) {
    var m = el('coughCalMsg');
    if (!m) return;
    m.textContent = msg;
    m.className = 'mic-msg' + (kind ? ' is-' + kind : '');
  }

  function renderCoughCalState(phase, info) {
    info = info || {};
    coughCalViewPhase = phase;
    var sub = el('coughCalSub'), detail = el('coughCalDetail');
    var retry = el('coughCalRetry'), done = el('coughCalDone');
    if (retry) retry.hidden = true;
    if (detail) detail.hidden = true;
    if (done) done.textContent = '취소';
    if (phase === 'opening') {
      setCoughCalMsg('마이크를 준비하고 있어요…');
      if (sub) sub.textContent = '권한 팝업이 뜨면 [허용]을 눌러 주세요.';
    } else if (phase === 'floor') {
      setCoughCalMsg('잠깐 조용히 — 방 소음을 재는 중 (' + el('floorTime').value + '초)');
      if (sub) sub.textContent = '특별히 아무것도 하지 마세요.';
    } else if (phase === 'listen') {
      setCoughCalMsg('평소처럼 기침 1번(또는 ‘콜록’) 해 주세요');
      if (sub) sub.textContent = '최대 6초 듣고, 기침 소리의 숫자 3개만 기억해요.';
    } else if (phase === 'success') {
      var p = info.profile || userProfile;
      setCoughCalMsg('맞춤 적용됨 · 기침 기준 ' + Math.round(p.coughPeakAbsDb) + ' dB', 'ok');
      if (sub) sub.textContent = '다음 측정부터 내 기침에 맞춘 기준을 써요.';
      if (detail) {
        detail.hidden = false;
        detail.textContent = '이 기침: ' + p.peakDb + ' dB · ' + (p.durationMs / 1000).toFixed(2) + '초 · 영교차율 ' + p.avgZcr +
          ' / 적용: 기준 ' + p.coughPeakAbsDb + ' dB · 최대 ' + p.coughMaxMs + ' ms · 영교차율 ≥ ' + p.coughZcrMin;
      }
      if (done) done.textContent = '확인';
    } else if (phase === 'error') {
      setCoughCalMsg(info.msg || '기침 소리를 듣지 못했어요. 다시 시도해 주세요.', 'error');
      if (sub) sub.textContent = info.sub || '';
      if (retry) retry.hidden = false;
      if (done) done.textContent = '닫기';
    }
    syncCalSteps();
  }

  function coughCalErrorText(reason) {
    if (reason === 'silent') return '기침 소리가 잘 들리지 않았어요. 평소처럼 ‘콜록’ 하고 다시 시도해 주세요.';
    if (reason === 'denied') return '마이크 권한이 거부되어 있어요. 주소창의 사이트 설정에서 마이크를 허용으로 바꾸고 다시 시도해 주세요.';
    if (reason === 'timeout') return '25초 안에 마이크 응답이 없었어요. 권한 팝업이 뜨면 [허용]을 누르고 다시 시도해 주세요.';
    if (reason === 'nodevice') return '마이크를 찾지 못했어요. 마이크가 있는 기기에서 다시 시도해 주세요.';
    if (reason === 'busy') return '마이크가 다른 곳에서 쓰이고 있어요. 통화·녹음 앱을 닫고 다시 시도해 주세요.';
    if (reason === 'unsupported' || reason === 'insecure') return '이 브라우저에서는 마이크를 쓸 수 없어요. https 주소의 크롬·사파리에서 다시 시도해 주세요.';
    return '맞춤 측정을 시작하지 못했어요. 잠시 뒤 다시 시도해 주세요.';
  }

  function armCoughWatchdog(c, ms) {
    if (!coughCal || coughCal !== c) return;
    clearTimeout(c.watchdog);
    c.watchdog = setTimeout(function () {
      if (!coughCal || coughCal !== c || c.done) return;
      try { if (A.stopCalibration) A.stopCalibration(); } catch (e) { /* noop */ }
      c.done = true;
      coughCal = null;
      renderCoughCalState('error', { msg: coughCalErrorText('timeout'), sub: '기본 기준은 그대로 유지돼요 — 맞춤은 선택이에요.' });
      updateCoughCalUi();
    }, ms);
  }

  /* 2초 또는 5초 방 소음 + 최대 6초 듣기 → 숫자 3개만 저장 (원본 음성은 어디에도 남기지 않음) */
  function openCoughCal() {
    if (rec || (A.isRunning && A.isRunning())) { showToast('측정 중에는 내 기침 맞춤을 할 수 없어요.'); return; }
    if (coughCal) return;
    var sheet = el('coughCalSheet');
    if (!sheet) return;
    var id = ++coughCalSeq;
    var c = { id: id, phase: 'opening', done: false, watchdog: null };
    coughCal = c;
    sheet.hidden = false;
    document.body.classList.add('sheet-lock');
    renderCoughCalState('opening');
    updateCoughCalUi();
    /* iOS Safari 권한 팝업을 기다리는 시간은 PR #8과 같은 25초 — 짧은 워치독으로 끊지 않는다 */
    armCoughWatchdog(c, MIC_WAIT_TIMEOUT_MS);
    el('floorBadge').hidden = true;
    setText(el('calStepFloor'), el('floorTime').value + '초 방 소음');
    A.measureCough({
      floorSeconds: Number(el('floorTime').value),
      isStale: function () { return !coughCal || coughCal.id !== id; },
      onPhase: function (step) {
        if (!coughCal || coughCal.id !== id) return;
        if (step.phase === 'floor') {
          armCoughWatchdog(c, 9000);
          renderCoughCalState('floor');
          return;
        }
        var db = step.floorDb;
        el('floorBadge').hidden = false;
        setText(el('floorBadge'), db.toFixed(1) + ' dBFS · ' + (db < -60 ? '아주 조용' : db < -40 ? '보통' : '시끄러움'));
        coughCal.phase = 'listen';
        armCoughWatchdog(c, 9000); /* 6초 듣기 + 여유 */
        renderCoughCalState('listen');
      }
    }).then(function (res) {
      if (!coughCal || coughCal.id !== id || coughCal.done) return;
      clearTimeout(coughCal.watchdog);
      if (res && res.ok) {
        var p = persistUserProfile(res);
        coughCal.done = true;
        coughCal = null;
        if (p) {
          renderCoughCalState('success', { profile: p });
          updateCoughCalUi();
          showToast('내 기침 맞춤을 적용했어요 · 기침 기준 ' + Math.round(p.coughPeakAbsDb) + ' dB');
        } else {
          renderCoughCalState('error', { msg: '기침 기준을 계산하지 못했어요. 다시 시도해 주세요.', sub: '' });
          updateCoughCalUi();
        }
        return;
      }
      var why = (res && res.reason) || 'error';
      coughCal.done = true;
      coughCal = null;
      if (why === 'cancelled') { closeCoughCal(); return; }
      renderCoughCalState('error', { msg: coughCalErrorText(why), sub: '기본 기준은 그대로 유지돼요 — 맞춤은 선택이에요.' });
      updateCoughCalUi();
    }).catch(function () {
      if (!coughCal || coughCal.id !== id) return;
      clearTimeout(coughCal.watchdog);
      coughCal.done = true;
      coughCal = null;
      renderCoughCalState('error', { msg: coughCalErrorText('error'), sub: '기본 기준은 그대로 유지돼요 — 맞춤은 선택이에요.' });
      updateCoughCalUi();
    });
  }

  function closeCoughCal() {
    if (coughCal) {
      var c = coughCal;
      coughCal = null;
      c.done = true;
      clearTimeout(c.watchdog);
      try { if (A.stopCalibration) A.stopCalibration(); } catch (e) { /* noop */ }
    }
    coughCalViewPhase = 'idle';
    var sheet = el('coughCalSheet');
    if (sheet) sheet.hidden = true;
    document.body.classList.remove('sheet-lock');
    updateCoughCalUi();
  }

  /* ---------- 왼쪽 세로 배터리 게이지 · 정직한 예상 소모량 ---------- */
  /* 화면을 켜 둔 어두운 OLED 기준 시간당 약 3.5% 소모를 가정한 추정치. 실제와 다를 수 있어 항상 ‘추정치’로 표시한다. */
  var BATTERY_RATE_PCT_PER_H = 3.5;
  var battery = { supported: null, level: null, charging: false, manager: null };

  function batteryEstimatePct() {
    return Math.max(1, Math.round(targetHours * BATTERY_RATE_PCT_PER_H));
  }

  function renderBattery() {
    renderChecks();
    var gauge = el('batteryGauge');
    if (!gauge) return;
    var fill = el('battFill'), bolt = el('battBolt'), pct = el('battPct'), eta = el('battEta'), eta2 = el('battEta2');
    var est = batteryEstimatePct();
    var live = battery.supported === true && typeof battery.level === 'number';
    gauge.classList.toggle('is-unknown', !live);
    gauge.classList.toggle('is-charging', live && battery.charging === true);
    if (live) {
      var lv = Math.max(0, Math.min(100, Math.round(battery.level * 100)));
      if (fill) fill.style.height = lv + '%';
      if (bolt) bolt.hidden = !battery.charging;
      gauge.classList.toggle('is-low', lv <= 20 && !battery.charging);
      if (battery.charging) {
        setText(pct, '잔량 ' + lv + '%');
        setText(eta, '충전기 연결됨 · ' + lv + '% 유지');
        setText(eta2, '충전 중 (방전 시 추정 -' + est + '%)');
      } else {
        setText(pct, '잔량 ' + lv + '%');
        setText(eta, '예상 -' + est + '% · 추정치');
        setText(eta2, '');
      }
      gauge.setAttribute('aria-label', '배터리 ' + (battery.charging ? '충전기 연결됨, ' + lv + '% 유지, 충전 중, 잔량 ' : '잔량 ') + lv + '% · 권장 수면 ' + targetHours + '시간 예상 소모 -' + est + '% 추정치');
    } else {
      /* getBattery()를 지원하지 않는 브라우저: 잔량을 지어내지 않고 충전기 권장 + 추정 소모만 표시 */
      if (fill) fill.style.height = '0%';
      if (bolt) bolt.hidden = true;
      gauge.classList.remove('is-low');
      setText(pct, '충전기 권장');
      setText(eta, '추정 -' + est + '%');
      setText(eta2, '');
      gauge.setAttribute('aria-label', '배터리 잔량을 읽을 수 없는 브라우저예요. 충전기 권장 · 권장 수면 ' + targetHours + '시간 예상 소모 -' + est + '% 추정치');
    }
  }

  function initBattery() {
    renderBattery();
    try {
      if (navigator.getBattery) {
        navigator.getBattery().then(function (bm) {
          battery.manager = bm;
          battery.supported = true;
          battery.level = bm.level;
          battery.charging = !!bm.charging;
          renderBattery();
          var upd = function () { battery.level = bm.level; battery.charging = !!bm.charging; renderBattery(); };
          try { bm.addEventListener('levelchange', upd); } catch (e) { /* noop */ }
          try { bm.addEventListener('chargingchange', upd); } catch (e) { /* noop */ }
          try { bm.onlevelchange = upd; } catch (e) { /* noop */ }
          try { bm.onchargingchange = upd; } catch (e) { /* noop */ }
        }).catch(function () { battery.supported = false; renderBattery(); });
      } else {
        battery.supported = false;
      }
    } catch (e) {
      battery.supported = false;
    }
  }

  /* ---------- 야간 초저조도 디밍 (OLED 순검정 · 화면 탭 4초 밝게) ---------- */
  var DIM_KEY = 'bamsum.dimMode';
  var DIM_LEVEL_KEY = 'bamsum.dimLevel';
  var DIM_LEVELS = { '최저': 0.65, '어둡게': 0.40, '보통': 0.15 };
  var dimModeOn = true;
  var dimLevel = '최저';
  var dimLiftTimer = null;

  function loadDimSettings() {
    try {
      var v = global.localStorage.getItem(DIM_KEY);
      if (v === '0') dimModeOn = false;
      else if (v === '1') dimModeOn = true;
      var lv = global.localStorage.getItem(DIM_LEVEL_KEY);
      if (lv && Object.prototype.hasOwnProperty.call(DIM_LEVELS, lv)) dimLevel = lv;
    } catch (e) { /* noop */ }
    updateDimUi();
  }

  function updateDimUi() {
    var b = el('dimModeToggle');
    if (b) {
      b.setAttribute('aria-checked', dimModeOn ? 'true' : 'false');
      b.classList.toggle('is-on', dimModeOn);
      b.textContent = dimModeOn ? '켜짐' : '꺼짐';
    }
    document.querySelectorAll('.dim-pill').forEach(function (p) {
      var on = p.getAttribute('data-dimlevel') === dimLevel;
      p.classList.toggle('is-on', on);
      p.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    var row = el('dimLevelRow');
    if (row) row.classList.toggle('is-off', !dimModeOn);
    var desc = el('dimDesc');
    if (desc) {
      desc.textContent = dimModeOn
        ? '‘시작’하면 순검정 배경에 어둡게 · 지금 ‘' + dimLevel + '’ · 탭하면 4초 밝게'
        : '꺼짐 — 시작해도 화면 밝기는 그대로예요';
    }
  }

  function setDimMode(on) {
    dimModeOn = !!on;
    renderChecks();
    try { global.localStorage.setItem(DIM_KEY, dimModeOn ? '1' : '0'); } catch (e) { /* noop */ }
    updateDimUi();
    if (rec) applyBedsideDim();
    showToast(dimModeOn ? '야간 초저조도 화면을 켰어요.' : '야간 초저조도 화면을 껐어요.');
  }

  function setDimLevel(v) {
    if (!Object.prototype.hasOwnProperty.call(DIM_LEVELS, v)) return;
    dimLevel = v;
    try { global.localStorage.setItem(DIM_LEVEL_KEY, v); } catch (e) { /* noop */ }
    updateDimUi();
    if (rec) applyBedsideDim();
    showToast('초저조도 강도: ' + v);
  }

  function dimActive() { return !!(rec && dimModeOn); }

  function scaffoldOn() { return document.body.classList.contains('is-recording'); }

  /* 초저조도: body.dim-active + 전체 오버레이 #dimOverlay 톤만 바꾼다 (좌표·크기·레이아웃 무변경) */
  function applyBedsideDim() {
    var on = !!dimModeOn;
    document.body.classList.toggle('dim-active', on);
    document.body.classList.remove('dim-lifted');
    document.body.style.setProperty('--dim-o', on ? String(DIM_LEVELS[dimLevel] || 0.65) : '0');
    clearTimeout(dimLiftTimer);
    var ind = el('dimIndicator');
    if (ind) {
      ind.hidden = !on;
      if (on) setText(ind, '초저조도 켜짐 · 화면 탭 시 잠깐 밝게');
    }
  }

  function clearBedsideDim() {
    document.body.classList.remove('dim-active');
    document.body.classList.remove('dim-lifted');
    try { document.body.style.removeProperty('--dim-o'); } catch (e) { /* noop */ }
    clearTimeout(dimLiftTimer);
    var ind = el('dimIndicator');
    if (ind) ind.hidden = true;
  }

  function liftDim() {
    if (!dimActive()) return;
    document.body.classList.add('dim-lifted');
    var ind = el('dimIndicator');
    if (ind) { ind.hidden = false; setText(ind, '잠깐 밝게 보는 중 · 4초 뒤 다시 어두워져요'); }
    clearTimeout(dimLiftTimer);
    dimLiftTimer = setTimeout(function () {
      document.body.classList.remove('dim-lifted');
      if (ind && dimActive()) setText(ind, '초저조도 켜짐 · 화면 탭 시 잠깐 밝게');
    }, 4000);
  }

  /* ---------- 아침 요약 메일 (선택 이메일 + 명시 동의 시 종료할 때 자동 발송) ---------- */
  var SUMMARY_EMAIL_KEY = 'bamsum.summaryEmail';
  var SUMMARY_CONSENT_KEY = 'bamsum.summaryConsent';
  var SUMMARY_WEBHOOK_KEY = 'bamsum.summaryWebhookUrl';
  /* 기본 발송 주소: 구글 앱스 스크립트 메일러(고정 제목·고정 템플릿·숫자만·속도 제한).
     다른 주소를 쓰려면 설정의 '고급'에 https 주소를 저장한다. */
  var SUMMARY_MAIL_ENDPOINT = 'https://script.google.com/macros/s/AKfycbwAjXOnXoeaf5o-N--GG5_N-v_aWcSJazfmUaglVnc8WwQxSvqy7zThQoykwV-QsDfN/exec';
  var SUMMARY_EMAIL_RE = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}$/;

  function savedSummaryEmail() {
    try { return String(global.localStorage.getItem(SUMMARY_EMAIL_KEY) || '').trim(); } catch (e) { return ''; }
  }
  function validSummaryEmail(v) {
    var s = String(v == null ? '' : v).trim();
    return s.length >= 6 && s.length <= 120 && SUMMARY_EMAIL_RE.test(s);
  }
  function savedSummaryConsent() {
    try { return global.localStorage.getItem(SUMMARY_CONSENT_KEY) === '1'; } catch (e) { return false; }
  }
  function savedWebhookRaw() {
    try { return String(global.localStorage.getItem(SUMMARY_WEBHOOK_KEY) || '').trim(); } catch (e) { return ''; }
  }
  function savedWebhookUrl() {
    var u = savedWebhookRaw();
    return /^https:\/\//i.test(u) ? u : '';
  }
  /* 따로 저장한 주소가 있으면 그 주소만 쓴다. https가 아니면 발송하지 않는다(기본 주소로 몰래 보내지 않음). */
  function summaryEndpoint() {
    var raw = savedWebhookRaw();
    if (raw) return /^https:\/\//i.test(raw) ? raw : '';
    return SUMMARY_MAIL_ENDPOINT;
  }

  function loadSummaryMail() {
    var em = el('summaryEmail'), wh = el('summaryWebhook'), cs = el('summaryConsent');
    if (em) em.value = savedSummaryEmail();
    if (wh) wh.value = savedWebhookRaw();
    var consent = savedSummaryConsent();
    if (consent && !validSummaryEmail(savedSummaryEmail())) {
      consent = false;
      try { global.localStorage.removeItem(SUMMARY_CONSENT_KEY); } catch (e) { /* noop */ }
    }
    if (cs) cs.checked = consent;
    updateSummaryMailNotes();
  }

  /* 주소에 붙인 ?webhook=<인코딩된 https URL> 을 이 기기에만 저장하고 주소창에서는 즉시 지운다.
     없으면 아무 일도 하지 않는다. */
  function consumeWebhookParam() {
    try {
      var q = String(global.location.search || '');
      if (!q || q.indexOf('webhook=') < 0) return false;
      var params = new URLSearchParams(q);
      var w = params.get('webhook');
      if (!w) return false;
      var url = String(w).trim();
      params.delete('webhook');
      var rest = params.toString();
      var clean = global.location.pathname + (rest ? '?' + rest : '') + (global.location.hash || '');
      try { global.history.replaceState(null, '', clean); } catch (e) { /* noop */ }
      if (!/^https:\/\//i.test(url)) return false;
      try { global.localStorage.setItem(SUMMARY_WEBHOOK_KEY, url); } catch (e) { return false; }
      var wh = el('summaryWebhook');
      if (wh) wh.value = url;
      updateSummaryMailNotes();
      showToast('자동 메일 발송 주소가 이 기기에 저장됐어요');
      return true;
    } catch (e) { return false; }
  }

  function updateSummaryMailNotes() {
    renderChecks();
    var emNote = el('summaryEmailNote'), whNote = el('summaryWebhookNote');
    var em = savedSummaryEmail();
    var consent = savedSummaryConsent();
    if (emNote) {
      var txt;
      if (!em) txt = '비어 있어요 — 이메일을 넣고 아래 동의를 체크하면 종료할 때 아침 요약 메일을 한 번 보내요.';
      else if (!validSummaryEmail(em)) txt = '이메일 형식이 올바르지 않아요 — example@gmail.com 형식으로 적어 주세요.';
      else if (!consent) txt = '저장됨(이 기기에만): ' + em + ' — 아래 동의를 체크해야 종료할 때 자동으로 보내요.';
      else txt = '저장됨(이 기기에만): ' + em + ' — 종료할 때 이 주소로 아침 요약 메일을 자동 발송해요.';
      emNote.textContent = txt;
      emNote.classList.toggle('on', validSummaryEmail(em) && consent);
      emNote.classList.toggle('warn', !!em && !validSummaryEmail(em));
    }
    if (whNote) {
      var raw = savedWebhookRaw(), u = savedWebhookUrl();
      if (!raw) whNote.textContent = '비어 있음 — 기본 발송 주소를 사용해요.';
      else if (!u) whNote.textContent = 'https:// 주소만 자동 발송에 써요. 지금 값은 사용하지 않아요.';
      else whNote.textContent = '저장됨 — 종료할 때 이 주소로 요약을 자동 POST 해요.';
      whNote.classList.toggle('on', !!u);
      whNote.classList.toggle('warn', !!raw && !u);
    }
  }

  function onSummaryEmailInput() {
    var em = el('summaryEmail');
    if (!em) return;
    var v = String(em.value || '').trim();
    var prev = savedSummaryEmail();
    /* 다른 주소로 바뀌면 이전 주소에 대한 동의는 지운다 — 주소마다 새로 동의 */
    if (v !== prev) {
      try { global.localStorage.removeItem(SUMMARY_CONSENT_KEY); } catch (e) { /* noop */ }
      var cs = el('summaryConsent'); if (cs) cs.checked = false;
    }
    try { if (v) global.localStorage.setItem(SUMMARY_EMAIL_KEY, v); else global.localStorage.removeItem(SUMMARY_EMAIL_KEY); } catch (e) { /* noop */ }
    updateSummaryMailNotes();
  }

  function onSummaryConsentChange() {
    var cs = el('summaryConsent');
    if (!cs) return;
    var em = savedSummaryEmail();
    if (cs.checked && !validSummaryEmail(em)) {
      cs.checked = false;
      try { global.localStorage.removeItem(SUMMARY_CONSENT_KEY); } catch (e) { /* noop */ }
      updateSummaryMailNotes();
      showToast('먼저 받을 이메일 주소를 정확히 입력해 주세요.');
      return;
    }
    try { if (cs.checked) global.localStorage.setItem(SUMMARY_CONSENT_KEY, '1'); else global.localStorage.removeItem(SUMMARY_CONSENT_KEY); } catch (e) { /* noop */ }
    updateSummaryMailNotes();
  }

  function clearSummaryEmail() {
    var em = el('summaryEmail'), cs = el('summaryConsent');
    if (em) em.value = '';
    if (cs) cs.checked = false;
    try {
      global.localStorage.removeItem(SUMMARY_EMAIL_KEY);
      global.localStorage.removeItem(SUMMARY_CONSENT_KEY);
    } catch (e) { /* noop */ }
    updateSummaryMailNotes();
    showToast('저장된 이메일을 지웠어요.');
  }

  function onSummaryWebhookInput() {
    var wh = el('summaryWebhook');
    if (!wh) return;
    var v = String(wh.value || '').trim();
    try { if (v) global.localStorage.setItem(SUMMARY_WEBHOOK_KEY, v); else global.localStorage.removeItem(SUMMARY_WEBHOOK_KEY); } catch (e) { /* noop */ }
    updateSummaryMailNotes();
  }

  function mailSubjectFor(s) {
    var tag = s && s.nightDate ? shortDate(s.nightDate) : S.pad2(new Date().getMonth() + 1) + '/' + S.pad2(new Date().getDate());
    return '[밤숨체크] ' + tag + ' 종료 요약';
  }

  function updateBriefMail(s) {
    var a = el('briefMailBtn'), st = el('briefMailStatus');
    var email = savedSummaryEmail();
    var subject = mailSubjectFor(s);
    var body = buildBetaText(s);
    if (a) a.setAttribute('href', 'mailto:' + encodeURIComponent(email) + '?subject=' + encodeURIComponent(subject) + '&body=' + encodeURIComponent(body));
    if (st) {
      st.classList.remove('on', 'err');
      if (email) setText(st, '받을 이메일: ' + email + ' · 누르면 메일 앱에서 보내기 1번을 눌러요');
      else setText(st, '설정에서 받을 이메일을 저장해 두면 자동으로 채워져요');
    }
  }

  /* 자동 발송: 이메일 + 명시 동의가 모두 있을 때만. 숫자 요약만 보낸다(임의 본문·메모 없음). */
  function autoSendSummary(s) {
    var email = savedSummaryEmail();
    if (!email || !savedSummaryConsent() || !validSummaryEmail(email)) return;
    var url = summaryEndpoint();
    if (!url) return;
    var st = el('briefMailStatus');
    function fail() {
      if (st) { st.classList.remove('on'); st.classList.add('err'); setText(st, '자동 발송 실패 — 아래 ‘📧 요약 메일 보내기’로 보내 주세요'); }
    }
    try {
      if (typeof global.fetch !== 'function') { fail(); return; }
      if (st) { st.classList.remove('on', 'err'); setText(st, '요약 메일 자동 발송 요청 중…'); }
      var payload = buildSummaryPayload(s, email);
      Promise.resolve(global.fetch(url, {
        method: 'POST',
        mode: 'no-cors',
        headers: { 'Content-Type': 'text/plain;charset=utf-8' },
        body: JSON.stringify(payload),
        keepalive: true
      })).then(function () {
        if (st) { st.classList.remove('err'); st.classList.add('on'); setText(st, '요약 메일 자동 발송 요청됨'); }
      }).catch(fail);
    } catch (e) { fail(); }
  }

  function minutesOfDay(ts) {
    var d = new Date(ts);
    return Math.max(0, Math.min(1439, d.getHours() * 60 + d.getMinutes()));
  }

  /* 자동 발송용 숫자 요약 — 자유 텍스트(메모·HTML) 없이 숫자·짧은 enum 만 담는다. */
  function buildSummaryPayload(s, email) {
    var v = s ? S.nightViewFrom(state, s) : null;
    var payload = { v: 1, to: String(email || '').trim(), consent: true, summary: null };
    if (!v) {
      payload.summary = { date: '', measured: false, durationMin: 0, cough: 0, loud: 0, sessions: 0 };
      return payload;
    }
    var b = S.viewBuckets(state, v);
    var t = S.viewTotals(state, v);
    var noRec = (v.interruptReason === 'MIC_DENIED' || v.interruptReason === 'MANUAL' || v.mode === 'MANUAL' || v.mode === 'DEMO');
    var endTs = v.endAt != null ? v.endAt : (v.lastSeenAt != null ? v.lastSeenAt : v.startAt);
    var measuredMs = v.aggregated ? v.measuredMs : Math.max(0, endTs - v.startAt);
    var pat = viewPattern(v);
    var sens = 'normal';
    if (v.aggregated && v.sensitivities && v.sensitivities.length > 1) sens = 'mixed';
    else if (v.aggregated && v.sensitivities && v.sensitivities.length === 1) sens = v.sensitivities[0];
    else if (v.sensitivity) sens = v.sensitivity;
    var summary = {
      date: /^\d{4}-\d{2}-\d{2}$/.test(String(v.nightDate || '')) ? String(v.nightDate) : '',
      measured: !noRec,
      startMin: minutesOfDay(v.startAt),
      endMin: minutesOfDay(endTs),
      durationMin: Math.max(0, Math.min(1440, Math.round(measuredMs / 60000))),
      cough: b.length ? Math.max(0, Math.min(100000, Math.round(t.cough || 0))) : 0,
      loud: b.length ? Math.max(0, Math.min(100000, Math.round(t.loud || 0))) : 0,
      bgDb: v.noiseFloorDb != null ? Math.max(-140, Math.min(0, Math.round(v.noiseFloorDb * 10) / 10)) : null,
      sensitivity: (sens === 'low' || sens === 'high' || sens === 'mixed') ? sens : 'normal',
      sessions: Math.max(0, Math.min(50, v.sessionCount || 1))
    };
    if (pat) {
      summary.snore = Math.max(0, Math.min(100000, pat.snoreCount));
      summary.snoreMin = Math.max(0, Math.min(1440, pat.snoreMinutes));
      if (pat.pauseCount != null) summary.pause = Math.max(0, Math.min(10000, pat.pauseCount));
      if (pat.maxPauseSec != null) summary.maxPauseSec = Math.max(0, Math.min(86400, pat.maxPauseSec));
      if (pat.quietPct != null) summary.quietPct = Math.max(0, Math.min(100, pat.quietPct));
      summary.interrupted = Math.max(0, Math.min(1000, pat.interruptedCount));
    }
    var prev = (state.week || []).find(function (r) { return r.date === S.addDays(v.nightDate, -1); });
    if (!noRec && prev && prev.values[0] != null && b.length) {
      summary.coughDelta = summary.cough - prev.values[0];
    }
    payload.summary = summary;
    return payload;
  }

  function buildRingTicks() {
    var cfgs = [
      { g: el('ringTicks'), cx: 84, rIn: 77, rOut: 82 }
    ];
    cfgs.forEach(function (c) {
      if (!c.g) return;
      for (var i = 0; i < 24; i++) {
        var major = i % 6 === 0;
        var ang = (i * 15) * Math.PI / 180;
        var line = document.createElementNS(SVG_NS, 'line');
        line.setAttribute('x1', (c.cx + Math.cos(ang) * c.rIn).toFixed(1));
        line.setAttribute('y1', (c.cx + Math.sin(ang) * c.rIn).toFixed(1));
        line.setAttribute('x2', (c.cx + Math.cos(ang) * c.rOut).toFixed(1));
        line.setAttribute('y2', (c.cx + Math.sin(ang) * c.rOut).toFixed(1));
        line.setAttribute('class', 'ring-tick' + (major ? ' major' : ''));
        c.g.appendChild(line);
      }
    });
  }

  function fmtHMS(ms) {
    var sec = Math.max(0, Math.floor(ms / 1000));
    return S.pad2(Math.floor(sec / 3600)) + ':' + S.pad2(Math.floor((sec % 3600) / 60)) + ':' + S.pad2(sec % 60);
  }

  function fmtClock(ts) {
    var d = new Date(ts || Date.now());
    return S.pad2(d.getHours()) + ':' + S.pad2(d.getMinutes()) + ':' + S.pad2(d.getSeconds());
  }

  function reasonLabel(r) {
    if (r === 'MIC_ENDED' || r === 'MIC_ERROR' || r === 'AUDIO_SUSPENDED') return '마이크 연결 끊김';
    if (r === 'SCREEN_OFF' || r === 'VISIBILITY_GAP' || r === 'PAGE_CLOSED') return '화면 잠금·종료';
    if (r === 'JS_ERROR' || r === 'UNHANDLED_REJECTION') return '브라우저 오류';
    if (r === 'USER_STOP') return '아침 종료';
    if (r === 'MIC_DENIED') return '마이크 권한 거부';
    if (r === 'MANUAL') return '수동 기록';
    if (r === 'MANUAL_TEST') return '화면 테스트';
    return '측정 중단';
  }

  function interruptMessage(ts, reason) {
    return fmtClock(ts) + '에 측정이 멈췄어요 (사유: ' + reasonLabel(reason) + ')';
  }

  function updateSleepRing(elapsedMs) {
    var arc = el('homeRingArc');
    if (!arc) return;
    var total = (rec && rec.targetMs) ? rec.targetMs : targetHours * 3600000;
    var remain = Math.max(0, total - Math.max(0, elapsedMs));
    var done = remain <= 0;
    var frac = total > 0 ? remain / total : 0;
    arc.style.strokeDashoffset = done ? '0' : String(((1 - frac) * 100).toFixed(3));
    var wrap = el('ring');
    if (wrap) wrap.classList.toggle('is-done', done);
    setText(el('bsRingK'), done ? '권장 수면 완료' : '남은 권장 수면');
    setText(el('bsRemain'), fmtHMS(remain));
    setText(el('bsTargetLabel'), '권장 수면 ' + targetHours + '시간');
  }

  function ringMarkerPoint(elapsedMs, totalMs) {
    var frac = totalMs > 0 ? Math.max(0, Math.min(1, elapsedMs / totalMs)) : 0;
    var rad = (-90 + frac * 360) * Math.PI / 180;
    return { x: 84 + Math.cos(rad) * 72, y: 84 + Math.sin(rad) * 72 };
  }

  function renderRingMarker(m) {
    var g = el('bsRingDots');
    if (!g || !m) return;
    var total = (rec && rec.targetMs) ? rec.targetMs : targetHours * 3600000;
    var p = ringMarkerPoint(m.elapsedMs, total);
    var dot = document.createElementNS(SVG_NS, 'circle');
    dot.setAttribute('cx', p.x.toFixed(1));
    dot.setAttribute('cy', p.y.toFixed(1));
    dot.setAttribute('r', '4.6');
    dot.setAttribute('class', 'bs-ring-dot pop ' + (m.kind === 'loudBurst' ? 'loud' : 'cough'));
    dot.setAttribute('data-kind', m.kind === 'loudBurst' ? 'loudBurst' : 'coughLike');
    g.appendChild(dot);
    setTimeout(function () { dot.classList.remove('pop'); }, 420);
  }

  function clearRingDots() {
    var g = el('bsRingDots');
    if (!g) return;
    while (g.firstChild) g.removeChild(g.firstChild);
  }

  /* ---------- 상태 문구 ---------- */
  function durationText(s) {
    var ms = s && s.aggregated ? s.measuredMs : S.sessionDurationMs(s);
    if (ms < 60000) return Math.round(ms / 1000) + '초';
    var m = Math.round(ms / 60000);
    if (m < 60) return m + '분';
    return Math.floor(m / 60) + '시간 ' + (m % 60) + '분';
  }

  function nightSummaryText(s) {
    return '총 측정 ' + durationText(s) + ' · 마이크 측정 ' + s.sessionCount + '회 합산';
  }

  function sessionBreakdownText(x, i) {
    var t = S.totals(S.bucketsFor(state, x.id));
    var end = x.endAt != null ? x.endAt : (x.lastSeenAt != null ? x.lastSeenAt : x.startAt);
    return (i + 1) + '. ' + fmtHM(new Date(x.startAt)) + '–' + fmtHM(new Date(end)) + ' (' + durationText(x) + ') · 기침 유사 ' +
      t.cough + '회 · 큰 소리 ' + t.loud + '회 · ' + statusShort(x);
  }

  function nightViewDefault() {
    var s = S.nightViewFor(state, viewNight);
    if (s) return s;
    return S.nightViewFrom(state, S.latestSession(state));
  }

  function modeLabel(s) { return s.mode === 'DEMO' ? '예시 데이터' : s.mode === 'MANUAL' ? '마이크 없음 (화면 테스트)' : '마이크 측정'; }

  function statusChip(s) {
    if (s.mode === 'MANUAL') {
      if (s.status === 'RECORDING') return { cls: 'warn', text: '화면 테스트 중 · 소리 측정 없음' };
      if (s.status === 'INTERRUPTED') return { cls: 'bad', text: '화면 테스트 중단됨' };
      return { cls: 'warn', text: '마이크 없음 · 화면 테스트' };
    }
    if (s.status === 'INTERRUPTED') return { cls: 'bad', text: '측정 중단됨 (화면 잠금/종료 가능)' };
    if (s.interruptReason === 'MIC_DENIED') return { cls: 'bad', text: '마이크 권한 거부 · 측정 없음' };
    if (s.interruptReason === 'MANUAL') return { cls: 'warn', text: '수동 기록 · 측정 없음' };
    return { cls: 'ok', text: '완료' };
  }

  function statusShort(s) {
    if (s.mode === 'MANUAL') return '화면 테스트';
    if (s.status === 'INTERRUPTED') return '중단됨';
    if (s.interruptReason === 'MIC_DENIED') return '권한 거부';
    if (s.interruptReason === 'MANUAL') return '수동';
    if (s.mode === 'DEMO') return '완료(예시)';
    return '완료';
  }

  function statusBeta(s) {
    if (s.mode === 'MANUAL') return '마이크 없음 (화면 테스트) · 소리 측정 안 함';
    if (s.status === 'INTERRUPTED') return '측정 중단됨 (화면 잠금/종료 가능)';
    if (s.interruptReason === 'MIC_DENIED') return '마이크 권한 거부로 측정 없음';
    if (s.interruptReason === 'MANUAL') return '측정 없이 아침 체크만';
    return '정상 종료';
  }

  /* ---------- 시작 시 끊긴 측정 복구 ---------- */
  function recoverInterrupted() {
    var recovered = [];
    state.night_sessions.forEach(function (s) {
      if (s.status === 'RECORDING') {
        var end = (typeof s.lastSeenAt === 'number' && s.lastSeenAt >= s.startAt) ? s.lastSeenAt : s.startAt;
        s.endAt = end;
        s.status = 'INTERRUPTED';
        s.interruptReason = s.interruptReason || 'PAGE_CLOSED';
        s.interruptedAt = s.interruptedAt || end;
        s.durationMin = Math.max(0, Math.round((end - s.startAt) / 60000));
        recovered.push(s);
      }
    });
    if (recovered.length) {
      refreshWeek();
      S.save(state);
    }
    return recovered;
  }

  /* ================== 차트 (SVG) ================== */
  function buildChart(session, buckets, theme) {
    var dark = theme === 'dark';
    var cCough = dark ? '#FB7185' : '#E8607A';
    var cLoud = dark ? '#38BDF8' : '#0EA5E9';
    var cLabel = dark ? '#8FA3BF' : '#64748B';
    var cGrid = dark ? 'rgba(148,163,184,.20)' : '#E2E8F0';
    var cBase = dark ? 'rgba(148,163,184,.45)' : '#94A3B8';
    var W = 480, H = 150, padL = 26, padR = 6, padT = 12, padB = 22;
    var plotW = W - padL - padR, plotH = H - padT - padB;
    var n = buckets.length || 1;
    var maxV = 1;
    buckets.forEach(function (b) {
      maxV = Math.max(maxV, b.coughLikeCount || 0, b.loudBurstCount || 0);
    });
    var slot = Math.min(plotW / n, 36);
    var lastLabelX = -1000;
    var p = [];
    p.push('<svg class="chart" viewBox="0 0 ' + W + ' ' + H + '" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="10분 단위 기침 유사 소리와 큰 소리 구간 횟수 막대 그래프">');

    var ticks = [0, maxV];
    if (maxV >= 3) ticks = [0, Math.round(maxV / 2), maxV];
    var seen = {};
    ticks.forEach(function (v) {
      if (seen[v]) return; seen[v] = true;
      var y = padT + plotH - (v / maxV) * plotH;
      p.push('<line x1="' + padL + '" y1="' + y.toFixed(1) + '" x2="' + (W - padR) + '" y2="' + y.toFixed(1) + '" stroke="' + cGrid + '" stroke-width="1"/>');
      p.push('<text x="' + (padL - 5) + '" y="' + (y + 3.5).toFixed(1) + '" text-anchor="end" font-size="10.5" font-weight="600" fill="' + cLabel + '">' + v + '</text>');
    });

    var groupW = slot * 0.68;
    var barW = Math.max(1.4, (groupW - 1) / 2);
    for (var i = 0; i < buckets.length; i++) {
      var b = buckets[i];
      var x0 = padL + i * slot + (slot - groupW) / 2;
      var hC = ((b.coughLikeCount || 0) / maxV) * plotH;
      var hL = ((b.loudBurstCount || 0) / maxV) * plotH;
      if (hC > 0) {
        p.push('<rect x="' + x0.toFixed(1) + '" y="' + (padT + plotH - hC).toFixed(1) + '" width="' + barW.toFixed(2) + '" height="' + hC.toFixed(1) + '" rx="1.2" fill="' + cCough + '"/>');
      }
      if (hL > 0) {
        p.push('<rect x="' + (x0 + barW + 1).toFixed(1) + '" y="' + (padT + plotH - hL).toFixed(1) + '" width="' + barW.toFixed(2) + '" height="' + hL.toFixed(1) + '" rx="1.2" fill="' + cLoud + '"/>');
      }
      var mins = i * 10;
      var merged = session.aggregated && session.sessionCount > 1;
      var lx2 = i === 0 ? padL : (padL + i * slot + slot / 2);
      var showLabel = i === 0 || mins % 60 === 0;
      if (merged) {
        showLabel = (i === 0 || b.chartNewSession || (b.bucketIndex > 0 && b.bucketIndex % 6 === 0)) &&
          (lx2 - lastLabelX >= (i === 0 ? 0 : 42)) && true;
      }
      if (showLabel) {
        var t = new Date(merged && typeof b.chartAt === 'number' ? b.chartAt : (session.startAt || 0) + mins * 60000);
        var lbl = S.pad2(t.getHours()) + ':' + S.pad2(t.getMinutes());
        var lx = merged && i !== 0 && lx2 > W - padR - 20 ? W - padR : lx2;
        lastLabelX = lx;
        p.push('<text x="' + lx.toFixed(1) + '" y="' + (H - 5) + '" text-anchor="' + (i === 0 ? 'start' : (merged && lx > W - padR - 20 ? 'end' : 'middle')) + '" font-size="10.5" font-weight="600" fill="' + cLabel + '">' + lbl + '</text>');
      }
    }
    p.push('<line x1="' + padL + '" y1="' + (padT + plotH) + '" x2="' + (W - padR) + '" y2="' + (padT + plotH) + '" stroke="' + cBase + '" stroke-width="1"/>');
    p.push('</svg>');
    return p.join('');
  }

  /* ================== 렌더: 날짜 줄 ================== */
  function renderDayStrip() {
    var strip = el('dayStrip');
    if (!strip) return;
    var dates = threeDates();
    strip.innerHTML = dates.map(function (nd, idx) {
      var s = S.nightViewFor(state, nd);
      var cls = 'st-none', sub = '기록 없음';
      if (s) {
        var b = S.viewBuckets(state, s);
        var t = S.viewTotals(state, s);
        if (s.mode === 'MANUAL') { cls = 'st-warn'; sub = s.status === 'INTERRUPTED' ? '화면 테스트 중단' : '화면 테스트'; }
        else if (s.status === 'INTERRUPTED') { cls = 'st-warn'; sub = '중단됨 · 기침 ' + t.cough; }
        else if (s.interruptReason === 'MIC_DENIED') { cls = 'st-warn'; sub = '권한 거부'; }
        else if (s.interruptReason === 'MANUAL') { cls = 'st-warn'; sub = '수동 체크'; }
        else if (s.mode === 'DEMO') { cls = 'st-demo'; sub = '예시 · 기침 ' + t.cough; }
        else { cls = 'st-ok'; sub = '기침 ' + t.cough + ' · 큰 소리 ' + t.loud; }
      }
      return '<button type="button" class="day-dot ' + cls + '" role="tab" data-night="' + nd + '" aria-selected="' + (nd === viewNight ? 'true' : 'false') + '" aria-controls="result">' +
        '<span class="dd-top"><i aria-hidden="true"></i>' + dayTag(idx) + '</span>' +
        '<span class="dd-date">' + shortDate(nd) + '</span>' +
        '<span class="dd-sub">' + esc(sub) + '</span></button>';
    }).join('');
    strip.querySelectorAll('.day-dot').forEach(function (btn) {
      btn.addEventListener('click', function () {
        viewNight = btn.getAttribute('data-night');
        renderAll();
      });
    });
  }

  /* ================== 렌더: 결과 카드 ================== */
  function renderResult() {
    var box = el('result');
    if (!box) return;
    var s = S.nightViewFor(state, viewNight);
    var idx = threeDates().indexOf(viewNight);
    var tag = idx >= 0 ? dayTag(idx) : '';

    if (!s) {
      box.innerHTML = '<div class="res-empty"><b>' + esc(shortDate(viewNight)) + (tag ? ' (' + tag + ')' : '') + '</b> 기록이 아직 없어요.<br>' +
        '위의 <b>오늘 밤 체크 시작</b>을 누르거나, 아래 <b>예시 3일 데이터 채우기</b>로 화면을 먼저 볼 수 있어요.</div>';
      return;
    }

    var b = S.viewBuckets(state, s);
    var t = S.viewTotals(state, s);
    var hasB = b.length > 0;
    var st = statusChip(s);
    var end = s.endAt != null ? s.endAt : (s.lastSeenAt != null ? s.lastSeenAt : s.startAt);
    var range = (s.interruptReason === 'MIC_DENIED' || s.interruptReason === 'MANUAL' || s.mode === 'MANUAL')
      ? '측정 없음'
      : fmtHM(new Date(s.startAt)) + ' – ' + fmtHM(new Date(end));

    var html = '';
    html += '<div class="res-head"><div class="res-date"><b>' + esc(shortDate(s.nightDate)) + (tag ? ' (' + tag + ')' : '') + '</b>' +
      '<span>' + range + ' · ' + (s.aggregated ? '총 측정 ' + durationText(s) + ' · ' + s.sessionCount + '회' : durationText(s)) + '</span></div>' +
      '<div class="res-chips"><span class="chip ' + (s.mode === 'DEMO' ? 'demo' : 'plain') + '">' + modeLabel(s) + '</span>' +
      '<span class="chip ' + st.cls + '">' + esc(st.text) + '</span></div></div>';

    html += '<div class="res-tiles">' +
      '<div class="tile cough"><span>기침 유사</span><b>' + (hasB ? t.cough : '—') + (hasB ? '<small>회</small>' : '') + '</b></div>' +
      '<div class="tile loud"><span>큰 소리 구간</span><b>' + (hasB ? t.loud : '—') + (hasB ? '<small>회</small>' : '') + '</b></div>' +
      '<div class="tile"><span>조용한 시간</span><b>' + (hasB && t.quietRatio != null ? Math.round(t.quietRatio * 100) + '<small>%</small>' : '—') + '</b></div>' +
      '<div class="tile"><span>배경 소음</span><b>' + (s.noiseFloorDb != null ? s.noiseFloorDb.toFixed(1) + '<small>dB</small>' : '—') + '</b></div>' +
      '</div>';

    if (hasB) {
      html += '<div class="chart-legend"><span><i class="c-cough"></i>기침 유사</span><span><i class="c-loud"></i>큰 소리 구간</span><span class="cl-note">10분 단위 횟수</span></div>' +
        '<div class="chart-wrap">' + buildChart(s, b, 'dark') + '</div>';
    }

    if (s.aggregated) {
      html += '<div class="night-aggregate" id="nightAggregate"><div>' + esc(nightSummaryText(s)) + '</div>';
      if (s.sessionCount > 1) {
        html += '<details><summary>측정별 자세히 보기</summary><ul>' + s.nightSessions.map(function (x, i) {
          return '<li>' + esc(sessionBreakdownText(x, i)) + '</li>';
        }).join('') + '</ul><p>측정 사이에 멈춘 시간과 예시·화면 테스트 기록은 합산에 넣지 않아요.</p></details>';
      }
      html += '</div>';
    }

    var notes = [];
    if (s.status === 'INTERRUPTED') {
      var stopTs = s.interruptedAt || s.endAt || s.lastSeenAt || s.startAt;
      notes.push({ alert: true, text: '측정 중단됨 (화면 잠금/종료 가능) — ' + interruptMessage(stopTs, s.interruptReason) + '. 중간에 브라우저가 닫히거나 화면이 꺼져 측정이 이어지지 못했어요. 그때까지 기록된 숫자만 보여드려요.' });
    }
    if (s.mode === 'MANUAL') notes.push({ alert: true, text: '마이크 없이 어두운 야간 화면만 확인한 화면 테스트 기록이에요. 소리는 세지 않았어요.' });
    if (typeof s.hiddenGapsMs === 'number' && s.hiddenGapsMs >= 2000) notes.push({ text: '측정 중 화면이 꺼져 있던 시간이 약 ' + Math.round(s.hiddenGapsMs / 1000) + '초 있어요. 그 구간은 측정되지 않았어요.' });
    if (s.interruptReason === 'MIC_DENIED') notes.push({ alert: true, text: '마이크 권한이 거부되어 소리 측정은 하지 않았어요. 아침 자가 체크만 남길 수 있어요.' });
    if (s.interruptReason === 'MANUAL') notes.push({ text: '측정 없이 아침 자가 체크만 남긴 날이에요.' });
    if (hasB) notes.push({ text: '소리 크기와 길이만 보는 단순 규칙 집계예요. 옆 사람·TV·반려동물·선풍기 소리가 함께 세어질 수 있어요.' });
    notes.forEach(function (n) {
      html += '<p class="res-note' + (n.alert ? ' alert' : '') + '">' + esc(n.text) + '</p>';
    });

    box.innerHTML = html;
  }

  /* ================== 렌더: 아침 자가 체크 ================== */
  var TOGGLES = [
    { key: 'dryMouth', label: '입마름' },
    { key: 'chestDiscomfort', label: '가슴 답답함' },
    { key: 'daytimeFatigue', label: '아침 피로감' },
    { key: 'partnerNoticed', label: '동거인이 깸/뒤척임 목격' }
  ];

  function renderMorning() {
    var target = el('morningTarget');
    var body = el('morningBody');
    if (!body) return;
    var s = S.nightViewFor(state, viewNight);
    var idx = threeDates().indexOf(viewNight);
    if (target) target.textContent = shortDate(viewNight) + (idx >= 0 ? ' (' + dayTag(idx) + ')' : '');

    if (!s) {
      body.innerHTML = '<div class="morn-empty">이 날은 측정 기록이 없어요. 측정을 시작하거나 예시 데이터를 채우면 아침 자가 체크를 남길 수 있어요.<br>' +
        '<button type="button" class="btn-ghost" id="manualBtn2">측정 없이 이 날 아침 체크만 남기기</button></div>';
      var mb2 = el('manualBtn2');
      if (mb2) mb2.addEventListener('click', function () { createManualSession('MANUAL', viewNight); });
      return;
    }

    var chk = S.nightCheck(state, s) || { dryMouth: false, chestDiscomfort: false, daytimeFatigue: false, partnerNoticed: false, memo: '' };

    var html = '<p class="morn-sub">어젯밤 소리 기록(' + esc(shortDate(s.nightDate)) + ')에 맞춰 4가지만 눌러 주세요. 하나도 없으면 그대로 저장해도 돼요.</p><div class="toggles">';
    TOGGLES.forEach(function (t) {
      var on = !!chk[t.key];
      html += '<button type="button" class="toggle" data-key="' + t.key + '" aria-pressed="' + (on ? 'true' : 'false') + '">' +
        '<span class="tg-box" aria-hidden="true">✓</span><span>' + esc(t.label) + '</span></button>';
    });
    html += '</div>';
    html += '<div class="memo-row"><label for="memoInput">한 줄 메모 <span id="memoCount">' + (chk.memo ? chk.memo.length : 0) + '/100</span></label>' +
      '<input id="memoInput" class="memo-input" type="text" maxlength="100" autocomplete="off" placeholder="예: 새벽에 한 번 깨어서 물을 마셨어요" value="' + esc(chk.memo || '') + '"></div>';
    html += '<div class="morn-foot"><span class="morn-saved' + (S.nightCheck(state, s) ? ' on' : '') + '" id="mornSaved">' +
      (S.nightCheck(state, s) ? '저장됨 ✓' : '아직 저장 안 됨') + '</span>' +
      '<button type="button" class="btn-primary" id="morningSaveBtn">아침 체크 저장</button></div>';

    body.innerHTML = html;

    body.querySelectorAll('.toggle').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var cur = btn.getAttribute('aria-pressed') === 'true';
        btn.setAttribute('aria-pressed', cur ? 'false' : 'true');
        syncMorning();
      });
    });
    var memo = el('memoInput');
    if (memo) {
      memo.addEventListener('input', function () {
        var c = el('memoCount');
        if (c) c.textContent = memo.value.length + '/100';
        clearTimeout(memoDebounce);
        memoDebounce = setTimeout(function () { syncMorning(); }, 350);
      });
    }
    var saveBtn = el('morningSaveBtn');
    if (saveBtn) {
      saveBtn.addEventListener('click', function () {
        clearTimeout(memoDebounce);
        syncMorning();
        showToast('아침 자가 체크를 저장했어요.');
      });
    }
  }

  function syncMorning() {
    var s = S.nightViewFor(state, viewNight);
    if (!s) return;
    var patch = {};
    document.querySelectorAll('#morningBody .toggle').forEach(function (b) {
      patch[b.getAttribute('data-key')] = b.getAttribute('aria-pressed') === 'true';
    });
    var memo = el('memoInput');
    if (memo) patch.memo = memo.value.slice(0, S.MEMO_MAX);
    S.upsertCheck(state, S.nightCheckTarget(state, s), patch);
    S.save(state);
    var lab = el('mornSaved');
    if (lab) {
      lab.classList.add('on');
      lab.textContent = '저장됨 ✓ ' + fmtHM(new Date());
    }
    renderReport();
  }

  /* ================== 렌더: 1장 요약 ================== */
  function chkCell(chk, key) {
    var on = !!(chk && chk[key]);
    return '<td class="' + (on ? 'on' : 'neg') + '">' + (on ? '☑' : '☐') + '</td>';
  }

  function renderReport() {
    var sheet = el('reportSheet');
    if (!sheet) return;
    var dates = threeDates();
    var now = new Date();
    var rows = [];
    var memos = [];
    var charts = [];

    dates.forEach(function (nd, idx) {
      var lbl = shortDate(nd) + ' (' + dayTag(idx) + ')';
      var s = S.nightViewFor(state, nd);
      if (!s) {
        rows.push('<tr><td>' + lbl + '</td><td colspan="9" class="neg">기록 없음</td></tr>');
        return;
      }
      var b = S.viewBuckets(state, s);
      var t = S.viewTotals(state, s);
      var chk = S.nightCheck(state, s);
      var hasB = b.length > 0;
      var noRec = (s.interruptReason === 'MIC_DENIED' || s.interruptReason === 'MANUAL' || s.mode === 'MANUAL');
      var end = s.endAt != null ? s.endAt : (s.lastSeenAt != null ? s.lastSeenAt : s.startAt);
      var timeTxt = noRec ? '—' : fmtHM(new Date(s.startAt)) + '–' + fmtHM(new Date(end));
      var modeTxt = s.mode === 'DEMO' ? '예시' : s.mode === 'MANUAL' ? '화면 테스트' : '마이크';
      var stTxt = statusShort(s);
      var stCls = (s.status === 'INTERRUPTED' || s.interruptReason === 'MIC_DENIED') ? 'st-bad' : (s.mode === 'DEMO' || s.mode === 'MANUAL' || s.interruptReason === 'MANUAL') ? 'st-demo' : 'st-ok';

      rows.push('<tr><td>' + lbl + '</td><td>' + timeTxt + (s.aggregated ? '<br><span class="r-night-total">' + esc('총 ' + durationText(s) + ' · ' + s.sessionCount + '회 측정') + '</span>' : '') + '</td><td>' + modeTxt + '</td><td class="' + stCls + '">' + stTxt + '</td>' +
        '<td class="num' + (hasB ? '' : ' neg') + '">' + (hasB ? t.cough + '회' : '—') + '</td>' +
        '<td class="num' + (hasB ? '' : ' neg') + '">' + (hasB ? t.loud + '회' : '—') + '</td>' +
        chkCell(chk, 'dryMouth') + chkCell(chk, 'chestDiscomfort') + chkCell(chk, 'daytimeFatigue') + chkCell(chk, 'partnerNoticed') +
        '</tr>');

      if (chk && chk.memo) memos.push('<li><b>' + shortDate(nd) + ' 메모</b> ' + esc(chk.memo) + '</li>');

      if (hasB) {
        charts.push('<div class="r-chart"><div class="r-chart-head"><b>' + lbl + '</b><span>' + timeTxt + ' · 기침 유사 ' + t.cough + '회 · 큰 소리 구간 ' + t.loud + '회 · ' + modeLabel(s) + (s.aggregated ? ' · ' + nightSummaryText(s) : '') + '</span></div>' +
          buildChart(s, b, 'light') + '</div>');
      }
    });

    var out = '';
    out += '<header class="r-head"><div><h3>진료 상담 참고용 1장 요약</h3><p class="r-sub">밤숨체크 · 가정용 참고 생활 기록</p></div>' +
      '<div class="r-stamp">원본 음성 저장 0 B<br>익명 수치만 기록</div></header>';
    out += '<p class="r-meta">기간 ' + dates[0] + ' ~ ' + dates[2] + ' (3일) · 출력 ' + S.toYmd(now) + ' ' + fmtHM(now) + ' · 이 기기 브라우저에 저장된 기록(익명 수치만 별도 기록)</p>';
    out += '<div class="r-sec-title">1. 3일 요약</div>';
    out += '<div class="r-table-wrap"><table class="r-table"><thead><tr>' +
      '<th>날짜</th><th>측정 시간</th><th>모드</th><th>상태</th><th>기침 유사</th><th>큰 소리 구간</th><th>입마름</th><th>가슴 답답함</th><th>아침 피로감</th><th>동거인</th>' +
      '</tr></thead><tbody>' + rows.join('') + '</tbody></table></div>';
    if (memos.length) out += '<ul class="r-memos">' + memos.join('') + '</ul>';

    out += '<div class="r-sec-title">2. 10분 단위 막대 그래프</div>';
    if (charts.length) {
      out += '<div class="r-legend"><span><i class="c-cough"></i>기침 유사 소리</span><span><i class="c-loud"></i>큰 소리 구간</span><span>(세로축: 10분당 횟수)</span></div>' + charts.join('');
    } else {
      out += '<p class="r-empty-note">아직 저장된 밤 기록이 없어요. 오늘 밤 측정을 시작하거나 예시 데이터를 채우면 여기에 그래프가 그려져요.</p>';
    }

    out += '<div class="r-sec-title">3. 읽는 방법 · 참고 사항</div>';
    out += '<ul class="r-notes">' +
      '<li>이 요약은 가정에서 남긴 생활 패턴 기록을 정리한 참고 자료예요. ‘기침 유사 소리’와 ‘큰 소리 구간’은 소리 크기와 길이만 보는 단순 규칙으로 센 횟수라, 옆 사람·TV·반려동물·선풍기 소리가 함께 세어질 수 있어요.</li>' +
      '<li>웹 테스트 모드 기록은 화면을 켜 둔 동안에만 측정되고, 화면이 꺼지거나 브라우저가 닫히면 ‘측정 중단됨’으로 표시돼요.</li>' +
      '<li>‘예시’로 표시된 날은 화면을 보기 위한 가상 데이터예요.</li>' +
      '<li>같은 밤은 12시부터 다음 날 낮 12시 전까지 시작한 실제 마이크 측정을 합산해요. 측정 사이에 멈춘 시간은 제외해요.</li>' +
      '<li>아침 자가 체크의 ‘동거인’은 동거인이 깸/뒤척임 목격을 뜻해요.</li>' +
      '</ul>';
    out += '<p class="r-disc">본 자료는 가정용 참고 생활 기록이며, 의학적 판단과 진료는 반드시 의사에게 받으세요. 원본 음성은 저장하지 않습니다.</p>';

    sheet.innerHTML = out;
  }

  var FEEDBACK_FORM_URL = '';
  var condition = null;
  var metrics = ['기침 유사', '코골이 유사', '정적 최장 간격', '조용한 비율', '중단 횟수'];
  var units = ['회', '회', '초', '%', '회'];

  function renderChecks() {
    var flags = [battery.supported ? battery.charging : null, dimModeOn,
      savedSummaryConsent() && validSummaryEmail(savedSummaryEmail())];
    el('checkDots').innerHTML = ['충전', '초저조도', '이메일 요약'].map(function (label, i) {
      var desc = flags[i] == null ? '확인 불가' : flags[i] ? '켜짐' : '꺼짐';
      return '<span title="' + desc + '"><b aria-hidden="true">' + (flags[i] ? '●' : '○') +
        '</b> ' + label + '<span class="sr-only">' + desc + '</span></span>';
    }).join('');
  }

  function selectCondition(value) {
    condition = value;
    el('conditions').querySelectorAll('button').forEach(function (btn) {
      btn.setAttribute('aria-pressed', String(btn.textContent === value));
    });
  }

  function finished(s) {
    return S.isRealMicSession(s) && s.interruptReason !== 'MANUAL_TEST' &&
      s.status === 'COMPLETED' && S.sessionDurationMs(s) > 0;
  }

  // Keep only five numbers per night beyond the three-day detail window.
  function refreshWeek() {
    var today = S.currentNightDate(), cutoff = S.addDays(today, -7);
    var rows = new Map(), dates = new Set(state.betaDates || []);
    (state.week || []).forEach(function (row) {
      if (row.date >= cutoff && row.date <= today) rows.set(row.date, row);
    });
    state.night_sessions.filter(finished).forEach(function (s) {
      if (s.nightDate <= today) dates.add(s.nightDate);
    });
    Array.from(dates).forEach(function (date) {
      if (date < cutoff || date > today) return;
      var v = S.nightViewFor(state, date);
      if (!v || !v.aggregated || !v.nightSessions.some(finished)) return;
      var pat = viewPattern(v);
      rows.set(date, { date: date, values: [
        v.nightBuckets.length ? S.viewTotals(state, v).cough : null,
        pat && pat.snoreCount, pat && pat.maxPauseSec, pat && pat.quietPct, pat && pat.interruptedCount
      ] });
    });
    state.week = Array.from(rows.values()).sort(function (a, b) { return a.date.localeCompare(b.date); });
    state.betaDates = Array.from(dates).sort().slice(0, 3);
    S.prune(state);
  }

  function drawProgress() {
    var n = (state.betaDates || []).length;
    document.querySelectorAll('.challenge').forEach(function (node) {
      node.innerHTML = '<label>베타 3밤 챌린지 (' + n + '/3밤)<progress value="' + n + '" max="3"></progress></label>';
    });
  }

  function showNightReport(s, completed) {
    var panel = el('nightReport');
    panel.hidden = true;
    var current = (state.week || []).find(function (r) { return r.date === s.nightDate; });
    if (!finished(s) || !current) return;
    var prior = state.week.filter(function (r) {
      return r.date < s.nightDate && r.date >= S.addDays(s.nightDate, -7);
    });
    var n = prior.length + 1;
    var note = n < 3 ? '아직 데이터 모으는 중 (' + n + '/7밤)' : '이전 7일 중 ' + prior.length + '밤 기록 기준';
    panel.innerHTML = '<h3>어젯밤 vs 최근 7일 평균</h3><p>' + note +
      (s.condition ? ' · ' + esc(s.condition) : '') + '</p>' +
      '<table><thead><tr><th>야간 소리 패턴</th><th>어젯밤</th><th>7일 평균</th></tr></thead><tbody>' +
      metrics.map(function (label, i) {
        var vals = prior.map(function (r) { return r.values[i]; }).filter(Number.isFinite);
        var avg = n >= 3 && vals.length ? vals.reduce(function (a, b) { return a + b; }, 0) / vals.length : null;
        function fmt(x) { return Number.isFinite(x) ? Math.round(x * 10) / 10 + units[i] : '—'; }
        return '<tr><th>' + label + '</th><td>' + fmt(current.values[i]) + '</td><td>' + fmt(avg) + '</td></tr>';
      }).join('') + '</tbody></table>';
    if (completed) {
      var link = document.createElement(FEEDBACK_FORM_URL ? 'a' : 'button');
      link.id = 'feedbackCTA';
      link.textContent = '3밤 완주 감사해요! 후기 남기기';
      if (FEEDBACK_FORM_URL) link.href = FEEDBACK_FORM_URL;
      else link.onclick = function () { el('replyNote').hidden = false; };
      panel.appendChild(link);
      panel.insertAdjacentHTML('beforeend', '<p id="replyNote" hidden>후기 폼은 준비 중이에요. 받은 아침 요약 메일에 답장해 주세요.</p>');
    }
    panel.hidden = false;
  }

  function renderAll() {
    drawProgress();
    renderDayStrip();
    renderResult();
    renderMorning();
    renderReport();
  }

  /* ================== 예시 / 초기화 / 수동 ================== */
  function onDemoClick() {
    if (rec) { showToast('측정 중에는 기록을 바꿀 수 없어요. 측정을 끝낸 뒤 다시 눌러 주세요.'); return; }
    if (S.hasRealRecords(state)) {
      var ok = global.confirm('이 기기에 실제 측정 기록이 있어요. 예시 데이터로 바꾸면 지금 기록은 사라져요. 계속할까요?');
      if (!ok) return;
    }
    state = S.fillDemo(state, Date.now());
    refreshWeek();
    S.save(state);
    viewNight = S.currentNightDate();
    renderAll();
    showToast('예시 3일 데이터를 채웠어요. 아래 날짜와 아침 체크를 마음껏 눌러 보세요.');
  }

  function onResetClick() {
    if (rec) { showToast('측정 중에는 기록을 지울 수 없어요. 측정을 끝낸 뒤 다시 눌러 주세요.'); return; }
    var has = state.night_sessions.length > 0 || state.morning_checks.length > 0;
    if (has && !global.confirm('이 기기의 밤 기록·아침 체크를 모두 지울까요? 되돌릴 수 없어요.')) return;
    S.clearAll();
    state = S.emptyState();
    refreshWeek();
    viewNight = S.currentNightDate();
    var bn = el('betaNote'); if (bn) bn.value = '';
    var cf = el('copyFallback'); if (cf) { cf.hidden = true; cf.value = ''; }
    renderAll();
    showToast('기록을 모두 지웠어요.');
  }

  function createManualSession(reason, nightDate) {
    if (rec) return;
    var now = Date.now();
    var nd = nightDate || S.nightDateFor(now);
    var existing = S.latestSessionFor(state, nd);
    if (existing && existing.mode === 'DEMO') {
      S.sessionsFor(state, nd).forEach(function (x) { if (x.mode === 'DEMO') S.deleteSession(state, x.id); });
    }
    var id = S.nextId(state);
    state.night_sessions.push({
      id: id, nightDate: nd, startAt: now, endAt: now, durationMin: 0,
      status: 'COMPLETED', noiseFloorDb: null, interruptReason: reason || 'MANUAL', mode: 'MIC'
    });
    refreshWeek();
    S.save(state);
    viewNight = nd;
    renderAll();
    showToast('아침 자가 체크만 남길 수 있게 준비했어요. 4가지를 눌러 주세요.');
    scrollToEl(el('morning'));
  }

  /* ================== 기기·브라우저 판별 (iOS Safari 안내용) ================== */
  function platformInfo() {
    if (T && typeof T.platform === 'function') return T.platform();
    return { ios: false, android: false, safari: false, inApp: false, deviceType: 'other', uaShort: 'other' };
  }

  /* ================== 익명 수치 텔레메트리 (실패해도 조용히 무시) ================== */
  function telemetryTotals(r) {
    var cough = 0, loud = 0;
    (r.buckets || []).forEach(function (b) { cough += b.coughLikeCount || 0; loud += b.loudBurstCount || 0; });
    return { coughCount: cough, loudCount: loud };
  }
  /* 참고용 소리 패턴(숫자만): 코골이 유사·정적 간격·조용한 비율·중단 횟수.
     조용하거나 코골이 유사가 부족해 간격을 잴 수 없으면 pause 는 null 로 남긴다(0으로 지어내지 않음). */
  function patternFromRec(r) {
    var total = 0, quiet = 0;
    (r.totalN || []).forEach(function (n) { total += n || 0; });
    (r.quietN || []).forEach(function (n) { quiet += n || 0; });
    var st = null;
    try { st = (A && A.getStats && !r.testMode) ? A.getStats() : null; } catch (e) { st = null; }
    var measurable = !!(st && st.pauseMeasurable);
    return {
      snoreCount: st && typeof st.snoreLike === 'number' ? Math.max(0, Math.round(st.snoreLike)) : 0,
      snoreMinutes: st && typeof st.snoreMinutes === 'number' ? Math.max(0, Math.min(1440, Math.round(st.snoreMinutes))) : 0,
      pauseCount: measurable ? Math.max(0, Math.round(st.pauseCount || 0)) : null,
      maxPauseSec: measurable ? Math.max(0, Math.round(st.maxPauseSec || 0)) : null,
      quietPct: total > 0 ? Math.max(0, Math.min(100, Math.round((quiet / total) * 100))) : null,
      quietFrames: quiet, totalFrames: total,
      interruptedCount: Math.max(0, Math.round(r.interruptCount || 0))
    };
  }
  /* 같은 밤 합산 보기(view)에서 패턴 값을 모은다. 패턴 기록이 없는 옛 세션만 있으면 null. */
  function viewPattern(v) {
    if (!v) return null;
    var list = (v.aggregated && v.nightSessions && v.nightSessions.length) ? v.nightSessions : [v];
    var any = false, snore = 0, snoreMin = 0, pause = 0, maxPause = 0, quietF = 0, totalF = 0, interrupted = 0, measurable = false;
    list.forEach(function (x) {
      var pat = x && x.pattern;
      if (!pat) return;
      any = true;
      snore += pat.snoreCount || 0;
      snoreMin += pat.snoreMinutes || 0;
      if (pat.pauseCount != null) { pause += pat.pauseCount; measurable = true; }
      if (pat.maxPauseSec != null) maxPause = Math.max(maxPause, pat.maxPauseSec);
      quietF += pat.quietFrames || 0;
      totalF += pat.totalFrames || 0;
      interrupted += pat.interruptedCount || 0;
    });
    if (!any) return null;
    return {
      snoreCount: snore, snoreMinutes: snoreMin,
      pauseCount: measurable ? pause : null,
      maxPauseSec: measurable ? maxPause : null,
      quietPct: totalF > 0 ? Math.max(0, Math.min(100, Math.round((quietF / totalF) * 100))) : null,
      interruptedCount: interrupted
    };
  }
  function telemetryInfo(r, endAt) {
    var t = telemetryTotals(r);
    var pat = r.patternSnapshot || patternFromRec(r);
    var info = {
      sensitivity: r.session.sensitivity || micSensitivity,
      durationSec: Math.max(0, Math.round((endAt - r.session.startAt) / 1000)),
      coughCount: t.coughCount,
      loudCount: t.loudCount,
      snoreCount: pat.snoreCount,
      snoreMinutes: pat.snoreMinutes,
      quietPct: pat.quietPct,
      interruptedCount: pat.interruptedCount
    };
    if (pat.pauseCount != null) info.pauseCount = pat.pauseCount;
    if (pat.maxPauseSec != null) info.maxPauseSec = pat.maxPauseSec;
    if (r.lastFloor != null) info.bgDb = r.lastFloor;
    if (r.peakDb != null) info.peakDb = r.peakDb;
    if (endAt != null) info.endedAt = endAt;
    return info;
  }
  function telemetryStart(r) {
    try {
      if (!T || !r || r.testMode || r.telemetry) return;
      r.telemetry = T.newSession(r.session.startAt);
      T.start(r.telemetry, { sensitivity: r.session.sensitivity || micSensitivity });
      clearInterval(r.telemetryTimer);
      r.telemetryTimer = setInterval(function () { if (rec === r) telemetryHeartbeat(r); }, TELEMETRY_HEARTBEAT_MS);
    } catch (e) { /* 텔레메트리는 화면·기록을 절대 막지 않는다 */ }
  }
  function telemetryHeartbeat(r) {
    try {
      if (!T || !r || r.testMode || !r.telemetry) return;
      T.heartbeat(r.telemetry, telemetryInfo(r, null));
    } catch (e) { /* noop */ }
  }
  function telemetryEnd(r, endAt, kind) {
    try {
      if (!T || !r || r.testMode || !r.telemetry) return;
      clearInterval(r.telemetryTimer);
      r.telemetryTimer = null;
      if (kind === 'interrupt') T.interrupt(r.telemetry, telemetryInfo(r, endAt));
      else T.stop(r.telemetry, Object.assign(telemetryInfo(r, endAt), { condition: r.session.condition }));
    } catch (e) { /* noop */ }
  }

  /* ================== 측정 시작 ================== */
  function showMicMsg(text, withFallback) {
    var sheet = el('micSheet');
    var box = el('micMsg');
    if (box) { box.textContent = text; box.hidden = false; }
    var row = el('micFallbackRow');
    if (row) row.hidden = !withFallback;
    if (sheet) sheet.hidden = false;
    document.body.classList.add('sheet-lock');
  }
  function hideMicMsg() {
    var sheet = el('micSheet');
    if (sheet) sheet.hidden = true;
    var row = el('micFallbackRow');
    if (row) row.hidden = true;
    document.body.classList.remove('sheet-lock');
  }

  function micFailureInfo(reason) {
    var P = platformInfo();
    if (reason === 'denied') {
      if (P.ios && P.safari) return { title: '마이크 권한이 거부됐어요', msg: '마이크 권한이 거부됐어요. 아이폰은 설정 앱 → Safari → 마이크를 켠 뒤 일반 탭에서 페이지를 새로 열어 다시 눌러 주세요. 오늘은 측정 없이 아침 자가 체크만 남길 수 있어요.', fb: true };
      if (P.ios) return { title: '마이크 권한이 거부됐어요', msg: '마이크 권한이 거부됐어요. 아이폰은 Safari 일반 탭에서 열고, 설정 앱 → Safari → 마이크를 켠 뒤 다시 눌러 주세요. 오늘은 측정 없이 아침 자가 체크만 남길 수 있어요.', fb: true };
      return { title: '마이크 권한이 거부됐어요', msg: '마이크 권한이 거부됐어요. 주소창의 자물쇠(또는 사이트 설정) → 마이크를 ‘허용’으로 바꾸고 다시 눌러 주세요. 오늘은 측정 없이 아침 자가 체크만 남길 수 있어요.', fb: true };
    }
    if (reason === 'timeout') {
      if (P.ios && P.safari) return { title: '마이크가 응답하지 않아요', msg: '아이폰 Safari에서 25초 안에 마이크 응답이 없었어요. 권한 팝업이 뜨면 [허용]을 눌러 주세요. 계속 안 되면 일반 탭(개인정보 보호 브라우징 아님)에서 다시 시도하고, 설정 앱 → Safari → 마이크도 확인해 주세요.', fb: true };
      if (P.ios && P.inApp) return { title: '마이크가 응답하지 않아요', msg: '인앱 브라우저에서는 아이폰 마이크 권한이 막힐 수 있어요. Safari 일반 탭에서 열어 주세요. 아래 테스트 모드로 야간 화면을 먼저 확인해 보셔도 돼요.', fb: true };
      if (P.ios) return { title: '마이크가 응답하지 않아요', msg: '25초 안에 마이크 응답이 없었어요. 주소창의 마이크 권한을 [허용]으로 바꾸거나 Safari에서 열어 주세요. 아래 테스트 모드로 야간 화면을 먼저 확인해 보셔도 돼요.', fb: true };
      return { title: '마이크가 응답하지 않아요', msg: '인앱 브라우저나 권한 설정 때문에 마이크가 막혔어요. 25초 안에 응답이 없어 멈췄어요. Chrome에서 열거나 아래 테스트 모드로 야간 화면을 먼저 확인해 보세요.', fb: true };
    }
    if (reason === 'nodevice') return { title: '마이크를 찾지 못했어요', msg: '마이크를 찾지 못했어요. 마이크가 있는 기기에서 다시 시도해 주세요. 오늘은 측정 없이 아침 자가 체크만 남길 수 있어요.', fb: true };
    if (reason === 'busy') return { title: '마이크가 다른 앱에서 쓰이고 있어요', msg: '마이크가 다른 앱에서 쓰이고 있어요. 통화·녹음 앱을 닫고 다시 눌러 주세요.', fb: false };
    if (reason === 'insecure') return { title: 'https 주소에서만 마이크를 쓸 수 있어요', msg: '마이크는 https 주소에서만 쓸 수 있어요. https://bamsumcheck.diariolabs.com/?start=1 로 열어 주세요.', fb: false };
    if (reason === 'unsupported') return { title: '이 브라우저는 마이크를 지원하지 않아요', msg: '이 브라우저는 마이크 측정을 지원하지 않아요. 크롬·사파리 최신 버전에서 열어 주세요. 오늘은 측정 없이 아침 자가 체크만 남길 수 있어요.', fb: true };
    return { title: '마이크를 시작하지 못했어요', msg: '인앱 브라우저나 권한 설정 때문에 마이크가 막혔어요. 잠시 뒤 다시 시도해 주세요. 오늘은 측정 없이 아침 자가 체크만 남길 수 있어요.', fb: true };
  }

  /* iOS Safari 에서는 “Chrome에서 열기”라고 안내하지 않는다 — Safari 설정·일반 탭 안내로 맞춘다 */
  function copyButtonDefaultLabel() {
    var P = platformInfo();
    if (P.ios && P.safari) return '이 페이지 주소 복사';
    if (P.ios) return '주소 복사 (Safari에서 열기)';
    return '주소 복사 (Chrome에서 열기)';
  }

  function showMicSheet(reason) {
    var info = micFailureInfo(reason || 'error');
    var sheet = el('micSheet');
    var title = el('micSheetTitle');
    if (title) title.textContent = info.title;
    showMicMsg(info.msg, info.fb);
    if (sheet) sheet.setAttribute('data-reason', reason || 'error');
    var cb = el('micCopyBtn');
    if (cb) cb.textContent = copyButtonDefaultLabel();
    var rb = el('micRetryBtn');
    if (rb) { try { rb.focus({ preventScroll: true }); } catch (e) { /* noop */ } }
  }
  function handleMicFailure(reason) { showMicSheet(reason); }

  function copyChromeUrl() {
    var url = 'https://bamsumcheck.diariolabs.com/?start=1';
    function ok() {
      var P = platformInfo();
      showToast((P.ios && P.safari) ? '주소를 복사했어요. 일반 탭 주소창에 붙여 넣어 열 수 있어요.'
        : P.ios ? '주소를 복사했어요. Safari 주소창에 붙여 넣어 열어 주세요.'
          : '주소를 복사했어요. Chrome 주소창에 붙여 넣어 열어 주세요.');
      var b = el('micCopyBtn');
      if (b) { b.textContent = '복사됨 ✓'; setTimeout(function () { b.textContent = copyButtonDefaultLabel(); }, 2400); }
    }
    function fallback() {
      var ta = document.createElement('textarea');
      ta.value = url; ta.setAttribute('readonly', ''); ta.style.position = 'fixed'; ta.style.top = '0'; ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select(); try { ta.setSelectionRange(0, url.length); } catch (e) { /* noop */ }
      var done = false;
      try { done = document.execCommand('copy'); } catch (e) { done = false; }
      document.body.removeChild(ta);
      if (done) ok(); else showToast('복사가 막혀 있어요. 주소창에 https://bamsumcheck.diariolabs.com/?start=1 를 입력해 주세요.');
    }
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(url).then(ok).catch(fallback);
    else fallback();
  }

  /* ---------- 시작 상태 · 원클릭 시작 (?start=1) ---------- */
  var starting = false;      /* 마이크 여는 중 */
  var activeAttempt = null;
  var startSeq = 0;

  function setStartingUi(on) {
    starting = !!on;
    var b = el('startBtn');
    if (b) {
      b.classList.toggle('is-starting', !!on);
      b.disabled = false;
      if (on) b.setAttribute('aria-busy', 'true'); else b.removeAttribute('aria-busy');
    }
    var mailHint = el('emailHintBtn');
    if (mailHint) mailHint.hidden = !!on;
    updateCoughCalUi();
    var hint = el('stageHint');
    if (hint) {
      if (on) { hint.textContent = '권한 팝업에서 [허용]을 눌러 주세요'; hint.hidden = false; }
      else hint.hidden = true;
    }
    if (on && hint && global.navigator.permissions && global.navigator.permissions.query) {
      /* 권한이 이미 허용된 기기라면 팝업 안내 대신 준비 중 문구로 바꾼다 (지원 기기만) */
      try {
        global.navigator.permissions.query({ name: 'microphone' }).then(function (st) {
          if (!starting || !hint) return;
          if (st && st.state === 'granted') hint.textContent = '밤숨체크 시작합니다 · 마이크 준비 중';
          else if (st && st.state === 'denied') hint.textContent = '마이크 권한이 차단되어 있어요';
        }).catch(function () { /* noop */ });
      } catch (e) { /* noop */ }
    }
  }
  function clearStartingUi() { setStartingUi(false); }

  function wantsOneClickStart() {
    try {
      var q = String(global.location.search || '');
      return /(?:^|[?&])start=1(?:&|$)/.test(q);
    } catch (e) { return false; }
  }

  /* 마이크 + 화면 켜짐 유지(Wake Lock) 측정 시작. 홈의 큰 원형 버튼과 원클릭 시작이 같이 쓴다. */
  function startNightCheck(opts) {
    opts = opts || {};
    if (rec) return;
    if (coughCal) closeCoughCal();
    var now = Date.now();
    if (activeAttempt && !opts.auto && (now - activeAttempt.startedAt) < 900) return;
    var id = ++startSeq;
    if (activeAttempt) {
      activeAttempt.superseded = true;
      clearTimeout(activeAttempt.watchdog);
      activeAttempt = null;
    }
    var attempt = { id: id, auto: !!opts.auto, startedAt: now, superseded: false, watchdog: null };
    activeAttempt = attempt;
    hideMicMsg();
    if (!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia)) {
      attempt.superseded = true;
      activeAttempt = null;
      clearStartingUi();
      showMicSheet('unsupported');
      return;
    }
    hideRecoverAlert();
    setStartingUi(true);

    /* 권한 팝업([취소]/[허용])을 기다리는 동안에는 실패로 보지 않는다 — 25초의 넉넉한 상한만 둔다 */
    attempt.watchdog = setTimeout(function () {
      if (attempt.superseded || rec || activeAttempt !== attempt) return;
      attempt.superseded = true;
      activeAttempt = null;
      clearStartingUi();
      showMicSheet('timeout');
    }, MIC_WAIT_TIMEOUT_MS);

    A.start({
      onTick: onAudioTick, onEvent: onAudioEvent, onState: onAudioState,
      onTrackEnded: function () { if (rec) { noteInterruption(rec); persistRecording(); abortNightCheck('MIC_ENDED'); } },
      isStale: function () { return attempt.superseded || !!rec; }
    }).then(function (res) {
      if (attempt.superseded || activeAttempt !== attempt) {
        if (res && res.ok && !res.already && !rec) { try { A.stop(); } catch (e) { /* noop */ } }
        return;
      }
      clearTimeout(attempt.watchdog);
      activeAttempt = null;
      clearStartingUi();
      if (rec) return;
      if (!res || !res.ok) {
        var why = (res && res.reason) || 'error';
        if (why === 'cancelled') return;
        showMicSheet(why);
        return;
      }
      beginSession();
    }).catch(function () {
      if (attempt.superseded || activeAttempt !== attempt) return;
      clearTimeout(attempt.watchdog);
      activeAttempt = null;
      clearStartingUi();
      if (rec) return;
      showMicSheet('error');
    });
  }

  function onStartClick() {
    /* 측정 중이거나 중단 알림 화면이면 중앙 원형 버튼은 ■ 종료 — 종료 정리·브리핑으로 간다 */
    if (rec || scaffoldOn()) { stopNight(); return; }
    startNightCheck({ from: 'home' });
  }

  /* ---------- 홈 화면 1클릭 아이콘 안내 ---------- */
  var deferredInstall = null;

  function isStandaloneMode() {
    try {
      if (global.matchMedia && global.matchMedia('(display-mode: standalone)').matches) return true;
      if (global.navigator.standalone === true) return true;
    } catch (e) { /* noop */ }
    return false;
  }

  function initInstallHint() {
    var box = el('installHint');
    if (!box) return;
    if (isStandaloneMode()) { box.hidden = true; return; }
    var dismissed = false;
    try { dismissed = global.localStorage.getItem('bamsum.installHintDismissed') === '1'; } catch (e) { /* noop */ }
    box.hidden = dismissed;
  }

  function onInstallClick() {
    if (deferredInstall && typeof deferredInstall.prompt === 'function') {
      try { deferredInstall.prompt(); } catch (e) { /* noop */ }
      deferredInstall = null;
      return;
    }
    var g = el('installGuide');
    if (g) g.hidden = !g.hidden;
  }

  function dismissInstallHint() {
    var box = el('installHint');
    if (box) box.hidden = true;
    try { global.localStorage.setItem('bamsum.installHintDismissed', '1'); } catch (e) { /* noop */ }
  }

  function beginSession() {
    var now = Date.now();
    var nd = S.nightDateFor(now);
    /* 같은 날의 예시 세션은 실제 측정을 시작하면 정리한다 (실제 기록은 건드리지 않음) */
    S.sessionsFor(state, nd).forEach(function (x) { if (x.mode === 'DEMO') S.deleteSession(state, x.id); });

    var id = S.nextId(state);
    var session = {
      id: id, nightDate: nd, startAt: now, endAt: null, durationMin: 0,
      status: 'RECORDING', noiseFloorDb: null, interruptReason: null, mode: 'MIC',
      sensitivity: micSensitivity,
      lastSeenAt: now, hiddenGapsMs: 0, ringMarkers: [],
      pattern: { snoreCount: 0, snoreMinutes: 0, pauseCount: null, maxPauseSec: null, quietPct: null, quietFrames: 0, totalFrames: 0, interruptedCount: 0 }
    };
    state.night_sessions.push(session);
    session.condition = condition;
    selectCondition(null);
    var b0 = { sessionId: id, bucketIndex: 0, coughLikeCount: 0, loudBurstCount: 0, quietRatio: 0 };
    state.event_buckets_10m.push(b0);

    rec = {
      session: session,
      buckets: [b0],
      quietN: [0],
      totalN: [0],
      lastFloor: null,
      wakeLock: null,
      hiddenMs: 0,
      hiddenAt: null,
      persistTimer: null,
      testMode: false,
      targetMs: targetHours * 3600000,
      ringMarkers: [],
      peakDb: null,
      telemetry: null,
      telemetryTimer: null,
      interruptCount: 0,
      lastInterruptAt: 0,
      audioDown: false,
      patternSnapshot: null
    };
    wakeState = ('wakeLock' in navigator) ? 'pending' : 'unsupported';
    S.save(state);

    telemetryStart(rec);
    openBedside();
    updateWakeUi();
    requestWakeLock();
    showStartBanner('밤숨체크 시작합니다');
    showToast('밤숨체크 시작합니다');

    rec.persistTimer = setInterval(persistRecording, 2000);
  }

  function persistRecording() {
    if (!rec) return;
    var s = rec.session;
    var now = Date.now();
    s.lastSeenAt = now;
    s.durationMin = Math.max(0, Math.round((now - s.startAt) / 60000));
    s.hiddenGapsMs = rec.hiddenMs + (rec.hiddenAt ? Math.max(0, now - rec.hiddenAt) : 0);
    s.noiseFloorDb = rec.lastFloor != null ? Math.round(rec.lastFloor * 10) / 10 : null;
    s.ringMarkers = rec.ringMarkers || [];
    s.pattern = patternFromRec(rec);
    state.event_buckets_10m = state.event_buckets_10m
      .filter(function (b) { return String(b.sessionId) !== String(s.id); })
      .concat(rec.buckets);
    S.save(state);
  }

  /* 화면 숨김·오디오 중단이 같은 순간에 겹쳐도 1.5초 안에는 한 번만 센다 */
  function noteInterruption(r) {
    if (!r) return;
    var now = Date.now();
    if (r.lastInterruptAt && (now - r.lastInterruptAt) < 1500) return;
    r.lastInterruptAt = now;
    r.interruptCount = (r.interruptCount || 0) + 1;
  }

  /* ---------- 오디오 콜백 ---------- */
  function ensureBucket(bi) {
    while (rec.buckets.length <= bi) {
      rec.buckets.push({ sessionId: rec.session.id, bucketIndex: rec.buckets.length, coughLikeCount: 0, loudBurstCount: 0, quietRatio: 0 });
      rec.quietN.push(0);
      rec.totalN.push(0);
    }
  }

  function onAudioTick(stats) {
    if (!rec) return;
    var now = Date.now();
    var elapsed = now - rec.session.startAt;
    var bi = Math.floor(elapsed / 600000);
    ensureBucket(bi);
    if (stats.floor != null) rec.lastFloor = stats.floor;
    if (stats.db != null) rec.peakDb = rec.peakDb == null ? stats.db : Math.max(rec.peakDb, stats.db);
    if (stats.phase !== 'calibrating' && stats.delta != null && stats.audioState === 'running') {
      rec.totalN[bi] += 1;
      if (stats.quiet) rec.quietN[bi] += 1;
      rec.buckets[bi].quietRatio = rec.totalN[bi] ? Math.round((rec.quietN[bi] / rec.totalN[bi]) * 1000) / 1000 : 0;
    }
    updateBedside(stats, elapsed, now);
  }

  function onAudioEvent(events, stats) {
    if (!rec) return;
    var now = Date.now();
    var elapsed = Math.max(0, now - rec.session.startAt);
    var bi = Math.floor(elapsed / 600000);
    ensureBucket(bi);
    events.forEach(function (ev) {
      if (ev.type === 'coughLike') rec.buckets[bi].coughLikeCount += 1;
      else if (ev.type === 'loudBurst') rec.buckets[bi].loudBurstCount += 1;
      else return;
      if (!rec.ringMarkers) rec.ringMarkers = [];
      var marker = { elapsedMs: elapsed, kind: ev.type };
      rec.ringMarkers.push(marker);
      if (rec.ringMarkers.length > 360) rec.ringMarkers.shift();
      rec.session.ringMarkers = rec.ringMarkers;
      renderRingMarker(marker);
    });
    persistRecording();
    setText(el('bsCough'), String(stats.coughLike));
    setText(el('bsLoud'), String(stats.loudBurst));
  }

  function onAudioState(st) {
    var au = el('bsAudio');
    if (rec) {
      if (st !== 'running') {
        if (!rec.audioDown) { rec.audioDown = true; noteInterruption(rec); }
      } else {
        rec.audioDown = false;
      }
    }
    if (st !== 'running') {
      if (au) {
        au.hidden = false;
        setText(au, '마이크가 멈췄어요 — 화면을 켜 주세요. 그동안은 측정되지 않아요.');
      }
      clearTimeout(audioWatchTimer);
      audioWatchTimer = setTimeout(function () {
        if (!rec || rec.testMode) return;
        if (document.visibilityState !== 'visible') return;
        var stt = A.getStats ? A.getStats() : null;
        if (stt && stt.audioState !== 'running') abortNightCheck('AUDIO_SUSPENDED');
      }, 2000);
    } else {
      clearTimeout(audioWatchTimer);
      if (au) au.hidden = true;
    }
  }

  /* ---------- 야간 화면(단일 고정 뼈대) ---------- */
  function sensLabel() { return SENS_LABEL[micSensitivity] || '보통'; }
  function idleCalText() { return '배경 소음 — dB · 대기 중 · 민감도 ' + sensLabel(); }

  /* 대기 화면: 중앙 원 아래 고정 영역에 같은 높이의 플레이스홀더를 둔다 (레이아웃 점프 0) */
  function resetScopeIdle() {
    setText(el('bsCough'), '—');
    setText(el('bsLoud'), '—');
    setText(el('bsDelta'), '배경 대비 — dB');
    setText(el('bsFloor'), '배경 — dB');
    setText(el('bsCal'), idleCalText());
    setText(el('bsElapsed'), '00:00:00');
    setText(el('bsClock'), fmtHM(new Date()));
    setText(el('bsWake'), '');
    var wk = el('bsWake'); if (wk) wk.className = 'bs-wake';
    var fill = el('bsMeterFill');
    if (fill) { fill.__v = '0.00'; fill.style.transform = 'scaleX(0)'; fill.classList.remove('hot'); }
    var au = el('bsAudio'); if (au) au.hidden = true;
    var al = el('bsAlert'); if (al) al.hidden = true;
    var wp = el('ring');
    if (wp) wp.classList.remove('is-done');
    var arc = el('homeRingArc');
    if (arc) { arc.style.strokeDashoffset = '0'; }
    clearRingDots();
    setText(el('bsRemain'), fmtHMS(targetHours * 3600000));
    setText(el('bsRingK'), '남은 권장 수면');
    setText(el('bsTargetLabel'), '권장 수면 ' + targetHours + '시간');
  }

  function updateStartButtonState() {
    var b = el('startBtn');
    var label = el('startBtnText');
    var active = !!rec || scaffoldOn();
    if (label) label.textContent = active ? '종료' : '시작';
    if (b) b.setAttribute('aria-label', active ? '밤숨체크 종료' : '오늘 밤 체크 시작');
    var dl = el('dockStartLabel');
    if (dl) dl.textContent = (active || scaffoldOn()) ? '측정' : '시작';
  }

  function showStartBanner(text) {
    var b = el('bsStartBanner');
    if (!b) return;
    b.textContent = text;
    b.hidden = false;
    clearTimeout(startBannerTimer);
    startBannerTimer = setTimeout(function () { b.hidden = true; }, 3000);
  }

  function openBedside() {
    var tm = !!(rec && rec.testMode);
    document.body.style.overflow = 'hidden';
    document.body.classList.add('is-recording', 'bedside-on');
    document.body.classList.remove('drawer-open', 'home-top');
    try { global.scrollTo(0, 0); } catch (e) { /* noop */ }
    setText(el('bsBrandText'), tm ? '밤숨체크 · 화면 테스트' : '밤숨체크 · 측정 중');
    setText(el('bsZero'), tm ? '마이크 없음 (화면 테스트)' : '원본 음성 0 B');
    setText(el('bsClock'), fmtHM(new Date()));
    setText(el('bsElapsed'), '00:00:00');
    setText(el('bsCough'), tm ? '—' : '0');
    setText(el('bsLoud'), tm ? '—' : '0');
    setText(el('bsDelta'), tm ? '마이크 없음 · 소리 측정 안 함' : '배경 소음 보정 중…');
    setText(el('bsFloor'), tm ? '' : '배경 — dB');
    setText(el('bsCal'), tm ? '화면 테스트 모드 — 어두운 화면만 확인해요 · 민감도 ' + sensLabel() : '배경 소음 보정 중… (5초) · 민감도 ' + sensLabel());
    var fill = el('bsMeterFill');
    if (fill) { fill.__v = '0.00'; fill.style.transform = 'scaleX(0)'; fill.classList.remove('hot'); }
    var au = el('bsAudio'); if (au) au.hidden = true;
    var al = el('bsAlert'); if (al) al.hidden = true;
    setText(el('stopBtnLabel'), '종료');
    clearRingDots();
    if (rec && rec.ringMarkers && rec.ringMarkers.length) rec.ringMarkers.forEach(renderRingMarker);
    updateSleepRing(0);
    updateStartButtonState();
    updateWakeUi();
    applyBedsideDim();
    updateCoughCalUi();
    setDockActive('dockStart');
    var sb = el('startBtn');
    if (sb) { sb.disabled = false; try { sb.focus({ preventScroll: true }); } catch (e) { /* noop */ } }
  }

  function closeBedside() {
    document.body.classList.remove('is-recording', 'bedside-on', 'drawer-open');
    document.body.style.overflow = '';
    clearBedsideDim();
    resetScopeIdle();
    updateStartButtonState();
    updateBattHomeVisibility();
    updateCoughCalUi();
    setDockActive('dockStart');
    var st = el('startBtn');
    if (st) { try { st.focus({ preventScroll: true }); } catch (e) { /* noop */ } }
  }

  function updateBedside(stats, elapsed, now) {
    var d = new Date(now);
    setText(el('bsClock'), fmtHM(d));
    var sec = Math.max(0, Math.floor(elapsed / 1000));
    setText(el('bsElapsed'), S.pad2(Math.floor(sec / 3600)) + ':' + S.pad2(Math.floor((sec % 3600) / 60)) + ':' + S.pad2(sec % 60));

    var fill = el('bsMeterFill');
    if (stats.phase === 'calibrating' || stats.delta == null) {
      setText(el('bsDelta'), '배경 소음 보정 중…');
      setText(el('bsFloor'), '배경 — dB');
      if (fill) { fill.style.transform = 'scaleX(0)'; fill.classList.remove('hot'); }
      var rem = Math.max(0, Math.ceil((A.CFG.calibInitialMs - elapsed) / 1000));
      setText(el('bsCal'), '배경 소음 보정 중… (' + rem + '초) · 민감도 ' + sensLabel());
    } else {
      var delta = stats.delta;
      if (fill) {
        var sv = clamp(delta / 24, 0, 1).toFixed(2);
        if (fill.__v !== sv) {
          fill.__v = sv;
          fill.style.transform = 'scaleX(' + sv + ')';
          fill.classList.toggle('hot', delta >= 15);
        }
      }
      setText(el('bsDelta'), '배경 대비 ' + (delta >= 0 ? '+' : '') + delta.toFixed(0) + ' dB');
      setText(el('bsFloor'), '배경 ' + stats.floor.toFixed(1) + ' dB');
      if (stats.phase === 'refining') setText(el('bsCal'), '배경 소음 ' + stats.floor.toFixed(1) + ' dB · 첫 5분 동안 자동 조정 중 · 민감도 ' + (SENS_LABEL[micSensitivity] || '보통'));
      else setText(el('bsCal'), '배경 소음 ' + stats.floor.toFixed(1) + ' dB · 보정 완료 · 민감도 ' + (SENS_LABEL[micSensitivity] || '보통'));
    }
    setText(el('bsCough'), String(stats.coughLike));
    setText(el('bsLoud'), String(stats.loudBurst));

    var au = el('bsAudio');
    if (au) {
      if (stats.audioState !== 'running') {
        au.hidden = false;
        setText(au, '마이크가 멈췄어요 — 화면을 켜 주세요. 그동안은 측정되지 않아요.');
      } else {
        au.hidden = true;
      }
    }
    updateSleepRing(elapsed);
  }

  /* ---------- 마이크 없이 야간 화면 테스트 (mode: MANUAL · 소리 측정 없음) ---------- */
  function updateBedsideManual() {
    if (!rec || !rec.testMode) return;
    var now = Date.now();
    var elapsed = now - rec.session.startAt;
    setText(el('bsClock'), fmtHM(new Date(now)));
    setText(el('bsElapsed'), fmtHMS(elapsed));
    updateSleepRing(elapsed);
    persistRecording();
  }

  function startManualBedside() {
    if (rec) return;
    hideMicMsg();
    hideRecoverAlert();
    activeAttempt = null;
    clearStartingUi();
    var now = Date.now();
    var nd = S.nightDateFor(now);
    S.sessionsFor(state, nd).forEach(function (x) { if (x.mode === 'DEMO') S.deleteSession(state, x.id); });
    var id = S.nextId(state);
    var session = {
      id: id, nightDate: nd, startAt: now, endAt: null, durationMin: 0,
      status: 'RECORDING', noiseFloorDb: null, interruptReason: null, mode: 'MANUAL',
      lastSeenAt: now, hiddenGapsMs: 0, ringMarkers: []
    };
    state.night_sessions.push(session);
    rec = {
      session: session, buckets: [], quietN: [], totalN: [], lastFloor: null,
      wakeLock: null, hiddenMs: 0, hiddenAt: null, persistTimer: null,
      testMode: true, targetMs: targetHours * 3600000, ringMarkers: []
    };
    wakeState = ('wakeLock' in navigator) ? 'pending' : 'unsupported';
    S.save(state);
    openBedside();
    updateBedsideManual();
    updateWakeUi();
    requestWakeLock();
    rec.persistTimer = setInterval(updateBedsideManual, 1000);
    showStartBanner('밤숨체크 시작합니다 · 화면 테스트');
    showToast('밤숨체크 시작합니다 — 마이크 없이 화면만 켜요.');
  }

  /* ---------- 중단(이상 동작) 처리 · 시각 기록 ---------- */
  function abortNightCheck(reason, atTs) {
    if (!rec) return;
    var r = rec;
    rec = null;
    clearTimeout(audioWatchTimer);
    clearInterval(r.persistTimer);
    var patternSnapA = patternFromRec(r);
    r.patternSnapshot = patternSnapA;
    try { A.stop(); } catch (e) { /* noop */ }
    releaseWakeLock(r);
    var ts = typeof atTs === 'number' ? atTs : Date.now();
    var s = r.session;
    s.pattern = patternSnapA;
    s.endAt = ts;
    s.interruptedAt = ts;
    s.status = 'INTERRUPTED';
    s.interruptReason = reason || 'MIC_ERROR';
    s.durationMin = Math.max(0, Math.round((ts - s.startAt) / 60000));
    s.hiddenGapsMs = r.hiddenMs + (r.hiddenAt ? Math.max(0, ts - r.hiddenAt) : 0);
    s.noiseFloorDb = r.lastFloor != null ? Math.round(r.lastFloor * 10) / 10 : null;
    s.ringMarkers = r.ringMarkers || [];
    state.event_buckets_10m = state.event_buckets_10m
      .filter(function (b) { return String(b.sessionId) !== String(s.id); })
      .concat(r.buckets || []);
    refreshWeek();
    S.save(state);
    telemetryEnd(r, ts, 'interrupt');

    var msg = interruptMessage(ts, s.interruptReason);
    setText(el('bsBrandText'), '밤숨체크 · 측정 중단됨');
    setText(el('bsAlertMsg'), msg);
    var al = el('bsAlert'); if (al) al.hidden = false;
    setText(el('stopBtnLabel'), '종료');
    updateStartButtonState();
    var rb = el('bsRestartBtn');
    if (rb) { try { rb.focus({ preventScroll: true }); } catch (e) { /* noop */ } }
    showToast(msg);
  }

  function restartFromBedside() {
    var al = el('bsAlert'); if (al) al.hidden = true;
    document.body.classList.remove('is-recording', 'bedside-on', 'drawer-open');
    document.body.style.overflow = '';
    clearBedsideDim();
    resetScopeIdle();
    updateStartButtonState();
    startNightCheck({ from: 'home' });
  }

  function showRecoverAlert(s) {
    if (!s) return;
    var tr = s.interruptedAt || s.endAt || s.lastSeenAt || s.startAt;
    var node = el('recoverAlertMsg');
    if (node) node.textContent = interruptMessage(tr, s.interruptReason) + ' — 다시 시작할 수 있어요.';
    var a = el('recoverAlert');
    if (a) a.hidden = false;
  }
  function hideRecoverAlert() {
    var a = el('recoverAlert');
    if (a) a.hidden = true;
  }

  /* ---------- 종료 브리핑 (글상자 + 기기 내장 한국어 음성) ---------- */
  var VOICE_KEY = 'bamsum.voiceBriefing';
  var voiceBriefingOn = true;
  var lastBriefText = '';

  function loadVoiceBriefing() {
    try {
      var v = global.localStorage.getItem(VOICE_KEY);
      if (v === '0') voiceBriefingOn = false;
      else if (v === '1') voiceBriefingOn = true;
    } catch (e) { /* noop */ }
    updateVoiceUi();
  }
  function updateVoiceUi() {
    var b = el('voiceBriefToggle');
    if (!b) return;
    b.setAttribute('aria-checked', voiceBriefingOn ? 'true' : 'false');
    b.classList.toggle('is-on', voiceBriefingOn);
    b.textContent = voiceBriefingOn ? '켜짐' : '꺼짐';
  }
  function setVoiceBriefing(on) {
    voiceBriefingOn = !!on;
    try { global.localStorage.setItem(VOICE_KEY, voiceBriefingOn ? '1' : '0'); } catch (e) { /* noop */ }
    updateVoiceUi();
    if (!voiceBriefingOn) { try { if (global.speechSynthesis) global.speechSynthesis.cancel(); } catch (e) { /* noop */ } }
  }

  function buildBriefingText(s) {
    if (!s) return '밤숨체크를 종료합니다. 원본 음성은 저장하지 않았어요.';
    var b = S.bucketsFor(state, s.id);
    var t = S.totals(b);
    var night = S.nightViewFrom(state, s);
    var parts = [];
    if (s.status === 'INTERRUPTED') {
      var ts = s.interruptedAt || s.endAt || s.lastSeenAt || s.startAt;
      parts.push(interruptMessage(ts, s.interruptReason) + '.');
    }
    parts.push('밤숨체크를 종료합니다.');
    if (s.mode === 'MANUAL') {
      parts.push('마이크 없이 화면 테스트만 했어요. 소리 기록은 없어요.');
    } else {
      parts.push(durationText(s) + ' 동안 기침 유사 ' + t.cough + '회, 큰 소리 ' + t.loud + '회 기록됐어요.');
    }
    if (night && night.aggregated && (night.sessionCount > 1 || !S.isRealMicSession(s))) {
      var nt = S.viewTotals(state, night);
      parts.push('같은 밤 마이크 측정 ' + night.sessionCount + '회 합산: 총 ' + durationText(night) + ' 동안 기침 유사 ' + nt.cough + '회, 큰 소리 ' + nt.loud + '회예요.');
    }
    parts.push('원본 음성은 저장하지 않았어요.');
    return parts.join(' ');
  }

  function speakBrief(text) {
    if (!voiceBriefingOn || !text) return;
    try {
      if (!global.speechSynthesis || typeof global.SpeechSynthesisUtterance !== 'function') return;
      global.speechSynthesis.cancel();
      var u = new global.SpeechSynthesisUtterance(text);
      u.lang = 'ko-KR';
      u.rate = 1;
      u.pitch = 1;
      u.volume = 1;
      var voices = global.speechSynthesis.getVoices ? global.speechSynthesis.getVoices() : [];
      for (var i = 0; i < voices.length; i++) {
        if (voices[i].lang && voices[i].lang.toLowerCase().indexOf('ko') === 0) { u.voice = voices[i]; break; }
      }
      global.speechSynthesis.speak(u);
    } catch (e) { /* noop */ }
  }

  function showBriefing(s, completed) {
    showNightReport(s, completed);
    lastBriefText = buildBriefingText(s);
    var tx = el('briefText');
    if (tx) tx.textContent = lastBriefText;
    var box = el('briefBox');
    if (box) { box.hidden = false; box.scrollTop = 0; }
    updateBriefMail(s);
    autoSendSummary(s);
    speakBrief(lastBriefText);
  }
  function hideBriefing() {
    var box = el('briefBox');
    if (box) box.hidden = true;
    try { if (global.speechSynthesis) global.speechSynthesis.cancel(); } catch (e) { /* noop */ }
  }

  /* ---------- 화면 켜짐 유지 (Screen Wake Lock) ---------- */
  function wakeText() {
    if (wakeState === 'held') return '화면 켜짐 유지 중';
    if (wakeState === 'unsupported') return '미지원 시 화면 유지 필요';
    if (wakeState === 'denied') return '화면 유지 요청 거부됨 — 화면을 켜 둔 채 유지 필요';
    if (wakeState === 'released') return '화면 유지 풀림 — 화면을 켜 둔 채 유지 필요';
    if (wakeState === 'pending') return '화면 켜짐 유지 요청 중…';
    return '';
  }

  function updateWakeUi() {
    var node = el('bsWake');
    if (!node) return;
    var txt = wakeText();
    setText(node, txt);
    node.className = 'bs-wake' + (wakeState === 'unsupported' || wakeState === 'pending' ? ' warn' : (wakeState === 'denied' || wakeState === 'released' ? ' bad' : ''));
  }

  function requestWakeLock() {
    if (!rec) return;
    if (!('wakeLock' in navigator)) { wakeState = 'unsupported'; updateWakeUi(); return; }
    if (document.visibilityState !== 'visible') return;
    wakeState = 'pending';
    updateWakeUi();
    navigator.wakeLock.request('screen').then(function (wl) {
      if (!rec) { try { wl.release(); } catch (e) { /* noop */ } return; }
      rec.wakeLock = wl;
      wakeState = 'held';
      updateWakeUi();
      wl.addEventListener('release', function () {
        if (rec && rec.wakeLock === wl) {
          rec.wakeLock = null;
          if (wakeState === 'held') {
            wakeState = 'released';
            updateWakeUi();
            if (document.visibilityState === 'visible') setTimeout(requestWakeLock, 300);
          }
        }
      });
    }).catch(function () {
      if (rec && wakeState !== 'held') { wakeState = 'denied'; updateWakeUi(); }
    });
  }

  function releaseWakeLock(r) {
    if (r && r.wakeLock) {
      try { r.wakeLock.release(); } catch (e) { /* noop */ }
      r.wakeLock = null;
    }
    wakeState = 'idle';
  }

  /* ---------- 아침 종료 ---------- */
  function stopNight() {
    if (!rec) {
      /* 중단 알림 상태로 뼈대가 열려 있으면 종료로 정리하고 브리핑을 보여 준다 */
      if (scaffoldOn()) {
        var latest = S.latestSessionFor(state, viewNight) || S.latestSession(state);
        closeBedside();
        renderAll();
        if (latest && latest.status === 'INTERRUPTED') showBriefing(latest);
        scrollToEl(el('morning'));
      }
      return;
    }
    var r = rec;
    rec = null;
    clearTimeout(audioWatchTimer);
    clearInterval(r.persistTimer);
    var patternSnap = patternFromRec(r);
    r.patternSnapshot = patternSnap;
    A.stop();
    releaseWakeLock(r);

    var endAt = Date.now();
    var s = r.session;
    s.pattern = patternSnap;
    s.endAt = endAt;
    s.status = 'COMPLETED';
    s.interruptReason = r.testMode ? 'MANUAL_TEST' : 'USER_STOP';
    s.durationMin = Math.max(0, Math.round((endAt - s.startAt) / 60000));
    s.hiddenGapsMs = r.hiddenMs + (r.hiddenAt ? Math.max(0, endAt - r.hiddenAt) : 0);
    s.noiseFloorDb = r.lastFloor != null ? Math.round(r.lastFloor * 10) / 10 : null;
    s.ringMarkers = r.ringMarkers || [];
    state.event_buckets_10m = state.event_buckets_10m
      .filter(function (b) { return String(b.sessionId) !== String(s.id); })
      .concat(r.buckets || []);
    var wasTwo = state.betaDates.length === 2;
    refreshWeek();
    S.save(state);
    telemetryEnd(r, endAt, 'stop');

    closeBedside();
    viewNight = s.nightDate;
    renderAll();
    showBriefing(s, wasTwo && state.betaDates.length === 3);
    scrollToEl(el('morning'));
  }

  /* ================== 베타 테스트 요약 복사 ================== */
  function betaNoteValue() {
    var n = el('betaNote');
    return n ? String(n.value || '').trim() : '';
  }

  function buildBetaText(sessionForced) {
    var L = [];
    var dates = threeDates();
    var s = sessionForced ? S.nightViewFrom(state, sessionForced) : nightViewDefault();
    L.push('[밤숨체크 베타 테스트 요약]');
    if (s) {
      var b = S.viewBuckets(state, s);
      var t = S.viewTotals(state, s);
      var chk = S.nightCheck(state, s);
      var noRec = (s.interruptReason === 'MIC_DENIED' || s.interruptReason === 'MANUAL' || s.mode === 'MANUAL');
      var end = s.endAt != null ? s.endAt : (s.lastSeenAt != null ? s.lastSeenAt : s.startAt);
      var tag = dayTagForDate(s.nightDate);
      L.push('날짜: ' + s.nightDate + (tag ? ' (' + tag + ')' : ''));
      L.push('측정 시간: ' + (noRec ? '측정 없음' : fmtHM(new Date(s.startAt)) + ' ~ ' + fmtHM(new Date(end)) + ' (' + durationText(s) + ')'));
      if (s.aggregated) {
        L.push('같은 밤 합산: ' + nightSummaryText(s));
        if (s.sessionCount > 1) {
          L.push('측정별 기록 (측정 사이 멈춘 시간 제외):');
          s.nightSessions.forEach(function (x, i) {
            if (i < 8) L.push(sessionBreakdownText(x, i));
          });
          if (s.nightSessions.length > 8) L.push('… 외 ' + (s.nightSessions.length - 8) + '회도 위 합계에 포함');
        }
        if (sessionForced && !S.isRealMicSession(sessionForced)) L.push('안내: 마지막 종료 기록은 실제 마이크 측정이 아니어서 합산에서 제외했어요.');
      }
      L.push('모드: ' + (s.mode === 'DEMO' ? '예시 데이터 (DEMO)' : s.mode === 'MANUAL' ? '마이크 없음 (화면 테스트 · MANUAL)' : '마이크 측정 (MIC · 화면 켜 둔 상태)'));
      L.push('중단 여부: ' + statusBeta(s));
      if (s.status === 'INTERRUPTED') {
        var stopTs = s.interruptedAt || s.endAt || s.lastSeenAt || s.startAt;
        L.push('멈춤 시각: ' + fmtClock(stopTs) + ' (사유: ' + reasonLabel(s.interruptReason) + ')');
      }
      L.push('기침 유사 총계: ' + (b.length ? t.cough + '회' : '—') + ' / 큰 소리 구간 총계: ' + (b.length ? t.loud + '회' : '—'));
      var pat = viewPattern(s);
      if (pat) {
        L.push('[참고용 소리 패턴 · 의료 판단 아님]');
        L.push('코골이 유사(저주파 지속 소리 추정): ' + pat.snoreCount + '회 · 감지된 분 ' + pat.snoreMinutes + '분');
        L.push('코골이 유사 구간 사이 10초 이상 정적 간격: ' + (pat.pauseCount == null ? '측정 안 됨(코골이 유사 감지 부족)' : pat.pauseCount + '회 · 최대 ' + pat.maxPauseSec + '초'));
        L.push('조용한 시간 비율: ' + (pat.quietPct == null ? '—' : pat.quietPct + '%'));
        L.push('화면 숨김·마이크 중단: ' + pat.interruptedCount + '회');
      }
      if (s.noiseFloorDb != null) L.push('배경 소음: ' + s.noiseFloorDb.toFixed(1) + ' dB');
      L.push('소리 민감도: ' + (s.aggregated && s.sensitivities.length > 1
        ? s.sensitivities.map(function (v) { return SENS_LABEL[v] || '보통'; }).join(' / ')
        : (SENS_LABEL[s.sensitivity] || '보통')));
      L.push('아침 체크: 입마름 ' + (chk && chk.dryMouth ? 'O' : 'X') + ' · 가슴 답답함 ' + (chk && chk.chestDiscomfort ? 'O' : 'X') +
        ' · 아침 피로감 ' + (chk && chk.daytimeFatigue ? 'O' : 'X') + ' · 동거인 목격 ' + (chk && chk.partnerNoticed ? 'O' : 'X'));
      L.push('메모: ' + ((chk && chk.memo) ? chk.memo : '(없음)'));
    } else {
      L.push('측정 시간: 아직 기록 없음');
    }
    L.push('오탐 체감 자리: ' + (betaNoteValue() || '(옆 사람·선풍기·TV 때문에 잘못 잡힌 시간대를 적어 주세요)'));
    L.push('최근 3일: ' + dates.map(function (nd) {
      var x = S.nightViewFor(state, nd);
      if (!x) return shortDate(nd) + ' 기록 없음';
      var tx = S.viewTotals(state, x);
      var tagTxt = x.mode === 'DEMO' ? '(예시)' : x.mode === 'MANUAL' ? '(화면 테스트)' : x.status === 'INTERRUPTED' ? '(중단됨)' : x.interruptReason === 'MIC_DENIED' ? '(권한 거부)' : x.interruptReason === 'MANUAL' ? '(수동)' : '';
      return shortDate(nd) + ' 기침 유사 ' + tx.cough + '·큰 소리 ' + tx.loud + tagTxt + (x.aggregated ? ' (' + nightSummaryText(x) + ')' : '');
    }).join(' / '));
    L.push('원본 음성 저장 0 B · 음성 전송 없음 · 익명 수치만 기록');
    return L.join('\n');
  }

  function copyBetaSummary() {
    var text = buildBetaText();
    var fb = el('copyFallback');
    function ok() {
      if (fb) fb.hidden = true;
      showToast('베타 테스트 요약을 복사했어요 — 카톡·메일·설문에 붙여 넣어 주세요.');
    }
    function legacy() {
      if (!fb) { showToast('복사가 막혀 있어요. 화면의 요약을 길게 눌러 복사해 주세요.'); return; }
      fb.hidden = false;
      fb.value = text;
      var done = false;
      try {
        fb.focus();
        fb.select();
        fb.setSelectionRange(0, text.length);
        done = document.execCommand('copy');
      } catch (e) { done = false; }
      if (done) ok();
      else {
        showToast('자동 복사가 막혀 있어요. 아래 칸의 글을 길게 눌러 복사해 주세요.');
        scrollToEl(fb);
      }
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(ok).catch(legacy);
    } else {
      legacy();
    }
  }

  /* ================== 오프라인 [? 도와줘] ================== */
  var FAQS = [
    {
      id: 'perm', chip: '마이크 권한 허용법',
      keys: ['권한', '마이크', '허용', '차단', 'permission', '안떠', '안떠요'],
      a: '‘오늘 밤 체크 시작’을 누르면 브라우저가 마이크 권한을 물어요. ‘허용’을 누르면 돼요. 실수로 ‘차단’했다면 주소창 왼쪽의 자물쇠·설정 아이콘 → 사이트 설정 → 마이크를 ‘허용’으로 바꾸고 새로고침해 주세요. 아이폰 사파리는 설정 앱 → Safari → 마이크를 켜고, 개인정보 보호 브라우징(시크릿 탭)이 아닌 일반 탭에서 열어 주세요. 권한을 허용하지 않아도 ‘아침 자가 체크’만 따로 남길 수 있어요.'
    },
    {
      id: 'wake', chip: '화면 꺼짐·화면 유지 안내',
      keys: ['화면', '꺼짐', '꺼져', '꺼지', '잠금', '켜짐', '충전', '배터리', '웨이크', 'wake', '절전', '밝기'],
      a: '웹 주소에서는 화면이 꺼지거나 다른 앱으로 가면 마이크 측정이 멈춰요(브라우저 보안 정책). 그래서 ‘오늘 밤 체크 시작’을 누르면 화면 켜짐 유지를 요청하고, 가능한 기기에서는 화면이 꺼지지 않게 어두운 야간 화면으로 바뀌어요. 충전기를 꽂고 화면을 켜 둔 채 두세요. 잠금화면에서 밤새 측정하는 기능은 추후 안드로이드 앱에서 지원할 예정이에요.'
    },
    {
      id: 'zero', chip: '원본 음성 0 B 원리',
      keys: ['원본', '0 b', '0b', '녹음', '음성', '전송', '서버', '파일', '0바이트', '저장'],
      a: '마이크 소리는 기기 안에서만 ‘얼마나 큰 소리인지(음량)’와 ‘얼마나 길게 이어지는지’, ‘얼마나 잦게 떨리는지’ 같은 숫자로 바뀌어요. 녹음 파일은 만들지 않고, 소리 데이터는 메모리에서 바로 버려요. 녹음 파일·음성 데이터는 어디로도 보내지 않아요(음성 전송 0 B). 측정 시작·종료 시각, 기침 유사·큰 소리 횟수, 배경 dB, 민감도, 기기 종류 같은 익명 숫자 요약만 별도로 기록돼요.'
    },
    {
      id: 'false', chip: '선풍기·옆 사람 오탐 안내',
      keys: ['선풍기', '오탐', '옆 사람', '옆사람', '티비', 'tv', '반려', '에어컨', '소음', '잘못', '코고'],
      a: '이 도구는 소리 크기와 길이만 보는 단순 규칙이라, 선풍기·에어컨·TV·반려동물·옆 사람의 기침이나 뒤척임 소리도 ‘기침 유사 소리’나 ‘큰 소리 구간’으로 함께 세어질 수 있어요. 시작 후 5초 동안 배경 소음을 보정하고 첫 5분 동안 계속 맞춰 가지만, 완벽하지 않아요. 설정의 ‘소리 민감도’(낮음 / 보통 / 높음)로 문턱을 바꿀 수 있고, 매우 조용한 방에서 오탐이 잦으면 ‘낮음’을 골라 보세요. 실제와 다른 부분은 ‘베타 테스트 요약 복사’의 오탐 체감 메모에 적어 주세요.'
    },
    {
      id: 'pdf', chip: '3일 누적·PDF 저장법',
      keys: ['3일 누적', '3일', '누적', 'pdf', '저장법', '인쇄', '출력', '프린트', 'a4', '요약'],
      a: '기록은 이 브라우저에만 최근 3일(D-2 · D-1 · 오늘) 저장돼요. ‘진료 상담 참고용 1장 요약’에서 ‘1장 A4 PDF로 인쇄·저장’을 누르고 인쇄 창에서 ‘PDF로 저장’을 고르면 A4 1장으로 저장돼요. 같은 요약을 글로 복사하려면 ‘베타 테스트 요약 복사’를 누르세요.'
    },
    {
      id: 'beta', chip: '베타 한계·정식 앱 안내',
      keys: ['베타', '한계', '앱', '안드로이드', '정식', 'apk', '언제', '출시', '백그라운드'],
      a: '지금은 웹 베타 테스트예요. 화면을 켜 둔 동안만 측정되고, 브라우저를 닫거나 화면이 꺼지면 기록이 끊겨 ‘측정 중단됨’으로 표시돼요. 잠금화면 백그라운드 측정, 충전할 때 알림으로 시작하기, 더 정확한 소리 구분은 추후 안드로이드 앱에서 지원할 예정이에요. 이 도구는 가정용 참고 도구이며 의학적 판단을 대신하지 않아요.'
    }
  ];

  var EMERGENCY_KEYS = [
    '숨안쉬어짐', '숨안쉬어', '숨을안쉬', '숨이안쉬', '숨못쉬', '숨을못', '숨멈춤', '숨멈춰', '숨을멈',
    '가슴통증', '가슴이아프', '가슴아파', '가슴이아', '실신', '응급', '119', '호흡곤란', '입술파래', '파래짐',
    '의식', '쓰러', '청색'
  ];

  function normText(s) { return String(s == null ? '' : s).toLowerCase().replace(/\s+/g, ''); }

  function isEmergency(q) {
    var n = normText(q);
    if (!n) return false;
    for (var i = 0; i < EMERGENCY_KEYS.length; i++) {
      if (n.indexOf(EMERGENCY_KEYS[i]) >= 0) return true;
    }
    return false;
  }

  function findFaq(q) {
    var n = normText(q);
    var best = null, bestLen = 0;
    FAQS.forEach(function (f) {
      f.keys.forEach(function (k) {
        var kk = normText(k);
        if (kk && n.indexOf(kk) >= 0 && kk.length > bestLen) { best = f; bestLen = kk.length; }
      });
    });
    return best;
  }

  function clearFaqActive() {
    document.querySelectorAll('#faqChips .faq-chip').forEach(function (b) { b.classList.remove('active'); });
  }

  function showFaqAnswer(f) {
    var em = el('faqEmergency'), ans = el('faqAnswer');
    if (em) em.hidden = true;
    if (!ans) return;
    ans.innerHTML = '<h3>' + esc(f.chip) + '</h3><p>' + esc(f.a) + '</p>';
    ans.hidden = false;
    clearFaqActive();
    var chip = document.querySelector('#faqChips .faq-chip[data-faq="' + f.id + '"]');
    if (chip) chip.classList.add('active');
  }

  function showEmergency() {
    var em = el('faqEmergency'), ans = el('faqAnswer');
    if (ans) { ans.hidden = true; ans.innerHTML = ''; }
    if (em) em.hidden = false;
    clearFaqActive();
  }

  function buildFaqChips() {
    var box = el('faqChips');
    if (!box) return;
    box.innerHTML = FAQS.map(function (f) {
      return '<button type="button" class="faq-chip" data-faq="' + f.id + '">' + esc(f.chip) + '</button>';
    }).join('');
    box.querySelectorAll('.faq-chip').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var f = null;
        FAQS.forEach(function (x) { if (x.id === btn.getAttribute('data-faq')) f = x; });
        if (f) showFaqAnswer(f);
      });
    });
  }

  function onFaqInput() {
    var q = el('faqSearch') ? el('faqSearch').value : '';
    var em = el('faqEmergency'), ans = el('faqAnswer');
    if (!q.trim()) {
      if (em) em.hidden = true;
      if (ans) { ans.hidden = true; ans.innerHTML = ''; }
      clearFaqActive();
      return;
    }
    /* 응급 키워드를 항상 먼저 본다 */
    if (isEmergency(q)) { showEmergency(); return; }
    if (q.trim().length < 2) return;
    var f = findFaq(q);
    if (f) { showFaqAnswer(f); return; }
    if (em) em.hidden = true;
    if (ans) {
      ans.innerHTML = '<h3>찾는 답을 못 찾았어요</h3><p>아래 6개 항목 중에서 골라 보세요. 지금 응급 증상이 있다면 망설이지 말고 119에 연락해 주세요.</p>';
      ans.hidden = false;
    }
    clearFaqActive();
  }

  function openFaq() {
    var d = el('faqDialog');
    if (!d) return;
    var s = el('faqSearch');
    if (s) s.value = '';
    var em = el('faqEmergency'); if (em) em.hidden = true;
    var ans = el('faqAnswer'); if (ans) { ans.hidden = true; ans.innerHTML = ''; }
    clearFaqActive();
    if (typeof d.showModal === 'function') {
      if (!d.open) d.showModal();
    } else {
      d.setAttribute('open', '');
    }
    var cl = el('faqClose');
    if (cl) { try { cl.focus({ preventScroll: true }); } catch (e) { cl.focus(); } }
  }

  function closeFaq() {
    var d = el('faqDialog');
    if (!d) return;
    if (typeof d.close === 'function' && d.open) d.close();
    else d.removeAttribute('open');
    var fab = el('faqFab');
    if (fab) { try { fab.focus({ preventScroll: true }); } catch (e) { /* noop */ } }
  }

  /* ================== 이벤트 연결 ================== */
  function setDockActive(id) {
    ['dockStart', 'dockInfo', 'dockSettings'].forEach(function (k) {
      var b = el(k);
      if (!b) return;
      var on = k === id;
      b.classList.toggle('is-active', on);
      if (on) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current');
    });
  }

  /* 측정 중에는 하단 [정보]·[설정]이 측정을 끊지 않고 드로어로 같은 내용을 보여 준다 */
  function openDrawer(targetId) {
    var d = el('drawer');
    if (!d) return;
    document.body.classList.add('drawer-open');
    d.scrollTop = 0;
    var t = targetId ? el(targetId) : null;
    if (t) { try { t.scrollIntoView({ behavior: 'auto', block: 'start' }); } catch (e) { /* noop */ } }
  }

  function closeDrawer() {
    document.body.classList.remove('drawer-open');
  }

  function scrollDockTo(id) {
    hideBriefing();
    setDockActive(id);
    if (scaffoldOn()) {
      closeDrawer();
      if (id === 'dockStart') return;
      openDrawer(id === 'dockInfo' ? 'infoSec' : 'settingsSec');
      return;
    }
    if (id === 'dockStart') {
      hideMicMsg();
      clearStartingUi();
      try { global.scrollTo({ top: 0, behavior: prefersReduced() ? 'auto' : 'smooth' }); } catch (e) { global.scrollTo(0, 0); }
      return;
    }
    var target = el(id === 'dockInfo' ? 'infoSec' : 'settingsSec');
    if (target) scrollToEl(target);
  }

  function updateDockActive() {
    if (scaffoldOn()) return;
    var settings = el('settingsSec'), info = el('infoSec');
    if (!settings || !info) return;
    var st = settings.getBoundingClientRect().top;
    var it = info.getBoundingClientRect().top;
    if (st <= 120) setDockActive('dockSettings');
    else if (it <= 120) setDockActive('dockInfo');
    else setDockActive('dockStart');
  }

  /* 홈에서는 첫 화면(중앙 잠자기 아이콘)이 보일 때만 왼쪽 배터리 바를 살짝 보여 주고, 스크롤하면 숨긴다 */
  function updateBattHomeVisibility() {
    var hero = document.querySelector('.hero.stage');
    if (!hero) return;
    var onTop = hero.getBoundingClientRect().bottom > 240;
    document.body.classList.toggle('home-top', !rec && onTop);
  }

  function bindStaticEvents() {
    var startBtn = el('startBtn');
    if (startBtn) startBtn.addEventListener('click', onStartClick);
    var installBtn = el('installBtn');
    if (installBtn) installBtn.addEventListener('click', onInstallClick);
    var installClose = el('installClose');
    if (installClose) installClose.addEventListener('click', dismissInstallHint);
    global.addEventListener('beforeinstallprompt', function (e) {
      e.preventDefault();
      deferredInstall = e;
      var box = el('installHint');
      if (box) box.hidden = false;
    });
    global.addEventListener('appinstalled', function () {
      deferredInstall = null;
      var box = el('installHint');
      if (box) box.hidden = true;
    });
    /* 종료는 중앙 원형 버튼(#startBtn) 안의 ■ 종료(#stopBtn) — 버튼 클릭 하나로 처리한다 */
    var demoBtn = el('demoBtn');
    if (demoBtn) demoBtn.addEventListener('click', onDemoClick);
    var resetBtn = el('resetBtn');
    if (resetBtn) resetBtn.addEventListener('click', onResetClick);
    var manualBtn = el('manualBtn');
    if (manualBtn) manualBtn.addEventListener('click', function () { hideMicMsg(); createManualSession('MIC_DENIED'); });
    var pdfBtn = el('pdfBtn');
    if (pdfBtn) pdfBtn.addEventListener('click', function () { global.print(); });
    var copyBtn = el('copyBtn');
    if (copyBtn) copyBtn.addEventListener('click', copyBetaSummary);

    /* 마이크 복구 시트 버튼 */
    var micCopy = el('micCopyBtn');
    if (micCopy) micCopy.addEventListener('click', copyChromeUrl);
    var micTest = el('micTestBtn');
    if (micTest) micTest.addEventListener('click', startManualBedside);
    var micRetry = el('micRetryBtn');
    if (micRetry) micRetry.addEventListener('click', function () { hideMicMsg(); startNightCheck({ from: 'home' }); });
    var micClose = el('micCloseBtn');
    if (micClose) micClose.addEventListener('click', function () { hideMicMsg(); clearStartingUi(); });
    var micBack = el('micSheetBackdrop');
    if (micBack) micBack.addEventListener('click', function () { hideMicMsg(); clearStartingUi(); });

    /* 중단 알림 · 복구 */
    var bsRestart = el('bsRestartBtn');
    if (bsRestart) bsRestart.addEventListener('click', restartFromBedside);
    var bsAlertClose = el('bsAlertClose');
    if (bsAlertClose) bsAlertClose.addEventListener('click', function () {
      closeBedside();
      renderAll();
    });
    var recRestart = el('recoverRestartBtn');
    if (recRestart) recRestart.addEventListener('click', function () { hideRecoverAlert(); startNightCheck({ from: 'home' }); });
    var recClose = el('recoverCloseBtn');
    if (recClose) recClose.addEventListener('click', hideRecoverAlert);

    /* 종료 브리핑 */
    var briefReplay = el('briefReplayBtn');
    if (briefReplay) briefReplay.addEventListener('click', function () { speakBrief(lastBriefText); });
    var briefClose = el('briefCloseBtn');
    if (briefClose) briefClose.addEventListener('click', hideBriefing);

    /* 설정: 소리 민감도 */
    document.querySelectorAll('.sens-pill').forEach(function (b) {
      b.addEventListener('click', function () { setMicSensitivity(b.getAttribute('data-sens')); });
    });
    var sensCycleBtn = el('sensCycleBtn');
    if (sensCycleBtn) sensCycleBtn.addEventListener('click', function () {
      var order = ['low', 'normal', 'high'];
      var idx = order.indexOf(micSensitivity);
      setMicSensitivity(order[(idx + 1) % order.length]);
    });
    /* 설정: 권장 수면 시간 · 음성 브리핑 · 테스트 · 도움말 */
    document.querySelectorAll('.target-pill').forEach(function (b) {
      b.addEventListener('click', function () {
        var v = parseInt(b.getAttribute('data-hours'), 10);
        saveTargetHours(v);
        showToast('권장 수면 시간을 ' + v + '시간으로 설정했어요.');
      });
    });
    var voiceToggle = el('voiceBriefToggle');
    if (voiceToggle) voiceToggle.addEventListener('click', function () { setVoiceBriefing(!voiceBriefingOn); });
    /* 설정: 초저조도 디밍 */
    var dimToggle = el('dimModeToggle');
    if (dimToggle) dimToggle.addEventListener('click', function () { setDimMode(!dimModeOn); });
    document.querySelectorAll('.dim-pill').forEach(function (b) {
      b.addEventListener('click', function () { setDimLevel(b.getAttribute('data-dimlevel')); });
    });
    /* 설정: 종료 요약 이메일 · 선택 웹훅 */
    var sumEmail = el('summaryEmail');
    if (sumEmail) {
      sumEmail.addEventListener('input', onSummaryEmailInput);
      sumEmail.addEventListener('change', onSummaryEmailInput);
    }
    var sumConsent = el('summaryConsent');
    if (sumConsent) sumConsent.addEventListener('change', onSummaryConsentChange);
    var sumClear = el('summaryEmailClear');
    if (sumClear) sumClear.addEventListener('click', clearSummaryEmail);
    var sumWebhook = el('summaryWebhook');
    if (sumWebhook) {
      sumWebhook.addEventListener('input', onSummaryWebhookInput);
      sumWebhook.addEventListener('change', onSummaryWebhookInput);
    }
    var emailHint = el('emailHintBtn');
    if (emailHint) emailHint.addEventListener('click', function () {
      scrollToEl(el('summaryMailRow') || el('settingsSec'));
      var em = el('summaryEmail');
      if (em) { try { em.focus({ preventScroll: true }); } catch (e) { /* noop */ } }
    });
    /* 내 기침 1번 맞춰 보기 (선택): 홈 안내 · 설정 버튼 · 시트 */
    var calHint = el('coughCalHintBtn');
    if (calHint) calHint.addEventListener('click', function () {
      scrollToEl(el('coughCalRow') || el('settingsSec'));
      var cb = el('coughCalBtn');
      if (cb) { try { cb.focus({ preventScroll: true }); } catch (e) { /* noop */ } }
    });
    var calBtn = el('coughCalBtn');
    if (calBtn) calBtn.addEventListener('click', openCoughCal);
    var calReset = el('coughCalReset');
    if (calReset) calReset.addEventListener('click', resetUserProfile);
    var calClose = el('coughCalClose');
    if (calClose) calClose.addEventListener('click', closeCoughCal);
    var calDone = el('coughCalDone');
    if (calDone) calDone.addEventListener('click', closeCoughCal);
    var calRetry = el('coughCalRetry');
    if (calRetry) calRetry.addEventListener('click', openCoughCal);
    var calBack = el('coughCalBackdrop');
    if (calBack) calBack.addEventListener('click', closeCoughCal);
    /* 야간 화면을 한 번 탭하면 4초 동안 잠깐 밝게 (중앙 ■ 종료 버튼 탭은 바로 종료) */
    document.addEventListener('click', function (e) {
      if (!dimActive()) return;
      var t = e.target;
      if (t && t.closest && t.closest('#startBtn')) return;
      liftDim();
    }, true);
    var settingsTest = el('settingsTestBtn');
    if (settingsTest) settingsTest.addEventListener('click', startManualBedside);
    var settingsHelp = el('settingsHelpBtn');
    if (settingsHelp) settingsHelp.addEventListener('click', openFaq);

    /* 하단 고정 메뉴 (시작 · 정보 · 설정) */
    var ds = el('dockStart');
    if (ds) ds.addEventListener('click', function () { scrollDockTo('dockStart'); });
    var di = el('dockInfo');
    if (di) di.addEventListener('click', function () { scrollDockTo('dockInfo'); });
    var dst = el('dockSettings');
    if (dst) dst.addEventListener('click', function () { scrollDockTo('dockSettings'); });
    var dockTick = false;
    document.addEventListener('scroll', function () {
      if (dockTick) return;
      dockTick = true;
      global.requestAnimationFrame(function () { dockTick = false; updateDockActive(); updateBattHomeVisibility(); });
    }, { passive: true });

    var fab = el('faqFab');
    if (fab) fab.addEventListener('click', openFaq);
    var fclose = el('faqClose');
    if (fclose) fclose.addEventListener('click', closeFaq);
    var fdlg = el('faqDialog');
    if (fdlg) {
      fdlg.addEventListener('click', function (e) { if (e.target === fdlg) closeFaq(); });
      fdlg.addEventListener('cancel', function (e) { e.preventDefault(); closeFaq(); });
      fdlg.addEventListener('keydown', function (e) { if (e.key === 'Escape' || e.key === 'Esc') { e.preventDefault(); closeFaq(); } });
    }
    var fsearch = el('faqSearch');
    if (fsearch) fsearch.addEventListener('input', onFaqInput);
    var furgent = el('faqUrgent');
    if (furgent) furgent.addEventListener('click', function () {
      var s = el('faqSearch'); if (s) s.value = '';
      showEmergency();
    });
    buildFaqChips();

    document.addEventListener('keydown', function (e) {
      if ((e.key === 'Escape' || e.key === 'Esc')) {
        var csheet = el('coughCalSheet');
        if (csheet && !csheet.hidden) { closeCoughCal(); return; }
        var sheet = el('micSheet');
        if (sheet && !sheet.hidden) { hideMicMsg(); clearStartingUi(); return; }
        if (document.body.classList.contains('drawer-open')) { closeDrawer(); setDockActive('dockStart'); }
      }
    });

    document.addEventListener('visibilitychange', function () {
      if (!rec) return;
      if (document.visibilityState === 'hidden') {
        rec.hiddenAt = Date.now();
        noteInterruption(rec);
        persistRecording();
        telemetryHeartbeat(rec);
      } else {
        if (rec.hiddenAt) {
          var gap = Date.now() - rec.hiddenAt;
          if (gap >= 30000) {
            /* 긴 화면 잠금·종료 구간: 멈춘 시각을 화면이 꺼진 시점으로 기록 */
            var hiddenAt = rec.hiddenAt;
            abortNightCheck('SCREEN_OFF', hiddenAt);
            return;
          }
          if (gap > 1500) {
            rec.hiddenMs += gap;
            if (!rec.hiddenGapsNoted) rec.hiddenGapsNoted = true;
          }
          rec.hiddenAt = null;
          persistRecording();
        }
        if (wakeState !== 'held' && wakeState !== 'unsupported') requestWakeLock();
        /* 잠깐 다녀온 뒤에는 오디오가 다시 살아나는지 확인 */
        if (!rec.testMode && A.resume) {
          A.resume().then(function (ok) {
            if (rec && !rec.testMode && !ok && document.visibilityState === 'visible') {
              var stt = A.getStats ? A.getStats() : null;
              if (stt && stt.audioState !== 'running') abortNightCheck('AUDIO_SUSPENDED');
            }
          }).catch(function () { /* noop */ });
        }
      }
    });
    global.addEventListener('pagehide', function () { if (rec) { persistRecording(); telemetryHeartbeat(rec); } });
    global.addEventListener('beforeunload', function () { if (rec) persistRecording(); });
    global.addEventListener('error', function () {
      if (rec) abortNightCheck('JS_ERROR');
    });
    global.addEventListener('unhandledrejection', function () {
      if (rec) abortNightCheck('UNHANDLED_REJECTION');
    });
  }

  /* ================== 시작 ================== */
  function init() {
    var autoStart = wantsOneClickStart();
    state = S.load();
    var recovered = recoverInterrupted();
    refreshWeek();
    S.save(state);
    viewNight = S.currentNightDate();
    if (!S.latestSessionFor(state, viewNight)) {
      var latest = S.latestSession(state);
      if (latest) viewNight = latest.nightDate;
    }
    loadTargetHours();
    loadSensitivity();
    loadUserProfile();
    loadVoiceBriefing();
    loadDimSettings();
    loadSummaryMail();
    consumeWebhookParam();
    initBattery();
    buildRingTicks();
    updateTargetUi();
    bindStaticEvents();
    el('conditions').addEventListener('click', function (e) {
      if (e.target.tagName === 'BUTTON') selectCondition(condition === e.target.textContent ? null : e.target.textContent);
    });
    renderAll();
    resetScopeIdle();
    updateStartButtonState();
    setDockActive('dockStart');
    updateBattHomeVisibility();
    setInterval(function () { if (!scaffoldOn()) setText(el('bsClock'), fmtHM(new Date())); }, 30000);
    if (recovered && recovered.length) {
      var lastRec = recovered[recovered.length - 1];
      showRecoverAlert(lastRec);
      showToast(interruptMessage(lastRec.interruptedAt || lastRec.endAt, lastRec.interruptReason) + ' — 다시 시작할 수 있어요.');
    }
    initInstallHint();
    /* 홈 화면 아이콘(/?start=1)으로 열면 한 번도 안 누르고 바로 시작을 시도한다.
       막히면 화면 안쪽 복구 시트가 바로 뜨고, 홈의 하단 메뉴는 그대로 보인다. */
    if (autoStart && !rec) {
      setTimeout(function () {
        if (!rec) startNightCheck({ auto: true });
      }, 50);
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();

  /* 테스트에서 들여다보기 위한 최소 공개 (읽기 전용 목적) */
  global.BamApp = {
    getState: function () { return state; },
    getViewNight: function () { return viewNight; },
    isRecording: function () { return !!rec; },
    getTargetHours: function () { return targetHours; },
    getSensitivity: function () { return micSensitivity; },
    getUserProfile: function () { return userProfile ? JSON.parse(JSON.stringify(userProfile)) : null; },
    getCoughCalState: function () { return { busy: !!(coughCal || (A.isCalibrating && A.isCalibrating())), view: coughCalViewPhase }; },
    getDimMode: function () { return dimModeOn; },
    getDimLevel: function () { return dimLevel; },
    getBatteryInfo: function () { return { supported: battery.supported, level: battery.level, charging: battery.charging, estimatePct: batteryEstimatePct() }; },
    getRingMarkers: function () { return (rec && rec.ringMarkers) ? rec.ringMarkers.slice() : []; },
    buildBetaText: buildBetaText,
    isEmergency: isEmergency,
    findFaq: findFaq,
    platform: platformInfo
  };
})(window);
