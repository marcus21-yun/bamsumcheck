/* 밤숨체크 웹 v2 — 온디바이스 소리 특징 추출 + 단순 규칙 집계
   - getUserMedia → AnalyserNode(시간영역 파형)만 사용
   - 원본 음성 저장 0 B: 녹음기 미사용, 파일/Blob/localStorage에 소리 데이터 미기록
   - 서버 전송 0 B: 외부 요청 없음
   규칙(SPEC.md 1차 휴리스틱 + 절대 음량 하한):
     · 첫 5초 배경 소음 보정(중앙값), 첫 5분 동안 자동 조정
     · 배경 대비 상승폭(delta)과 **절대 음량 하한(dBFS)**을 동시에(AND) 만족해야 이벤트로 센다.
       매우 조용한 침실(-77 dB 등)에서 배경 대비 +12 dB가 아직 -65 dBFS밖에 안 되는 오탐을 막는다.
     · 기침 유사: 배경 대비 +15 dB 이상 AND -46 dBFS 이상, 150~600 ms, 영교차율 중간~높음, 1초 쿨다운
     · 큰 소리: 배경 대비 +12 dB 이상 AND -42 dBFS 이상, 800 ms 이상 지속
     · 코골이 유사(v1 추정): 250 ms~8초 지속, 낮은 영교차율(저주파), 배경 대비 +12 dB·-46 dBFS 이상 → 큰 소리와 별도로 센다
     · 정적 간격(추정): 코골이 유사가 연속으로 감지된 사이의 연속 조용 구간(>=10초)만 pause 로 센다.
       조용하거나 코골이 유사가 없으면 '측정 안 됨'(null)으로 남기고, 의료 지표로 해석하지 않는다.
     · 설정의 소리 민감도(낮음 / 보통 / 높음)로 문턱을 ±4 dB 조정 */
(function (global) {
  'use strict';

  var CFG = {
    frameMs: 50,
    calibInitialMs: 5000,     /* 첫 배경 소음 보정 창 (5초) */
    calibRefineMs: 300000,    /* 첫 5분 동안 계속 조정 */
    startDeltaDb: 12,         /* 이벤트 시작: 배경 대비 +12 dB */
    endDeltaDb: 9,            /* 이벤트 끝: +9 dB 아래로 2프레임 */
    quietDeltaDb: 6,          /* 조용한 프레임 기준: 배경 대비 +6 dB 이하 */
    coughPeakDb: 15,
    coughMinMs: 150,
    coughMaxMs: 600,
    coughZcrMin: 500,         /* 초당 영교차 수 (중간~높음) */
    coughCooldownMs: 1000,
    loudPeakDb: 12,
    loudMinMs: 800,
    loudCooldownMs: 1000,
    eventMaxMs: 20000,
    /* 절대 음량 하한(dBFS). dB가 낮을수록 더 작은 소리까지 센다. */
    startAbsDb: -50,          /* 이벤트 시작 최소 음량 */
    endAbsDb: -53,            /* 이벤트 유지 최소 음량 (아래로 3 dB 여유) */
    coughPeakAbsDb: -46,      /* 기침 유사로 세려면 순간 음량이 이 이상 */
    loudPeakAbsDb: -42,       /* 큰 소리 구간으로 세려면 순간 음량이 이 이상 */
    /* 참고용 소리 패턴(v1 추정) — 숫자만, 원본 음성 0 B */
    snoreZcrMax: 450,         /* 저주파(낮은 영교차율) */
    snoreMinMs: 250,
    snoreMaxMs: 8000,
    snorePeakDb: 12,
    snorePeakAbsDb: -46,
    snoreCooldownMs: 1200,
    pauseMinSec: 10,          /* 코골이 유사 구간 사이 '정적 간격' 최소 10초 */
    pauseFrameGapMs: 2000,    /* 프레임이 끊긴 구간(화면 숨김 등)은 조용함으로 세지 않음 */
    sensitivity: 'normal'
  };

  /* 소리 민감도 프리셋 — 배경 대비 문턱(delta)과 절대 하한(abs)을 함께 ±4 dB 움직인다.
     low(낮음): 오탐을 줄이려고 더 큰 소리만 / high(높음): 작은 기침도 잡도록 더 낮게 */
  var SENSITIVITY = {
    low:    { startDeltaDb: 15, endDeltaDb: 12, coughPeakDb: 18, loudPeakDb: 15, startAbsDb: -46, endAbsDb: -49, coughPeakAbsDb: -42, loudPeakAbsDb: -38, snorePeakDb: 15, snorePeakAbsDb: -42 },
    normal: { startDeltaDb: 12, endDeltaDb: 9,  coughPeakDb: 15, loudPeakDb: 12, startAbsDb: -50, endAbsDb: -53, coughPeakAbsDb: -46, loudPeakAbsDb: -42, snorePeakDb: 12, snorePeakAbsDb: -46 },
    high:   { startDeltaDb: 9,  endDeltaDb: 6,  coughPeakDb: 12, loudPeakDb: 9,  startAbsDb: -54, endAbsDb: -57, coughPeakAbsDb: -50, loudPeakAbsDb: -46, snorePeakDb: 9, snorePeakAbsDb: -50 }
  };
  var SENS_KEYS = ['startDeltaDb', 'endDeltaDb', 'coughPeakDb', 'loudPeakDb', 'startAbsDb', 'endAbsDb', 'coughPeakAbsDb', 'loudPeakAbsDb', 'snorePeakDb', 'snorePeakAbsDb'];

  function setSensitivity(level) {
    var key = Object.prototype.hasOwnProperty.call(SENSITIVITY, level) ? level : 'normal';
    var p = SENSITIVITY[key];
    for (var i = 0; i < SENS_KEYS.length; i++) CFG[SENS_KEYS[i]] = p[SENS_KEYS[i]];
    CFG.sensitivity = key;
    return key;
  }

  function round1(v) { return Math.round(v * 10) / 10; }

  function median(arr) {
    var a = arr.slice().sort(function (x, y) { return x - y; });
    var m = Math.floor(a.length / 2);
    return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2;
  }

  /* 보정용 기준값: 마이크가 완전한 디지털 0을 주는 구간(-75 dB 이하)은 빼고 중앙값을 쓴다.
     디지털 0이 대부분이어도 실제로 소리가 들리던 조용한 순간을 배경 소음으로 잡는다. */
  function calibrateFloor(samples) {
    var live = samples.filter(function (v) { return v > -75; });
    var src = live.length >= Math.max(10, Math.floor(samples.length * 0.15)) ? live : samples;
    return median(src);
  }

  /* 순수 규칙 엔진 — 화면 없이 합성 값으로도 검증할 수 있다 */
  function createHeuristic(startTs, cfg) {
    cfg = cfg || CFG;
    var floor = null;
    var phase = 'calibrating';       /* calibrating → refining → ready */
    var calib = [];
    var startAt = startTs;
    var inEvent = false, evStart = 0, evLastLoud = 0, evPeak = 0, evPeakDb = -Infinity, evZsum = 0, evN = 0, belowCount = 0;
    var lastCoughAt = -Infinity, lastLoudAt = -Infinity, lastSnoreAt = -Infinity;
    /* 참고용 소리 패턴(v1 추정) 누적값 */
    var snoreLike = 0, snoreMinutes = 0, snoreMinuteSeen = {}, lastSnoreEndTs = null;
    var pauseCount = 0, maxPauseSec = 0, quietGapSamples = 0;
    var evGapBeforeMs = null, quietRunStart = null, lastFrameTs = null;
    var measuredFrames = 0, quietFrames = 0;

    function feed(db, zcr, ts) {
      var out = { events: [], db: db, zcr: zcr, floor: floor, phase: phase, delta: null, quiet: false, justCalibrated: false };

      if (phase === 'calibrating') {
        calib.push(db);
        if ((ts - startAt >= cfg.calibInitialMs) && calib.length >= 20) {
          floor = calibrateFloor(calib);
          phase = 'refining';
          out.justCalibrated = true;
        }
        out.floor = floor;
        out.phase = phase;
        return out;
      }

      /* 프레임이 2초 넘게 끊긴 구간(탭 숨김·잠금 등)은 '조용함'으로 세지 않는다 */
      if (lastFrameTs != null && (ts - lastFrameTs) > cfg.pauseFrameGapMs) {
        quietRunStart = null;
        lastSnoreEndTs = null;
        evGapBeforeMs = null;
      }
      lastFrameTs = ts;

      var delta = db - floor;

      /* 첫 5분 보정: 이벤트 중이 아닐 때만. 아래로는 빠르게, 위로는 아주 천천히. */
      if (phase === 'refining') {
        if (!inEvent && delta < cfg.startDeltaDb) {
          if (db < floor) floor = floor + (db - floor) * 0.08;
          else floor = floor + (db - floor) * 0.0005;
        }
        if (ts - startAt >= cfg.calibRefineMs) phase = 'ready';
      }
      delta = db - floor;

      if (!inEvent) {
        /* 상대 상승폭 AND 절대 하한 — 조용한 방에서도 작은 소리(-65 dB 등)는 시작하지 않는다 */
        if (delta >= cfg.startDeltaDb && db >= cfg.startAbsDb) {
          /* 직전 코골이 유사 이후 계속 조용했다면 그 간격을 잰다(아니면 null) */
          evGapBeforeMs = null;
          if (lastSnoreEndTs != null && quietRunStart != null && quietRunStart <= lastSnoreEndTs + cfg.frameMs * 2) {
            var gapBefore = ts - lastSnoreEndTs;
            if (gapBefore >= 0 && gapBefore <= 300000) evGapBeforeMs = gapBefore;
          }
          inEvent = true;
          evStart = ts;
          evLastLoud = ts;
          evPeak = delta;
          evPeakDb = db;
          evZsum = zcr;
          evN = 1;
          belowCount = 0;
        }
      } else if (ts - evStart > cfg.eventMaxMs) {
        inEvent = false;
      } else if (delta >= cfg.endDeltaDb && db >= cfg.endAbsDb) {
        belowCount = 0;
        evLastLoud = ts;
        if (delta > evPeak) evPeak = delta;
        if (db > evPeakDb) evPeakDb = db;
        evZsum += zcr;
        evN += 1;
      } else {
        belowCount += 1;
        evZsum += zcr;
        evN += 1;
        if (belowCount >= 2) {
          var dur = evLastLoud - evStart + cfg.frameMs;
          var avgZcr = evN ? evZsum / evN : 0;
          inEvent = false;
          if (evPeak >= cfg.coughPeakDb && evPeakDb >= cfg.coughPeakAbsDb && dur >= cfg.coughMinMs && dur <= cfg.coughMaxMs &&
              avgZcr >= cfg.coughZcrMin && (ts - lastCoughAt) >= cfg.coughCooldownMs) {
            lastCoughAt = ts;
            out.events.push({ type: 'coughLike', peakDelta: round1(evPeak), peakDb: round1(evPeakDb), durationMs: dur, zcr: Math.round(avgZcr) });
          }
          if (dur >= cfg.loudMinMs && evPeak >= cfg.loudPeakDb && evPeakDb >= cfg.loudPeakAbsDb && (ts - lastLoudAt) >= cfg.loudCooldownMs) {
            lastLoudAt = ts;
            out.events.push({ type: 'loudBurst', peakDelta: round1(evPeak), peakDb: round1(evPeakDb), durationMs: dur, zcr: Math.round(avgZcr) });
          }
          /* 코골이 유사(v1 추정): 저주파(낮은 영교차율) 지속 소리. 큰 소리와 별개로 셀 수 있다. */
          if (dur >= cfg.snoreMinMs && dur <= cfg.snoreMaxMs && avgZcr <= cfg.snoreZcrMax && evPeak >= cfg.snorePeakDb && evPeakDb >= cfg.snorePeakAbsDb && (ts - lastSnoreAt) >= cfg.snoreCooldownMs) {
            lastSnoreAt = ts;
            snoreLike += 1;
            var minuteSlot = Math.floor(ts / 60000);
            if (!snoreMinuteSeen[minuteSlot]) { snoreMinuteSeen[minuteSlot] = true; snoreMinutes += 1; }
            if (evGapBeforeMs != null) {
              quietGapSamples += 1;
              var gapSec = Math.round(evGapBeforeMs / 1000);
              if (gapSec > maxPauseSec) maxPauseSec = gapSec;
              if (gapSec >= cfg.pauseMinSec) pauseCount += 1;
            }
            lastSnoreEndTs = ts;
            out.events.push({ type: 'snoreLike', peakDelta: round1(evPeak), peakDb: round1(evPeakDb), durationMs: dur, zcr: Math.round(avgZcr) });
          }
          evGapBeforeMs = null;
        }
      }

      out.floor = floor;
      out.phase = phase;
      out.delta = delta;
      /* 조용한 시간: 배경 대비 작거나, 절대 음량이 이벤트 시작 하한보다 작은 프레임 */
      out.quiet = delta <= cfg.quietDeltaDb || db < cfg.startAbsDb;
      if (out.quiet) { if (quietRunStart == null) quietRunStart = ts; }
      else quietRunStart = null;
      measuredFrames += 1;
      if (out.quiet) quietFrames += 1;
      return out;
    }

    return {
      feed: feed,
      config: cfg,
      getState: function () {
        return {
          floor: floor, phase: phase,
          pattern: {
            snoreLike: snoreLike, snoreMinutes: snoreMinutes,
            pauseCount: pauseCount, maxPauseSec: maxPauseSec,
            pauseMeasurable: quietGapSamples > 0,
            quietFrames: quietFrames, measuredFrames: measuredFrames,
            quietRatio: measuredFrames ? Math.round(quietFrames / measuredFrames * 100) : null
          }
        };
      }
    };
  }

  /* ---------- 마이크 엔진 ---------- */
  var engine = null;

  function mapError(e) {
    var name = (e && e.name) || '';
    if (name === 'NotAllowedError' || name === 'PermissionDeniedError' || name === 'SecurityError') return 'denied';
    if (name === 'NotFoundError' || name === 'DevicesNotFoundError') return 'nodevice';
    if (name === 'NotReadableError' || name === 'TrackStartError') return 'busy';
    return 'error';
  }

  function stale(opts) { return !!(opts && typeof opts.isStale === 'function' && opts.isStale()); }

  function start(opts) {
    opts = opts || {};
    if (engine) return Promise.resolve({ ok: true, already: true });
    var md = global.navigator && global.navigator.mediaDevices;
    if (!md || !md.getUserMedia) {
      return Promise.resolve({ ok: false, reason: (global.isSecureContext === false ? 'insecure' : 'unsupported') });
    }
    if (stale(opts)) return Promise.resolve({ ok: false, reason: 'cancelled' });

    var constraints = {
      audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
      video: false
    };

    return md.getUserMedia(constraints).catch(function (e1) {
      if (stale(opts)) { var ce = new Error('cancelled'); ce.reason = 'cancelled'; throw ce; }
      var r = mapError(e1);
      if (r === 'denied' || r === 'nodevice' || r === 'busy') {
        var er = new Error((e1 && e1.message) || 'gum');
        er.reason = r;
        throw er;
      }
      /* 일부 기기는 처리 옵션을 거부할 수 있어 기본 설정으로 한 번 더 시도 */
      return md.getUserMedia({ audio: true, video: false }).catch(function (e2) {
        var e3 = new Error((e2 && e2.message) || 'gum');
        e3.reason = mapError(e2);
        throw e3;
      });
    }).then(function (stream) {
      if (stale(opts)) {
        stopTracks(stream);
        return { ok: false, reason: 'cancelled' };
      }
      if (engine) {
        stopTracks(stream);
        return { ok: true, already: true };
      }
      var AC = global.AudioContext || global.webkitAudioContext;
      if (!AC) {
        stopTracks(stream);
        return { ok: false, reason: 'unsupported' };
      }
      var ctx;
      try { ctx = new AC(); } catch (e) { stopTracks(stream); return { ok: false, reason: 'error' }; }
      var resumeP = (ctx.state === 'suspended' && ctx.resume) ? ctx.resume().catch(function () {}) : Promise.resolve();
      return resumeP.then(function () {
        if (stale(opts)) {
          stopTracks(stream);
          try { ctx.close(); } catch (e) { /* noop */ }
          return { ok: false, reason: 'cancelled' };
        }
        if (engine) {
          stopTracks(stream);
          try { ctx.close(); } catch (e) { /* noop */ }
          return { ok: true, already: true };
        }
        return boot(ctx, stream, opts);
      });
    }).catch(function (e) {
      return { ok: false, reason: (e && e.reason) || mapError(e) };
    });
  }

  function stopTracks(stream) {
    try {
      stream.getTracks().forEach(function (t) { try { t.stop(); } catch (e) { /* noop */ } });
    } catch (e) { /* noop */ }
  }

  function boot(ctx, stream, opts) {
    var src = ctx.createMediaStreamSource(stream);
    var analyser = ctx.createAnalyser();
    analyser.fftSize = 1024;
    analyser.smoothingTimeConstant = 0;
    src.connect(analyser);
    /* analyser 를 destination 에 연결하지 않는다 (소리 재생 없음) */

    var buf = new Float32Array(analyser.fftSize);
    var now0 = Date.now();
    var h = createHeuristic(now0, CFG);
    var stats = {
      coughLike: 0, loudBurst: 0, db: null, zcr: 0, floor: null, delta: null,
      phase: 'calibrating', quiet: false, audioState: ctx.state, elapsedMs: 0, sampleRate: ctx.sampleRate,
      snoreLike: 0, snoreMinutes: 0, pauseCount: 0, maxPauseSec: 0, pauseMeasurable: false,
      quietRatio: null, quietFrames: 0, measuredFrames: 0
    };
    var timer = null;
    var lastAudioState = ctx.state;

    engine = {
      stream: stream,
      ctx: ctx,
      src: src,
      analyser: analyser,
      heuristic: h,
      startedAt: now0,
      getStats: function () { return stats; },
      stop: stopEngine
    };

    try {
      stream.getAudioTracks().forEach(function (t) {
        t.addEventListener('ended', function () {
          if (opts.onTrackEnded) { try { opts.onTrackEnded(t); } catch (e) { /* noop */ } }
        });
      });
    } catch (e) { /* noop */ }

    ctx.onstatechange = function () {
      if (ctx.state !== lastAudioState) {
        lastAudioState = ctx.state;
        stats.audioState = ctx.state;
        if (opts.onState) opts.onState(ctx.state);
      }
    };

    function tick() {
      var ts = Date.now();
      var res = null;
      analyser.getFloatTimeDomainData(buf);
      var sum = 0, cross = 0, prev = buf[0];
      for (var i = 0; i < buf.length; i++) {
        var x = buf[i];
        sum += x * x;
        if ((prev < 0 && x >= 0) || (prev >= 0 && x < 0)) cross++;
        prev = x;
      }
      var rms = Math.sqrt(sum / buf.length);
      /* dBFS, 하한 -80 dB (무음 프레임이 -140 dB로 튀지 않게) */
      var db = Math.max(-80, 20 * Math.log10(Math.max(rms, 0.0001)));
      var zcr = cross * (ctx.sampleRate / buf.length);

      stats.db = db;
      stats.zcr = zcr;
      stats.audioState = ctx.state;
      stats.elapsedMs = ts - now0;

      if (ctx.state === 'running') {
        res = h.feed(db, zcr, ts);
        stats.floor = res.floor;
        stats.delta = res.delta;
        stats.phase = res.phase;
        stats.quiet = !!res.quiet;
        var pat = h.getState().pattern;
        if (pat) {
          stats.snoreLike = pat.snoreLike;
          stats.snoreMinutes = pat.snoreMinutes;
          stats.pauseCount = pat.pauseCount;
          stats.maxPauseSec = pat.maxPauseSec;
          stats.pauseMeasurable = pat.pauseMeasurable;
          stats.quietRatio = pat.quietRatio;
          stats.quietFrames = pat.quietFrames;
          stats.measuredFrames = pat.measuredFrames;
        }
        if (res.events.length) {
          res.events.forEach(function (ev) {
            if (ev.type === 'coughLike') stats.coughLike += 1;
            else if (ev.type === 'loudBurst') stats.loudBurst += 1;
          });
          if (opts.onEvent) opts.onEvent(res.events, stats);
        }
      }
      if (opts.onTick) opts.onTick(stats, res);
    }

    timer = setInterval(tick, CFG.frameMs);
    tick();

    function stopEngine() {
      if (timer) clearInterval(timer);
      timer = null;
      try { ctx.onstatechange = null; } catch (e) { /* noop */ }
      stopTracks(stream);
      try { src.disconnect(); } catch (e) { /* noop */ }
      try { analyser.disconnect(); } catch (e) { /* noop */ }
      try {
        var p = ctx.close();
        if (p && p.catch) p.catch(function () {});
      } catch (e) { /* noop */ }
      if (engine && engine.ctx === ctx) engine = null;
    }

    return { ok: true };
  }

  function stop() {
    if (engine) engine.stop();
    engine = null;
  }

  function resume() {
    if (!engine || !engine.ctx) return Promise.resolve(false);
    var ctx = engine.ctx;
    if (ctx.state === 'running') return Promise.resolve(true);
    try {
      var p = ctx.resume ? ctx.resume() : Promise.resolve();
      return p.then(function () { return ctx.state === 'running'; }).catch(function () { return false; });
    } catch (e) { return Promise.resolve(false); }
  }

  function isRunning() { return !!engine; }

  function getStats() { return engine ? engine.getStats() : null; }

  global.BamAudio = {
    CFG: CFG,
    SENSITIVITY: SENSITIVITY,
    setSensitivity: setSensitivity,
    createHeuristic: createHeuristic,
    start: start,
    stop: stop,
    resume: resume,
    isRunning: isRunning,
    getStats: getStats,
    mapError: mapError
  };
})(window);
