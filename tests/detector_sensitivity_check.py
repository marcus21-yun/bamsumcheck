#!/usr/bin/env python3
"""밤숨체크 감지 임계값(절대 음량 하한 + 민감도 3단) 시뮬레이션 검증
- 정적 스캔: 금지어 0 · MediaRecorder 0 · 외부 src/href 0 · 개인 이메일 0 · CNAME 유지 · ?v=20261231f
- 순수 규칙 엔진 시뮬레이션 (수정 전 규칙 고정 복사본 vs 수정 후 엔진, 같은 합성 프레임 스트림)
  · 시나리오 A: -77.1 dB 매우 조용한 방 + -60~-55 dB 숨소리/뒤척임 20회 → 기침 유사 0~1회
  · 시나리오 B: 같은 방 + -35~-25 dB 기침 스파이크 5회(150~400ms) → 5회 감지
  · 시나리오 B2: -30 dB 1.0~1.2초 큰 소리 2회 → 큰 소리 2회 감지
  · 시나리오 C: 보통 방(-52 dB) 기침 1 + 큰 소리 1 → 수정 전후 동일(회귀 없음)
  · 시나리오 D: 민감도 낮음/보통/높음 단조 증가
- 설정 UI: 소리 민감도 낮음/보통/높음 · 기본 보통 · localStorage 저장 · 새로고침 유지 · CFG 반영
- 합성 파형 E2E(AnalyserNode 주입): -77.1 dB 배경 + -57 dB 뒤척임 0.8초(오탐 0) + -30 dB 기침 0.25초(1회 감지)
"""
import functools
import http.server
import json
import os
import re
import socket
import sys
import threading
from pathlib import Path

os.environ["LD_LIBRARY_PATH"] = (
    "/workspace/tools/chs/libs/usr/lib/x86_64-linux-gnu:"
    "/workspace/tools/chs/libs/lib/x86_64-linux-gnu:"
    "/workspace/tools/sysroot/usr/lib/x86_64-linux-gnu:"
    "/workspace/tools/sysroot/lib/x86_64-linux-gnu:"
    + os.environ.get("LD_LIBRARY_PATH", "")
)
from playwright.sync_api import sync_playwright

ROOT = Path("/workspace/work/bamsumcheck-web-v2")
OUT = ROOT / "shots"
OUT.mkdir(parents=True, exist_ok=True)
EXE = "/workspace/tools/chs/chrome-headless-shell-linux64/chrome-headless-shell"
FORBIDDEN = ["진단", "처방", "치료", "확진", "판정", "완치", "의료기기", "수면무호흡", "질환", "환자", "스크리닝", "위험군 판별"]
FILES = ["index.html", "css/app.css", "js/store.js", "js/telemetry.js", "js/detector.js", "js/app.js"]
TELEMETRY_BASE = "https://zynrvdbrcwybubgbihsd.supabase.co/rest/v1/bamsum_sessions"

report = {"errors": [], "checks": {}, "sim": {}, "e2e": {}}


def check(cond, msg):
    report["checks"][msg] = bool(cond)
    if not cond:
        report["errors"].append(msg)
        print("FAIL:", msg)
    return bool(cond)


# ---------------- 1) 정적 스캔 ----------------
for rel in FILES:
    t = (ROOT / rel).read_text(encoding="utf-8")
    hits = {w: t.count(w) for w in FORBIDDEN if t.count(w)}
    check(not hits, f"forbidden 0: {rel}")
    check("MediaRecorder" not in t, f"MediaRecorder 0: {rel}")
    check(not re.search(r"(?:src|href)\s*=\s*[\"']https?://", t), f"external src/href 0: {rel}")
    mails = [m for m in re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", t) if m != "example@gmail.com"]
    check(not mails, f"개인 이메일 하드코딩 0: {rel}")
check((ROOT / "CNAME").read_text().strip() == "bamsumcheck.diariolabs.com", "CNAME intact")
html = (ROOT / "index.html").read_text(encoding="utf-8")
for asset in ["css/app.css?v=20270101c", "js/store.js?v=20270101c", "js/telemetry.js?v=20270101c", "js/detector.js?v=20270101c", "js/app.js?v=20270101c"]:
    check(asset in html, f"cache-bust {asset}")


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def start_server():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    handler = functools.partial(QuietHandler, directory=str(ROOT))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, port


# ---------------- 2) 순수 규칙 엔진 시뮬레이션 ----------------
# 수정 전 detector.js 의 CFG·규칙을 그대로 고정한 참조 구현(절대 하한 없음)
OLD_JS = r"""
() => {
  function median(arr) { const a = arr.slice().sort((x, y) => x - y); const m = Math.floor(a.length / 2); return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2; }
  function calibrateFloor(samples) {
    const live = samples.filter(v => v > -75);
    const src = live.length >= Math.max(10, Math.floor(samples.length * 0.15)) ? live : samples;
    return median(src);
  }
  const CFG = { frameMs: 50, calibInitialMs: 5000, calibRefineMs: 300000, startDeltaDb: 12, endDeltaDb: 9, quietDeltaDb: 6,
    coughPeakDb: 15, coughMinMs: 150, coughMaxMs: 600, coughZcrMin: 500, coughCooldownMs: 1000,
    loudPeakDb: 12, loudMinMs: 800, loudCooldownMs: 1000, eventMaxMs: 20000 };
  function run(frames) {
    const startAt = 0; let floor = null, phase = 'calibrating', calib = [];
    let inEvent = false, evStart = 0, evLastLoud = 0, evPeak = 0, evZsum = 0, evN = 0, belowCount = 0;
    let lastCoughAt = -Infinity, lastLoudAt = -Infinity; const events = []; let quietN = 0, totalN = 0;
    frames.forEach((f, idx) => {
      const db = f[0], zcr = f[1], ts = idx * 50;
      if (phase === 'calibrating') {
        calib.push(db);
        if (ts - startAt >= CFG.calibInitialMs && calib.length >= 20) { floor = calibrateFloor(calib); phase = 'refining'; }
        return;
      }
      let delta = db - floor;
      if (phase === 'refining') {
        if (!inEvent && delta < CFG.startDeltaDb) {
          if (db < floor) floor = floor + (db - floor) * 0.08; else floor = floor + (db - floor) * 0.0005;
        }
        if (ts - startAt >= CFG.calibRefineMs) phase = 'ready';
      }
      delta = db - floor;
      totalN++; if (delta <= CFG.quietDeltaDb) quietN++;
      if (!inEvent) {
        if (delta >= CFG.startDeltaDb) { inEvent = true; evStart = ts; evLastLoud = ts; evPeak = delta; evZsum = zcr; evN = 1; belowCount = 0; }
      } else if (ts - evStart > CFG.eventMaxMs) { inEvent = false; }
      else if (delta >= CFG.endDeltaDb) {
        belowCount = 0; evLastLoud = ts; if (delta > evPeak) evPeak = delta; evZsum += zcr; evN += 1;
      } else {
        belowCount += 1; evZsum += zcr; evN += 1;
        if (belowCount >= 2) {
          const dur = evLastLoud - evStart + CFG.frameMs; const avgZcr = evN ? evZsum / evN : 0; inEvent = false;
          if (evPeak >= CFG.coughPeakDb && dur >= CFG.coughMinMs && dur <= CFG.coughMaxMs && avgZcr >= CFG.coughZcrMin && (ts - lastCoughAt) >= CFG.coughCooldownMs) {
            lastCoughAt = ts; events.push({ type: 'coughLike', peakDelta: Math.round(evPeak * 10) / 10, durationMs: dur, zcr: Math.round(avgZcr) });
          }
          if (dur >= CFG.loudMinMs && evPeak >= CFG.loudPeakDb && (ts - lastLoudAt) >= CFG.loudCooldownMs) {
            lastLoudAt = ts; events.push({ type: 'loudBurst', peakDelta: Math.round(evPeak * 10) / 10, durationMs: dur, zcr: Math.round(avgZcr) });
          }
        }
      }
    });
    return { floor: floor, events: events, quiet: totalN ? quietN / totalN : 0 };
  }
  window.__bamOldRun = run;
  return true;
}
"""

SIM_JS = r"""
() => {
  function mulberry32(a) { return function () { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
  const calFrames = 100; // 5초 캘리브레이션
  function quietBg(n, baseDb) { const out = []; for (let i = 0; i < n; i++) out.push([baseDb + 0.35 * Math.sin(i * 0.13), 120]); return out; }

  // ---- 시나리오 A: -77.1 dB 방 + 숨소리/뒤척임 20회 (-60 ~ -55 dB) ----
  function scenarioA() {
    const total = calFrames + (12 * 60 * 1000) / 50; // 캘리브레이션 후 12분
    const frames = quietBg(total, -77.1);
    const rng = mulberry32(20261231);
    const episodes = [];
    for (let k = 0; k < 20; k++) {
      const at = calFrames + Math.floor((k + 0.5) * (total - calFrames) / 20);
      if (k % 2 === 0) {
        // 숨소리: 350 ms (7프레임), 최대 -58 dB, 영교차율 중간
        const env = [-70, -66, -61, -58, -59, -64, -70];
        for (let j = 0; j < env.length; j++) frames[at + j] = [env[j], 820 + Math.floor(rng() * 120)];
        episodes.push({ kind: 'breath', atMs: at * 50, peakDb: -58, durMs: env.length * 50 });
      } else {
        // 이불 뒤척임: 800~900 ms, 최대 -56.2 ~ -55.3 dB, 영교차율 높음
        const n = 16 + Math.floor(rng() * 3);
        const peak = -56.2 + rng() * 0.9; // -56.2 ~ -55.3
        for (let j = 0; j < n; j++) {
          const envv = peak - 2.5 * Math.abs(j / (n - 1) - 0.5) * 2 - rng() * 0.5;
          frames[at + j] = [envv, 1300 + Math.floor(rng() * 600)];
        }
        episodes.push({ kind: 'rustle', atMs: at * 50, peakDb: Math.round(peak * 10) / 10, durMs: n * 50 });
      }
    }
    return { frames, episodes };
  }

  // ---- 시나리오 B: 같은 방 + 기침 스파이크 5회 (-33 ~ -25 dB, 150~400 ms) ----
  function scenarioB() {
    const total = calFrames + (10 * 60 * 1000) / 50;
    const frames = quietBg(total, -77.1);
    const bursts = [[-33, 150], [-31, 200], [-29, 250], [-27, 300], [-25, 400]];
    bursts.forEach((b, k) => {
      const at = calFrames + 600 + k * 1000; // 50초 간격, 1초 쿨다운 밖
      const n = Math.round(b[1] / 50);
      for (let j = 0; j < n; j++) frames[at + j] = [b[0] + (j === 0 || j === n - 1 ? -2 : 0), 1500 + k * 60];
    });
    return { frames };
  }

  // ---- 시나리오 B2: 큰 소리 지속 2회 (-30 dB 1.0초, -26 dB 1.2초) ----
  function scenarioB2() {
    const total = calFrames + (5 * 60 * 1000) / 50;
    const frames = quietBg(total, -77.1);
    [[-30, 1000], [-26, 1200]].forEach((b, k) => {
      const at = calFrames + 600 + k * 1000;
      const n = Math.round(b[1] / 50);
      for (let j = 0; j < n; j++) frames[at + j] = [b[0], 180]; /* 기침 최소 영교차율 280 미만 = 저주파 지속 큰 소리 */
    });
    return { frames };
  }

  // ---- 시나리오 C: 보통 방(-52 dB) 기침 1 + 큰 소리 1 ----
  function scenarioC() {
    const total = calFrames + (3 * 60 * 1000) / 50;
    const frames = quietBg(total, -52);
    // 기침: -30 dB(+22) 250 ms
    let at = calFrames + 300;
    for (let j = 0; j < 5; j++) frames[at + j] = [-30, 1500];
    // 큰 소리: -34 dB(+18) 1000 ms
    at = calFrames + 1000;
    for (let j = 0; j < 20; j++) frames[at + j] = [-34, 180];
    return { frames };
  }

  // ---- 시나리오 D: 민감도 단조성용 — 조용한 방 + 250ms 버스트 (-44 / -48 / -52 dB) ----
  function scenarioD() {
    const total = calFrames + (2 * 60 * 1000) / 50;
    const frames = quietBg(total, -77.1);
    [-44, -48, -52].forEach((db, k) => {
      const at = calFrames + 200 + k * 200; // 2.5초 간격
      for (let j = 0; j < 5; j++) frames[at + j] = [db, 1600];
    });
    return { frames };
  }

  function runNew(frames, cfg) {
    const h = BamAudio.createHeuristic(0, cfg);
    const events = []; let quietN = 0, totalN = 0;
    frames.forEach((f, idx) => {
      const r = h.feed(f[0], f[1], idx * 50);
      if (r.events.length) r.events.forEach(e => events.push(e));
      if (r.phase !== 'calibrating' && r.delta != null) { totalN++; if (r.quiet) quietN++; }
    });
    const st = h.getState();
    return { floor: st.floor, phase: st.phase, events: events, quiet: totalN ? quietN / totalN : 0 };
  }
  function count(events, type) { return events.filter(e => e.type === type).length; }
  function summarize(newRes, oldRes) {
    return {
      new: { floor: Math.round(newRes.floor * 10) / 10, cough: count(newRes.events, 'coughLike'), loud: count(newRes.events, 'loudBurst'), quiet: Math.round(newRes.quiet * 1000) / 1000, events: newRes.events.slice(0, 8) },
      old: { floor: Math.round(oldRes.floor * 10) / 10, cough: count(oldRes.events, 'coughLike'), loud: count(oldRes.events, 'loudBurst'), quiet: Math.round(oldRes.quiet * 1000) / 1000, events: oldRes.events.slice(0, 4) }
    };
  }

  BamAudio.setSensitivity('normal');
  const CFG = BamAudio.CFG;
  const out = {};

  const A = scenarioA();
  out.A = summarize(runNew(A.frames, CFG), window.__bamOldRun(A.frames));
  out.A.episodes = A.episodes.length;

  const B = scenarioB();
  out.B = summarize(runNew(B.frames, CFG), window.__bamOldRun(B.frames));

  const B2 = scenarioB2();
  out.B2 = summarize(runNew(B2.frames, CFG), window.__bamOldRun(B2.frames));

  const C = scenarioC();
  out.C = summarize(runNew(C.frames, CFG), window.__bamOldRun(C.frames));

  const D = scenarioD();
  out.D = {};
  ['low', 'normal', 'high'].forEach(lv => {
    BamAudio.setSensitivity(lv);
    const r = runNew(D.frames, CFG);
    out.D[lv] = { cough: count(r.events, 'coughLike'), loud: count(r.events, 'loudBurst'), startAbsDb: CFG.startAbsDb, coughPeakAbsDb: CFG.coughPeakAbsDb, startDeltaDb: CFG.startDeltaDb };
  });
  BamAudio.setSensitivity('normal');
  out.cfgNormal = { startDeltaDb: CFG.startDeltaDb, endDeltaDb: CFG.endDeltaDb, coughPeakDb: CFG.coughPeakDb, loudPeakDb: CFG.loudPeakDb, startAbsDb: CFG.startAbsDb, endAbsDb: CFG.endAbsDb, coughPeakAbsDb: CFG.coughPeakAbsDb, loudPeakAbsDb: CFG.loudPeakAbsDb, sensitivity: CFG.sensitivity };
  return out;
}
"""

srv, port = start_server()
base = f"http://127.0.0.1:{port}/"

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=EXE, args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    page = ctx.new_page()
    cons, perr, reqs = [], [], []
    page.on("console", lambda m: cons.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: perr.append(str(e)))
    page.on("request", lambda r: reqs.append(r.url))
    ctx.route("https://zynrvdbrcwybubgbihsd.supabase.co/**", lambda route: route.fulfill(status=201, content_type="application/json", body=""))
    page.goto(base, wait_until="load")
    page.wait_for_timeout(300)

    # 순수 규칙 엔진 시뮬레이션
    page.evaluate(OLD_JS)
    sim = page.evaluate(SIM_JS)
    report["sim"] = sim
    print(json.dumps(sim, ensure_ascii=False)[:1200])

    check(abs(sim["A"]["new"]["floor"] + 77.1) < 0.6, f"시나리오 A 배경 소음 보정 ≈ -77.1 dB: {sim['A']['new']['floor']}")
    check(sim["A"]["old"]["cough"] + sim["A"]["old"]["loud"] >= 10, f"시나리오 A 수정 전 오탐 다수(대조군): cough {sim['A']['old']['cough']} loud {sim['A']['old']['loud']}")
    check(sim["A"]["new"]["cough"] <= 1 and sim["A"]["new"]["loud"] == 0, f"시나리오 A 수정 후 기침 유사 0~1회·큰 소리 0: cough {sim['A']['new']['cough']} loud {sim['A']['new']['loud']}")

    check(sim["B"]["new"]["cough"] == 5, f"시나리오 B 기침 유사 5회 감지: {sim['B']['new']['cough']}")
    check(sim["B"]["new"]["loud"] == 0, f"시나리오 B 150~400ms 기침은 큰 소리 아님: {sim['B']['new']['loud']}")
    check(sim["B"]["old"]["cough"] == 5, f"시나리오 B 수정 전과 동일(5회): {sim['B']['old']['cough']}")

    check(sim["B2"]["new"]["loud"] == 2 and sim["B2"]["new"]["cough"] == 0, f"시나리오 B2 큰 소리 2회: loud {sim['B2']['new']['loud']} cough {sim['B2']['new']['cough']}")
    check(sim["B2"]["old"]["loud"] == 2, f"시나리오 B2 수정 전과 동일(2회): {sim['B2']['old']['loud']}")

    check(sim["C"]["new"]["cough"] == 1 and sim["C"]["new"]["loud"] == 1, f"시나리오 C 보통 방 회귀 없음: cough {sim['C']['new']['cough']} loud {sim['C']['new']['loud']}")
    check(sim["C"]["old"]["cough"] == 1 and sim["C"]["old"]["loud"] == 1, f"시나리오 C 수정 전과 동일: cough {sim['C']['old']['cough']} loud {sim['C']['old']['loud']}")

    check(sim["D"]["low"]["cough"] == 0 and sim["D"]["normal"]["cough"] == 1 and sim["D"]["high"]["cough"] == 2,
          f"시나리오 D 민감도 낮음(0) < 보통(1) < 높음(2): {sim['D']['low']['cough']}/{sim['D']['normal']['cough']}/{sim['D']['high']['cough']}")
    check(sim["D"]["low"]["startAbsDb"] == -46 and sim["D"]["normal"]["startAbsDb"] == -50 and sim["D"]["high"]["startAbsDb"] == -54, "민감도 프리셋 절대 하한 -46/-50/-54")
    check(sim["cfgNormal"]["sensitivity"] == "normal" and sim["cfgNormal"]["startDeltaDb"] == 12 and sim["cfgNormal"]["coughPeakDb"] == 15, f"기본 보통 CFG 원복: {sim['cfgNormal']}")

    # ---- 설정 UI: 소리 민감도 3단 ----
    page.click("#dockSettings")
    page.wait_for_timeout(700)
    pills = [x.strip() for x in page.locator(".sens-pill").all_inner_texts()]
    check(pills == ["낮음", "보통", "높음"], f"설정: 소리 민감도 낮음/보통/높음 3개: {pills}")
    check(page.get_attribute('.sens-pill[data-sens="normal"]', "aria-pressed") == "true", "설정: 소리 민감도 기본 보통")
    check(page.inner_text("#micSensEcho").strip() == "보통", "설정: 지금 민감도 표시 '보통'")
    check(page.evaluate("() => BamApp.getSensitivity()") == "normal" and page.evaluate("() => BamAudio.CFG.startAbsDb") == -50, "로드 시 기본 민감도 normal·CFG 반영")
    check(page.locator(".target-pill").count() == 4, "권장 수면 pill 4개 유지(target-pill 분리)")
    page.screenshot(path=str(OUT / "local-sensitivity-settings.png"))

    page.click('.sens-pill[data-sens="high"]')
    page.wait_for_timeout(200)
    check(page.evaluate("() => localStorage.getItem('bamsum.micSensitivity')") == "high", "민감도 높음 localStorage 저장")
    check(page.get_attribute('.sens-pill[data-sens="high"]', "aria-pressed") == "true" and page.get_attribute('.sens-pill[data-sens="normal"]', "aria-pressed") == "false", "민감도 높음 pill 활성 전환")
    check(page.evaluate("() => BamAudio.CFG.startAbsDb") == -54 and page.evaluate("() => BamAudio.CFG.coughPeakAbsDb") == -50, "민감도 높음 → CFG 즉시 반영(-54/-50)")
    check(page.inner_text("#micSensEcho").strip() == "높음", "지금 민감도 표시 '높음'")
    page.reload(wait_until="load")
    page.wait_for_timeout(400)
    check(page.evaluate("() => BamApp.getSensitivity()") == "high" and page.evaluate("() => BamAudio.CFG.startAbsDb") == -54, "민감도 새로고침 유지")
    check(page.get_attribute('.sens-pill[data-sens="high"]', "aria-pressed") == "true", "새로고침 후 높음 pill 유지")

    page.click("#dockSettings")
    page.wait_for_timeout(700)
    page.click('.sens-pill[data-sens="low"]')
    page.wait_for_timeout(200)
    check(page.evaluate("() => BamAudio.CFG.startAbsDb") == -46 and page.evaluate("() => BamAudio.CFG.startDeltaDb") == 15, "민감도 낮음 → CFG(-46/+15)")
    page.click('.sens-pill[data-sens="normal"]')
    page.wait_for_timeout(200)
    check(page.evaluate("() => BamAudio.CFG.startAbsDb") == -50 and page.evaluate("() => localStorage.getItem('bamsum.micSensitivity')") == "normal", "민감도 보통 복귀 저장")

    ext = [u for u in reqs if not (u.startswith(base) or u.startswith("data:") or u.startswith(TELEMETRY_BASE))]
    check(not ext, f"설정 화면 예상 밖 외부 요청 0: {ext[:3]}")
    check(not cons and not perr, f"시뮬레이션 페이지 콘솔 오류 0: {cons[:2]} {perr[:2]}")
    ctx.close()

    # ---- 합성 파형 E2E: -77.1 dB 방 + 뒤척임(-57 dB, 0.8초) + 기침(-30 dB, 0.25초) ----
    synth = r"""
    (() => {
      const orig = AnalyserNode.prototype.getFloatTimeDomainData;
      let t0 = null;
      AnalyserNode.prototype.getFloatTimeDomainData = function (buf) {
        if (t0 === null) t0 = performance.now();
        const t = performance.now() - t0;
        for (let i = 0; i < buf.length; i++) {
          let amp = 0.00014;                                    /* -77.1 dBFS 매우 조용한 방 */
          if (t >= 6400 && t < 7200) amp = 0.00141;             /* -57 dB 뒤척임 0.8초 (예전엔 오탐) */
          else if (t >= 8000 && t < 8250) amp = 0.0316;         /* -30 dB 기침 0.25초 (정상 감지) */
          buf[i] = ((i % 2) ? 1 : -1) * amp;
        }
      };
      const md = navigator.mediaDevices;
      if (md) {
        const og = md.getUserMedia.bind(md);
        md.getUserMedia = (c) => og(c).then((stream) => { window.__bamTracks = stream.getAudioTracks(); return stream; });
      }
    })();
    """
    b2 = p.chromium.launch(executable_path=EXE, args=[
        "--no-sandbox", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
        "--autoplay-policy=no-user-gesture-required"])
    ctx2 = b2.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    ctx2.grant_permissions(["microphone"], origin=base)
    ctx2.add_init_script(synth)
    pg = ctx2.new_page()
    cons2, perr2, reqs2 = [], [], []
    pg.on("console", lambda m: cons2.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: perr2.append(str(e)))
    pg.on("request", lambda r: reqs2.append(r.url))
    ctx2.route("https://zynrvdbrcwybubgbihsd.supabase.co/**", lambda route: route.fulfill(status=201, content_type="application/json", body=""))
    pg.goto(base, wait_until="load")
    pg.wait_for_timeout(300)
    pg.click("#startBtn")
    pg.wait_for_selector("body.is-recording", timeout=6000)
    try:
        pg.wait_for_function("() => BamApp.getRingMarkers().length >= 1", timeout=14000)
    except Exception:
        pass
    pg.wait_for_timeout(1600)  # 뒤따르는 오탐·중복 감지가 없는지 여유
    e2e = {}
    e2e["markers"] = pg.evaluate("() => BamApp.getRingMarkers()")
    e2e["stats"] = pg.evaluate("() => { const s = BamAudio.getStats(); return { coughLike: s.coughLike, loudBurst: s.loudBurst, floor: s.floor, db: s.db, delta: s.delta, phase: s.phase }; }")
    e2e["cal_text"] = pg.inner_text("#bsCal")
    e2e["cough_text"] = pg.inner_text("#bsCough")
    e2e["loud_text"] = pg.inner_text("#bsLoud")
    report["e2e"] = e2e
    print("E2E:", json.dumps(e2e, ensure_ascii=False))
    kinds = [m.get("kind") for m in e2e["markers"]]
    check(len(kinds) == 1 and kinds[0] == "coughLike", f"E2E 조용한 방: 기침 유사 1회만 기록(뒤척임 오탐 0): {kinds}")
    check(e2e["stats"]["coughLike"] == 1 and e2e["stats"]["loudBurst"] == 0, f"E2E stats cough 1 / loud 0: {e2e['stats']}")
    check(abs(e2e["stats"]["floor"] + 77.1) < 1.0, f"E2E 배경 소음 보정 ≈ -77.1 dB: {e2e['stats']['floor']}")
    check("민감도 보통" in e2e["cal_text"], f"야간 화면 보정 문구에 민감도 표시: {e2e['cal_text']!r}")
    check(e2e["cough_text"] == "1" and e2e["loud_text"] == "0", f"야간 화면 카운터 1/0: {e2e['cough_text']}/{e2e['loud_text']}")
    pg.screenshot(path=str(OUT / "local-sensitivity-bedside.png"))

    pg.click("#stopBtn")
    pg.wait_for_timeout(600)
    st = pg.evaluate("() => JSON.parse(localStorage.getItem('bamsum.web.v1'))")
    sess = st["night_sessions"][-1] if st and st.get("night_sessions") else {}
    bks = [x for x in st.get("event_buckets_10m", []) if x.get("sessionId") == sess.get("id")]
    check(sess.get("sensitivity") == "normal", f"세션에 민감도 저장: {sess.get('sensitivity')}")
    check(bks and bks[0]["coughLikeCount"] == 1 and bks[0]["loudBurstCount"] == 0, f"10분 버킷 카운트 1/0: {bks[:1]}")
    beta = pg.evaluate("() => BamApp.buildBetaText()")
    check("소리 민감도: 보통" in beta, "베타·종료 요약에 소리 민감도 포함")
    ext2 = [u for u in reqs2 if not (u.startswith(base) or u.startswith("data:") or u.startswith(TELEMETRY_BASE))]
    check(not ext2, f"E2E 예상 밖 외부 요청 0: {ext2[:3]}")
    check(not cons2 and not perr2, f"E2E 콘솔 오류 0: {cons2[:2]} {perr2[:2]}")
    ctx2.close()
    b2.close()
    b.close()

srv.shutdown()

report["ok"] = len(report["errors"]) == 0
(OUT / "detector-sensitivity-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({"ok": report["ok"], "errors": report["errors"], "n": len(report["checks"])}, ensure_ascii=False))
sys.exit(0 if report["ok"] else 1)
