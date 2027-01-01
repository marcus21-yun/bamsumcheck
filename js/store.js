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
    s.week = Array.isArray(raw.week) ? raw.week.filter(function (row) {
      return row && /^\d{4}-\d{2}-\d{2}$/.test(row.date) && Array.isArray(row.values) &&
        row.values.length === 5 && row.values.every(function (n) { return n === null || isFiniteNum(n); });
    }).slice(-8) : [];
    s.betaDates = Array.isArray(raw.betaDates) ? raw.betaDates.filter(function (d) {
      return typeof d === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(d);
    }).slice(0, 3) : [];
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

  /* ---------- 같은 밤 실제 마이크 측정 합산 (표시 전용 · 원본 기록은 유지) ----------
     세션 시작 시각(기기 현지 시간)으로 정한 기존 nightDate를 사용한다.
     해당 날짜 12:00 ~ 다음 날 11:59:59.999 = 한 밤. 자정/정오를 넘긴 세션도 시작 시각의 밤에 전체를 둔다. */
  function isFiniteNum(v) { return typeof v === 'number' && isFinite(v); }

  function isRealMicSession(s) {
    if (!s) return false;
    if (s.mode != null && s.mode !== 'MIC') return false;
    if (s.demo || s.isDemo || s.sample || s.isSample || s.simulated || s.isSimulated) return false;
    if (s.interruptReason === 'MIC_DENIED' || s.interruptReason === 'MANUAL') return false;
    return true;
  }

  function sessionDurationMs(s) {
    var end = s.endAt != null ? s.endAt : (s.lastSeenAt != null ? s.lastSeenAt : s.startAt);
    return Math.max(0, end - s.startAt);
  }

  function copyObj(o) {
    var c = {};
    Object.keys(o).forEach(function (k) { c[k] = o[k]; });
    return c;
  }

  function nightViewFor(state, nightDate) {
    var all = sessionsFor(state, nightDate);
    var real = all.filter(isRealMicSession);
    /* 실제 측정이 없는 밤은 기존처럼 예시/화면 테스트임을 표시해 보여 준다. */
    if (!real.length) return all.length ? all[all.length - 1] : null;

    var last = real[real.length - 1];
    var view = copyObj(last);
    var buckets = [];
    var duration = 0, hidden = 0, endAt = real[0].startAt;
    var noiseSum = 0, noiseWeight = 0, noiseFallback = null;
    var sensitivities = [];

    real.forEach(function (s) {
      var d = sessionDurationMs(s);
      duration += d;
      hidden += isFiniteNum(s.hiddenGapsMs) ? Math.max(0, s.hiddenGapsMs) : 0;
      endAt = Math.max(endAt, s.startAt + d);
      if (isFiniteNum(s.noiseFloorDb)) {
        noiseFallback = s.noiseFloorDb;
        noiseSum += s.noiseFloorDb * d;
        noiseWeight += d;
      }
      var sens = s.sensitivity || 'normal';
      if (sensitivities.indexOf(sens) < 0) sensitivities.push(sens);
      bucketsFor(state, s.id).forEach(function (b) {
        if (real.length === 1) { buckets.push(b); return; }
        var c = copyObj(b);
        var offset = b.bucketIndex * 600000;
        c.chartAt = s.startAt + offset;
        c.chartNewSession = (b === bucketsFor(state, s.id)[0]);
        c.chartWeight = Math.max(0, Math.min(600000, d - offset));
        buckets.push(c);
      });
    });

    view.aggregated = true;
    view.startAt = real[0].startAt;
    view.endAt = endAt;
    view.measuredMs = duration;
    view.durationMin = Math.max(0, Math.round(duration / 60000));
    view.sessionCount = real.length;
    view.nightSessions = real;
    view.nightBuckets = buckets;
    view.sensitivities = sensitivities;
    if (real.length > 1) {
      view.hiddenGapsMs = hidden;
      view.noiseFloorDb = noiseWeight > 0 ? noiseSum / noiseWeight : noiseFallback;
      view.quietWeighted = true;
    }
    return view;
  }

  function nightViewFrom(state, s) {
    return s ? nightViewFor(state, s.nightDate) : null;
  }

  function viewBuckets(state, s) {
    if (!s) return [];
    return s.aggregated ? s.nightBuckets : bucketsFor(state, s.id);
  }

  function viewTotals(state, s) {
    var buckets = viewBuckets(state, s);
    var t = totals(buckets);
    if (s && s.quietWeighted) {
      var sum = 0, weight = 0;
      buckets.forEach(function (b) {
        if (isFiniteNum(b.quietRatio) && b.chartWeight > 0) {
          sum += b.quietRatio * b.chartWeight;
          weight += b.chartWeight;
        }
      });
      if (weight > 0) t.quietRatio = sum / weight;
    }
    return t;
  }

  /* 아침 체크도 같은 밤의 기록을 이어 쓴다. 실제 측정이 있으면 예시 체크는 섞지 않는다. */
  function nightCheckTarget(state, s) {
    if (!s) return null;
    if (!s.aggregated) return s.id;
    var all = sessionsFor(state, s.nightDate);
    for (var i = all.length - 1; i >= 0; i--) {
      if (all[i].mode !== 'DEMO' && checkFor(state, all[i].id)) return all[i].id;
    }
    return s.id;
  }

  function nightCheck(state, s) {
    return s ? checkFor(state, nightCheckTarget(state, s)) : null;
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
    fillDemo: fillDemo,
    isRealMicSession: isRealMicSession,
    sessionDurationMs: sessionDurationMs,
    nightViewFor: nightViewFor,
    nightViewFrom: nightViewFrom,
    viewBuckets: viewBuckets,
    viewTotals: viewTotals,
    nightCheckTarget: nightCheckTarget,
    nightCheck: nightCheck
  };
})(window);
