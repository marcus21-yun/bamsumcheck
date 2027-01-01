/* 밤숨체크 — 익명 수치 텔레메트리 (Supabase · INSERT 전용 공개 키)
   - 원본 음성·이름·이메일·전화번호 등 개인정보는 보내지 않는다: 숫자와 짧은 enum(기기 종류·민감도·버전)만.
   - 공개(publishable) 키만 사용하며, 서버 테이블은 anon INSERT 전용(RLS · SELECT/UPDATE/DELETE 차단)이다.
   - 네트워크가 없거나 실패해도 예외를 밖으로 내보내지 않는다 — 화면·기존 기록·요약 메일을 절대 막지 않는다. */
(function (global) {
  'use strict';

  var SUPABASE_URL = 'https://zynrvdbrcwybubgbihsd.supabase.co';
  var SUPABASE_KEY = 'sb_publishable_GFZKpVGdAFb55eVT95yGLw_vd4NU-C8';
  var ENDPOINT = SUPABASE_URL + '/rest/v1/bamsum_sessions';
  var APP_VERSION = 'web-20270101f';
  var HEARTBEAT_MS = 300000; /* 5분 */
  var HEARTBEAT_DEBOUNCE_MS = 2000; /* 탭 숨김+pagehide 동시 발생 시 heartbeat 중복 행 방지 */

  function platform() {
    var ua = '';
    var nav = global.navigator || {};
    try { ua = String(nav.userAgent || ''); } catch (e) { /* noop */ }
    var iOS = /iPad|iPhone|iPod/.test(ua) || (nav.platform === 'MacIntel' && (nav.maxTouchPoints || 0) > 1);
    var android = /Android/i.test(ua);
    var inApp = /(KAKAOTALK|Instagram|FBAN|FBAV|Line\/|NAVER|DaumApps|MicroMessenger|Twitter|TikTok|Snapchat|Threads|Musical_ly|aweme|; wv\)|GSA\/)/i.test(ua);
    var safari = !inApp && /Version\//.test(ua) && /Safari\//.test(ua) && !/(CriOS|FxiOS|EdgiOS|OPiOS|Chrome|Chromium|Android)/i.test(ua);
    var device = iOS ? 'ios' : android ? 'android' : (/(Windows|Macintosh|Linux|X11|CrOS)/.test(ua) ? 'desktop' : 'other');
    var shortUa = device === 'ios' ? (safari ? 'iOS/Safari' : inApp ? 'iOS/in-app' : 'iOS/other')
      : device === 'android' ? (/Chrome/i.test(ua) ? 'Android/Chrome' : 'Android/other')
        : device === 'desktop' ? 'Desktop/browser' : 'other';
    return { ios: iOS, android: android, safari: safari, inApp: inApp, deviceType: device, uaShort: shortUa };
  }

  function uuid() {
    try {
      if (global.crypto && typeof global.crypto.randomUUID === 'function') return global.crypto.randomUUID();
    } catch (e) { /* noop */ }
    var b = new Uint8Array(16);
    var i;
    try {
      if (global.crypto && global.crypto.getRandomValues) global.crypto.getRandomValues(b);
      else for (i = 0; i < 16; i++) b[i] = Math.floor(Math.random() * 256);
    } catch (e) {
      for (i = 0; i < 16; i++) b[i] = Math.floor(Math.random() * 256);
    }
    b[6] = (b[6] & 0x0f) | 0x40;
    b[8] = (b[8] & 0x3f) | 0x80;
    var h = [];
    for (i = 0; i < 16; i++) h.push((b[i] + 0x100).toString(16).slice(1));
    return h.slice(0, 4).join('') + '-' + h.slice(4, 6).join('') + '-' + h.slice(6, 8).join('') + '-' + h.slice(8, 10).join('') + '-' + h.slice(10, 16).join('');
  }

  function iso(ms) {
    try { return new Date(ms).toISOString(); } catch (e) { return new Date().toISOString(); }
  }
  function clampInt(v, lo, hi) {
    var n = Math.round(Number(v));
    if (!isFinite(n)) return null;
    return Math.max(lo, Math.min(hi, n));
  }
  function roundDb(v) {
    var n = Number(v);
    if (!isFinite(n)) return null;
    return Math.max(-140, Math.min(0, Math.round(n * 10) / 10));
  }
  function pickEnum(v, allowed, fallback) {
    return allowed.indexOf(v) >= 0 ? v : fallback;
  }

  var P = platform();

  function newSession(startAt) {
    return { key: uuid(), startedAt: typeof startAt === 'number' ? startAt : Date.now(), lastHeartbeatAt: 0 };
  }

  /* 서버 CHECK 제약과 같은 범위로 숫자를 다듬는다 — 이상한 값이면 null 로 보내 제약에 걸리지 않게. */
  function buildBody(sess, eventType, info) {
    info = info || {};
    var body = {
      session_key: sess.key,
      event_type: pickEnum(eventType, ['start', 'heartbeat', 'stop', 'interrupt'], 'heartbeat'),
      started_at: iso(sess.startedAt),
      sensitivity: pickEnum(info.sensitivity, ['low', 'normal', 'high'], 'normal'),
      device_type: pickEnum(P.deviceType, ['ios', 'android', 'desktop', 'other'], 'other'),
      app_version: APP_VERSION,
      user_agent_short: P.uaShort
    };
    if (info.endedAt != null) body.ended_at = iso(info.endedAt);
    if (info.durationSec != null) { var d = clampInt(info.durationSec, 0, 86400); if (d != null) body.duration_sec = d; }
    if (info.coughCount != null) { var c = clampInt(info.coughCount, 0, 100000); if (c != null) body.cough_count = c; }
    if (info.loudCount != null) { var l = clampInt(info.loudCount, 0, 100000); if (l != null) body.loud_count = l; }
    if (info.bgDb != null) { var g = roundDb(info.bgDb); if (g != null) body.bg_db = g; }
    if (info.peakDb != null) { var k = roundDb(info.peakDb); if (k != null) body.peak_db = k; }
    /* 참고용 소리 패턴(숫자만 · 의료 지표 아님) */
    if (info.snoreCount != null) { var sn = clampInt(info.snoreCount, 0, 100000); if (sn != null) body.snore_count = sn; }
    if (info.snoreMinutes != null) { var sm = clampInt(info.snoreMinutes, 0, 1440); if (sm != null) body.snore_minutes = sm; }
    if (info.pauseCount != null) { var pc = clampInt(info.pauseCount, 0, 10000); if (pc != null) body.pause_count = pc; }
    if (info.maxPauseSec != null) { var mp = clampInt(info.maxPauseSec, 0, 86400); if (mp != null) body.max_pause_sec = mp; }
    if (info.quietPct != null) { var qr = clampInt(info.quietPct, 0, 100); if (qr != null) body.quiet_ratio = qr; }
    if (info.interruptedCount != null) { var ic = clampInt(info.interruptedCount, 0, 1000); if (ic != null) body.interrupted_count = ic; }
    if (eventType === 'stop' && info.condition) {
      body.condition_tag = pickEnum(info.condition, ['평소', '감기·기침', '피곤', '음주'], null);
    }
    return body;
  }

  function send(sess, eventType, info) {
    try {
      if (!sess || !sess.key) return false;
      if (typeof global.fetch !== 'function') return false;
      var body = buildBody(sess, eventType, info);
      var p = global.fetch(ENDPOINT, {
        method: 'POST',
        mode: 'cors',
        headers: {
          'apikey': SUPABASE_KEY,
          'Content-Type': 'application/json',
          'Prefer': 'return=minimal'
        },
        body: JSON.stringify(body),
        keepalive: true /* 탭이 닫히거나 화면이 숨겨져도 전송을 시도한다 */
      });
      // Older PostgREST schemas reject the entire insert before writing a row.
      if (body.condition_tag && p && p.then) {
        p = p.then(function (response) {
          if (response.status !== 400) return;
          return response.json().then(function (err) {
            if (err.code !== 'PGRST204' || String(err.message).indexOf('condition_tag') < 0) return;
            var legacy = Object.assign({}, info);
            delete legacy.condition;
            send(sess, eventType, legacy);
          });
        });
      }
      if (p && typeof p.catch === 'function') p.catch(function () { /* 조용히 무시 */ });
      return true;
    } catch (e) { return false; }
  }

  var api = {
    endpoint: ENDPOINT,
    appVersion: APP_VERSION,
    heartbeatMs: HEARTBEAT_MS,
    heartbeatDebounceMs: HEARTBEAT_DEBOUNCE_MS,
    platform: platform,
    newSession: newSession,
    buildBody: buildBody,
    start: function (sess, info) { return send(sess, 'start', info || {}); },
    heartbeat: function (sess, info) {
      /* visibilitychange(hidden) 와 pagehide 가 거의 동시에 불러도 2초 안에는 한 번만 보낸다 */
      try {
        if (!sess || !sess.key) return false;
        var now = Date.now();
        if (sess.lastHeartbeatAt && (now - sess.lastHeartbeatAt) < HEARTBEAT_DEBOUNCE_MS) return false;
        sess.lastHeartbeatAt = now;
      } catch (e) { return false; }
      return send(sess, 'heartbeat', info || {});
    },
    stop: function (sess, info) { return send(sess, 'stop', info || {}); },
    interrupt: function (sess, info) { return send(sess, 'interrupt', info || {}); }
  };

  global.BamTelemetry = api;
})(window);
