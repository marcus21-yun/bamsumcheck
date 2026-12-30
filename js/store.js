/* 밤숨체크 웹 v2 — 로컬 저장소 (localStorage 전용 · 서버 없음 · 원본 음성 0 B)
   키: bamsum.web.v1
   저장 구조: night_sessions / event_buckets_10m / morning_checks (최근 3일만 유지) */
(function (global) {
  'use strict';

  var KEY = 'bamsum.web.v1';
  var VERSION = 1;
  var MAX_DAYS = 3;
  var MEMO_MAX = 100;

  function pad2(n) { return (n < 10 ? '0' : '') + n; }

  function toYmd(d) {
    return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate());
  }

  function parseYmd(ymd) {
    var p = String(ymd).split('-');
    return new Date(+p[0], +p[1] - 1, +p[2], 12, 0, 0, 0);
  }

  function addDays(ymd, n) {
    var d = parseYmd(ymd);
    d.setDate(d.getDate() + n);
    return toYmd(d);
  }

  /* 취침 기준일: 낮 12시 이전에 시작한 측정은 전날 밤으로 묶는다. */
  function nightDateFor(ts) {
    var d = new Date(ts);
    if (d.getHours() < 12) d.setDate(d.getDate() - 1);
    return toYmd(d);
  }

  function currentNightDate() {
    return nightDateFor(Date.now());
  }

  function emptyState() {
    return { version: VERSION, seq: 0, night_sessions: [], event_buckets_10m: [], morning_checks: [] };
  }

  function sanitize(raw) {
    var s = emptyState();
    if (!raw || typeof raw !== 'object') return s;
    if (Array.isArray(raw.night_sessions)) {
      s.night_sessions = raw.night_sessions.filter(function (x) {
        return x && typeof x === 'object' && x.id != null && typeof x.startAt === 'number' && typeof x.nightDate === 'string';
      });
    }
    if (Array.isArray(raw.event_buckets_10m)) {
      s.event_buckets_10m = raw.event_buckets_10m.filter(function (x) {
        return x && typeof x === 'object' && x.sessionId != null && typeof x.bucketIndex === 'number';
      });
    }
    if (Array.isArray(raw.morning_checks)) {
      s.morning_checks = raw.morning_checks.filter(function (x) {
        return x && typeof x === 'object' && x.sessionId != null;
      });
    }
    s.seq = typeof raw.seq === 'number' && isFinite(raw.seq) ? raw.seq : 0;
    s.night_sessions.forEach(function (x) {
      if (typeof x.id === 'number' && x.id > s.seq) s.seq = x.id;
    });
    return s;
  }

  function load() {
    try {
      var txt = global.localStorage.getItem(KEY);
      if (!txt) return emptyState();
      return sanitize(JSON.parse(txt));
    } catch (e) {
      return emptyState();
    }
  }

  function save(state) {
    try {
      global.localStorage.setItem(KEY, JSON.stringify(state));
      return true;
    } catch (e) {
      return false;
    }
  }

  function clearAll() {
    try { global.localStorage.removeItem(KEY); } catch (e) { /* noop */ }
  }

  function nextId(state) {
    state.seq = (state.seq || 0) + 1;
    return state.seq;
  }

  /* 최근 3일(D-2 · D-1 · 오늘) 밖의 기록은 정리한다. */
  function prune(state) {
    var cutoff = addDays(currentNightDate(), -(MAX_DAYS - 1));
    var keep = {};
    state.night_sessions = state.night_sessions.filter(function (s) {
      if (s.nightDate >= cutoff) { keep[String(s.id)] = true; return true; }
      return false;
    });
    state.event_buckets_10m = state.event_buckets_10m.filter(function (b) { return keep[String(b.sessionId)]; });
    state.morning_checks = state.morning_checks.filter(function (c) { return keep[String(c.sessionId)]; });
    return state;
  }

  function sessionsFor(state, nightDate) {
    return state.night_sessions
      .filter(function (s) { return s.nightDate === nightDate; })
      .sort(function (a, b) { return a.startAt - b.startAt; });
  }

  function latestSessionFor(state, nightDate) {
    var list = sessionsFor(state, nightDate);
    return list.length ? list[list.length - 1] : null;
  }

  function latestSession(state) {
    var best = null;
    state.night_sessions.forEach(function (s) {
      if (!best || s.startAt > best.startAt) best = s;
    });
    return best;
  }

  function getSession(state, id) {
    for (var i = 0; i < state.night_sessions.length; i++) {
      if (String(state.night_sessions[i].id) === String(id)) return state.night_sessions[i];
    }
    return null;
  }

  function bucketsFor(state, sessionId) {
    return state.event_buckets_10m
      .filter(function (b) { return String(b.sessionId) === String(sessionId); })
      .sort(function (a, b) { return a.bucketIndex - b.bucketIndex; });
  }

  function checkFor(state, sessionId) {
    for (var i = 0; i < state.morning_checks.length; i++) {
      if (String(state.morning_checks[i].sessionId) === String(sessionId)) return state.morning_checks[i];
    }
    return null;
  }

  function upsertCheck(state, sessionId, patch) {
    var row = checkFor(state, sessionId);
    if (!row) {
      row = { sessionId: sessionId, dryMouth: false, chestDiscomfort: false, daytimeFatigue: false, partnerNoticed: false, memo: '' };
      state.morning_checks.push(row);
    }
    if (patch) {
      ['dryMouth', 'chestDiscomfort', 'daytimeFatigue', 'partnerNoticed'].forEach(function (k) {
        if (typeof patch[k] === 'boolean') row[k] = patch[k];
      });
      if (typeof patch.memo === 'string') row.memo = patch.memo.slice(0, MEMO_MAX);
    }
    return row;
  }

  function deleteSession(state, id) {
    state.night_sessions = state.night_sessions.filter(function (s) { return String(s.id) !== String(id); });
    state.event_buckets_10m = state.event_buckets_10m.filter(function (b) { return String(b.sessionId) !== String(id); });
    state.morning_checks = state.morning_checks.filter(function (c) { return String(c.sessionId) !== String(id); });
  }

  /* 10분 버킷 합계와 조용한 시간 비율 */
  function totals(buckets) {
    var cough = 0, loud = 0, qSum = 0, qN = 0;
    (buckets || []).forEach(function (b) {
      cough += b.coughLikeCount || 0;
      loud += b.loudBurstCount || 0;
      if (typeof b.quietRatio === 'number' && isFinite(b.quietRatio)) { qSum += b.quietRatio; qN += 1; }
    });
    return { cough: cough, loud: loud, quietRatio: qN ? qSum / qN : null, buckets: (buckets || []).length };
  }

  function hasRealRecords(state) {
    return state.night_sessions.some(function (s) { return s.mode !== 'DEMO'; });
  }

  /* ---------- 예시 3일 데이터 (DEMO) ---------- */
  function mulberry32(seed) {
    var a = seed >>> 0;
    return function () {
      a = (a + 0x6D2B79F5) >>> 0;
      var t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function spreadCounts(buckets, total, rng, field) {
    var placed = 0, guard = 0;
    while (placed < total && guard < 600) {
      guard++;
      var idx = Math.floor(rng() * buckets.length);
      if (idx < 0 || idx >= buckets.length) continue;
      if (buckets[idx][field] >= 3) continue;
      buckets[idx][field] += 1;
      placed++;
    }
  }

  function demoNight(state, nightDate, startH, startM, durMin, floorDb, coughTotal, loudTotal, seed) {
    var start = parseYmd(nightDate);
    start.setHours(startH, startM, 0, 0);
    var startAt = start.getTime();
    var endAt = startAt + durMin * 60000;
    var id = nextId(state);
    state.night_sessions.push({
      id: id,
      nightDate: nightDate,
      startAt: startAt,
      endAt: endAt,
      durationMin: durMin,
      status: 'COMPLETED',
      noiseFloorDb: floorDb,
      interruptReason: null,
      mode: 'DEMO'
    });

    var n = Math.max(1, Math.ceil(durMin / 10));
    var rng = mulberry32(seed);
    var rows = [];
    for (var i = 0; i < n; i++) {
      rows.push({
        sessionId: id,
        bucketIndex: i,
        coughLikeCount: 0,
        loudBurstCount: 0,
        quietRatio: Math.round((0.70 + rng() * 0.22) * 100) / 100
      });
    }
    spreadCounts(rows, coughTotal, rng, 'coughLikeCount');
    spreadCounts(rows, loudTotal, rng, 'loudBurstCount');
    for (var j = 0; j < rows.length; j++) state.event_buckets_10m.push(rows[j]);
    return id;
  }

  function fillDemo(state, nowTs) {
    var now = nowTs || Date.now();
    state.night_sessions = [];
    state.event_buckets_10m = [];
    state.morning_checks = [];

    var today = nightDateFor(now);
    var d2 = addDays(today, -2);
    var d1 = addDays(today, -1);

    var s2 = demoNight(state, d2, 23, 5, 477, 31.4, 9, 4, 11);
    var s1 = demoNight(state, d1, 22, 48, 487, 33.8, 13, 5, 29);
    demoNight(state, today, 23, 0, 480, 30.6, 11, 6, 47);

    upsertCheck(state, s2, {
      dryMouth: true, chestDiscomfort: false, daytimeFatigue: true, partnerNoticed: false,
      memo: '아침에 입이 자꾸 말라요'
    });
    upsertCheck(state, s1, {
      dryMouth: true, chestDiscomfort: false, daytimeFatigue: true, partnerNoticed: true,
      memo: '옆에서 한 번 깼대요'
    });
    return state;
  }

  global.BamStore = {
    KEY: KEY,
    MAX_DAYS: MAX_DAYS,
    MEMO_MAX: MEMO_MAX,
    pad2: pad2,
    toYmd: toYmd,
    parseYmd: parseYmd,
    addDays: addDays,
    nightDateFor: nightDateFor,
    currentNightDate: currentNightDate,
    emptyState: emptyState,
    sanitize: sanitize,
    load: load,
    save: save,
    clearAll: clearAll,
    nextId: nextId,
    prune: prune,
    sessionsFor: sessionsFor,
    latestSessionFor: latestSessionFor,
    latestSession: latestSession,
    getSession: getSession,
    bucketsFor: bucketsFor,
    checkFor: checkFor,
    upsertCheck: upsertCheck,
    deleteSession: deleteSession,
    totals: totals,
    hasRealRecords: hasRealRecords,
    fillDemo: fillDemo
  };
})(window);
