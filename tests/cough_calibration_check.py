#!/usr/bin/env python3
"""밤숨체크 PR #10 검증 — 기침 감지 완화 + 선택 1회 개인 맞춤('내 기침 1번 맞춰 보기')

- 정적: 금지어 0 · MediaRecorder/Blob 0 · 캐시버전 20270101f · APP_VERSION web-20270101f ·
  텔레메트리 필드 변화 0(개인 맞춤은 localStorage 숫자만) · 홈 선택 안내(측정 중 숨김) · 설정 행·시트
- 규칙 엔진 합성 검증:
  · 기본 보통: coughMaxMs 1200 · coughZcrMin 280 · coughCooldownMs 650 · startAbsDb -50 · coughPeakAbsDb -46 유지
  · 긴 기침 850ms → coughLike 1 / 깊은 기침(zcr 340, peak -38) → coughLike 1 (코골이·큰 소리로 중복 계산 0)
  · 1200ms 긴 기침 → coughLike 1, 1300ms → 기침 아님
  · 빠른 두 번 기침(750ms 간격) → 2회, 400ms 간격 → 1회(쿨다운 유지)
  · -77 dB 조용한 방(12분 + 숨소리·뒤척임 20회) → 기침 유사 0 · 큰 소리 0 (예전 209 오탐 재발 없음)
  · 절대 하한 유지: -48 dB 깊은 기침은 기본 기준에서 0회
  · 개인 맞춤 계산: 실측 3숫자 → 문턱, 안전 범위 클램프(조용·시끄러운 방·긴 소리) · 적용/해제
- UI/E2E (Playwright · 합성 AnalyserNode 파형):
  · 390×844: 설정 idle 스크린샷 → 기침 맞춤 실행(2초 방 소음 + 850ms -38 dB zcr 340 기침) →
    '맞춤 적용됨 · 기침 기준 -XX dB' · localStorage bamsum.userProfile 숫자만 · 적용 스크린샷 · 새로고침 유지 · 초기화
  · 375×667: 홈 안내·설정 행·시트·성공 상태 가로 넘침 0 · 콘솔 오류 0
  · 홈 선택 안내 클릭 → 설정 행 이동, 측정 중에는 숨김
  · 권한 팝업이 5초 넘게 응답 없어도 실패로 끊지 않음(25초 대기 유지), 취소 가능
"""
import functools
import http.server
import json
import math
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

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "shots"
OUT.mkdir(parents=True, exist_ok=True)
EXE = os.environ.get("BAM_CHROME")
FORBIDDEN = ["진단", "처방", "치료", "확진", "판정", "완치", "의료기기", "수면무호흡", "질환", "환자", "스크리닝", "위험군 판별"]
FILES = ["index.html", "css/app.css", "js/store.js", "js/telemetry.js", "js/detector.js", "js/app.js"]
TELEMETRY_BASE = "https://zynrvdbrcwybubgbihsd.supabase.co/rest/v1/bamsum_sessions"

report = {"errors": [], "checks": {}, "sim": {}, "e2e": {}}
PROFILE_NUM_KEYS = {"v", "at", "floorDb", "peakDb", "durationMs", "avgZcr", "coughPeakAbsDb", "coughMaxMs", "coughZcrMin"}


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
    check(not hits, f"금지어 0: {rel}")
    check("MediaRecorder" not in t, f"MediaRecorder 0: {rel}")
    check(not re.search(r"(?:src|href)\s*=\s*[\"']https?://", t), f"external src/href 0: {rel}")
    mails = [m for m in re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", t) if m != "example@gmail.com"]
    check(not mails, f"개인 이메일 하드코딩 0: {rel}")

html = (ROOT / "index.html").read_text(encoding="utf-8")
det = (ROOT / "js/detector.js").read_text(encoding="utf-8")
appjs = (ROOT / "js/app.js").read_text(encoding="utf-8")
tele = (ROOT / "js/telemetry.js").read_text(encoding="utf-8")

for asset in ["css/app.css?v=20270101f", "js/store.js?v=20270101f", "js/telemetry.js?v=20270101f", "js/detector.js?v=20270101f", "js/app.js?v=20270101f"]:
    check(asset in html, f"cache-bust {asset}")
check("APP_VERSION = 'web-20270101f'" in tele, "telemetry.js: APP_VERSION web-20270101f")
check("coughMaxMs: 1200" in det and "coughZcrMin: 280" in det and "coughCooldownMs: 650" in det, "detector.js: 기침 완화 기본값 1200/280/650")
check("coughMaxMs: 600" not in det and "coughZcrMin: 500" not in det and "coughCooldownMs: 1000" not in det, "detector.js: 예전 600/500/1000 기본값 제거")
check("startAbsDb: -50" in det and "coughPeakAbsDb: -46" in det, "detector.js: 보통 절대 하한 -50/-46 유지")
check("coughShape" in det and "!coughShape" in det, "detector.js: 기침 모양은 코골이·큰 소리로 중복 계산 안 함")
check("measureCough" in det and "setUserProfile" in det and "buildPersonalProfile" in det and "PERSONAL_BOUNDS" in det, "detector.js: 1회 측정·개인 프로필·안전 범위 API")
check("bamsum.userProfile" in appjs, "app.js: localStorage 키 bamsum.userProfile")
check("MIC_WAIT_TIMEOUT_MS = 25000" in appjs and "armCoughWatchdog(c, MIC_WAIT_TIMEOUT_MS)" in appjs, "app.js: 권한 팝업 25초 대기 유지")
check("profile" not in tele and "userProfile" not in tele, "telemetry.js: 개인 맞춤 필드 전송 없음(기존 컬럼 그대로)")
tele_cols = ["cough_count", "loud_count", "bg_db", "peak_db", "snore_count", "snore_minutes", "pause_count", "max_pause_sec", "quiet_ratio", "interrupted_count"]
check(all(c in tele for c in tele_cols) and "user_profile" not in tele and "calib" not in tele, "telemetry.js: 기존 숫자 컬럼만 유지")

check('id="coughCalRow"' in html and "내 기침 1번 맞춰 보기 (선택)" in html, "설정: 내 기침 1번 맞춰 보기(선택) 행")
check('id="coughCalBtn"' in html and 'id="coughCalReset"' in html and 'id="coughCalEcho"' in html, "설정: 맞춰 보기 버튼·초기화 버튼·상태 요약")
check('id="coughCalHintBtn"' in html and 'class="cal-hint"' in html, "홈: 선택 안내 링크")
check("body.is-recording .cal-hint{display:none}" in (ROOT / "css/app.css").read_text(encoding="utf-8"), "CSS: 측정 중 홈 안내 숨김")
check('id="coughCalSheet"' in html and "평소처럼 기침 1번(또는 ‘콜록’) 해 주세요" in appjs, "맞춤 시트·안내 문구")
check("2초" in appjs and "최대 6초" in appjs, "맞춤 안내: 2초 방 소음 + 최대 6초 듣기")
check("원본 음성 0 B · 소리 크기·길이·영교차율, 숫자만 이 기기에 저장하고 서버로 보내지 않아요." in html, "맞춤 시트 프라이버시 문구(숫자만·원본 음성 0 B)")

# ---------------- 2) 순수 규칙 엔진·맞춤 계산 ----------------
SIM_JS = r"""() => {
  function run(frames, cfg, profile) {
    BamAudio.setSensitivity('normal');
    BamAudio.setUserProfile(profile || null);
    const h = BamAudio.createHeuristic(0, cfg || BamAudio.CFG);
    const events = [];
    frames.forEach((f, i) => h.feed(f[0], f[1], i * 50).events.forEach(e => events.push(e)));
    const st = h.getState();
    return { events: events, floor: Math.round(st.floor * 10) / 10, snoreLike: st.pattern.snoreLike };
  }
  const cal = 100; // 5초 보정
  const bg = (n, db) => { const a = []; for (let i = 0; i < n; i++) a.push([db + 0.2 * Math.sin(i * 0.13), 120]); return a; };
  const count = (r, type) => r.events.filter(e => e.type === type).length;
  const out = {};

  BamAudio.setSensitivity('normal');
  BamAudio.setUserProfile(null);
  out.stationary = [-56, -45, -36].map(level => {
    const noise = bg(14400, level).map(([db], i) => [db + 2 * Math.sin(i/80), 600]);
    return run(noise).events.length;
  });
  const C = BamAudio.CFG;
  out.cfg = { coughMaxMs: C.coughMaxMs, coughZcrMin: C.coughZcrMin, coughCooldownMs: C.coughCooldownMs, startAbsDb: C.startAbsDb, coughPeakAbsDb: C.coughPeakAbsDb, coughPeakDb: C.coughPeakDb };

  function burst(frames, at, n, db, zcr) { for (let j = 0; j < n; j++) frames[at + j] = [db, zcr]; }

  // 긴 기침 850ms (zcr 1200) / 깊은 기침 (zcr 340, peak -38, 400ms) / 길고 깊은 기침 (850ms, zcr 340, -38)
  let f = bg(cal + 500, -80); burst(f, cal + 50, 17, -38, 1200);
  out.long850 = run(f); out.long850.cough = count(out.long850, 'coughLike'); out.long850.loud = count(out.long850, 'loudBurst');
  out.long850.snore = out.long850.snoreLike;
  out.long850.events = out.long850.events.filter(e => e.type === 'coughLike');

  f = bg(cal + 500, -80); burst(f, cal + 50, 8, -38, 340);
  out.deep = run(f); out.deep.cough = count(out.deep, 'coughLike'); out.deep.loud = count(out.deep, 'loudBurst'); out.deep.snore = out.deep.snoreLike;
  out.deep.events = out.deep.events.filter(e => e.type === 'coughLike');

  f = bg(cal + 500, -80); burst(f, cal + 50, 17, -38, 340);
  out.longDeep = run(f); out.longDeep.cough = count(out.longDeep, 'coughLike'); out.longDeep.loud = count(out.longDeep, 'loudBurst'); out.longDeep.snore = out.longDeep.snoreLike;
  out.longDeep.types = out.longDeep.events.map(e => e.type);

  f = bg(cal + 500, -80); burst(f, cal + 50, 24, -38, 1200);
  out.cough1200 = run(f); out.cough1200.cough = count(out.cough1200, 'coughLike');

  f = bg(cal + 500, -80); burst(f, cal + 50, 26, -38, 1200);
  out.cough1300 = run(f); out.cough1300.cough = count(out.cough1300, 'coughLike');

  // 빠른 두 번 기침: 각 300ms, 시작 간격 750ms(새 기준 650ms 쿨다운 밖) → 2회 / 400ms 간격 → 1회
  f = bg(cal + 500, -80); burst(f, cal + 50, 6, -34, 1200); burst(f, cal + 50 + 15, 6, -34, 1200);
  out.double750 = run(f); out.double750.cough = count(out.double750, 'coughLike');
  f = bg(cal + 500, -80); burst(f, cal + 50, 6, -34, 1200); burst(f, cal + 50 + 8, 6, -34, 1200);
  out.double400 = run(f); out.double400.cough = count(out.double400, 'coughLike');

  // -77.1 dB 조용한 방 12분 + 숨소리/뒤척임 20회 (예전 -77 dB 209 오탐 회귀)
  {
    function mulberry32(a) { return function () { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
    const total = cal + (12 * 60 * 1000) / 50;
    const frames = bg(total, -77.1);
    const rng = mulberry32(20261231);
    for (let k = 0; k < 20; k++) {
      const at = cal + Math.floor((k + 0.5) * (total - cal) / 20);
      if (k % 2 === 0) { const env = [-70, -66, -61, -58, -59, -64, -70]; for (let j = 0; j < env.length; j++) frames[at + j] = [env[j], 820 + Math.floor(rng() * 120)]; }
      else { const n = 16 + Math.floor(rng() * 3); const peak = -56.2 + rng() * 0.9; for (let j = 0; j < n; j++) frames[at + j] = [peak - 2.5 * Math.abs(j / (n - 1) - 0.5) * 2 - rng() * 0.5, 1300 + Math.floor(rng() * 600)]; }
    }
    out.quiet = run(frames); out.quiet.cough = count(out.quiet, 'coughLike'); out.quiet.loud = count(out.quiet, 'loudBurst'); out.quiet.events = out.quiet.events.slice(0, 3);
  }

  // 절대 하한 유지: -48 dB 깊은 기침(기본 -46 미만)은 기본 기준에서 0회
  f = bg(cal + 500, -80); burst(f, cal + 50, 8, -48, 340);
  out.belowFloor = run(f); out.belowFloor.cough = count(out.belowFloor, 'coughLike'); out.belowFloor.loud = count(out.belowFloor, 'loudBurst');

  // 코골이 유사는 그대로 (1.5초 zcr 200 -40 dB, 방 -72 dB)
  f = bg(cal + 600, -72); burst(f, cal + 100, 30, -40, 200);
  out.snore = run(f); out.snore.cough = count(out.snore, 'coughLike'); out.snore.snore = out.snore.snoreLike;

  // 개인 맞춤: 조용한 기침(-50 dB) 실측 → 기준 -56 dB 로 낮춰 -48 dB 기침을 잡는다(기본은 0회)
  const measured = { floorDb: -80, peakDb: -50, durationMs: 400, avgZcr: 600 };
  const prof = BamAudio.buildPersonalProfile(measured);
  f = bg(cal + 500, -80); burst(f, cal + 50, 8, -48, 500);
  const beforeProfile = run(f);
  const withProfile = run(f, BamAudio.CFG, prof);
  BamAudio.setUserProfile(null);
  const afterReset = run(f);
  out.profileApply = {
    profile: prof,
    before: count(beforeProfile, 'coughLike'), applied: count(withProfile, 'coughLike'), reset: count(afterReset, 'coughLike')
  };

  // 안전 범위 클램프
  out.clamp = {
    loud: BamAudio.buildPersonalProfile({ floorDb: -80, peakDb: -20, durationMs: 200, avgZcr: 3000 }),
    quiet: BamAudio.buildPersonalProfile({ floorDb: -80, peakDb: -62, durationMs: 150, avgZcr: 50 }),
    noisy: BamAudio.buildPersonalProfile({ floorDb: -48, peakDb: -40, durationMs: 5000, avgZcr: 2000 }),
    typical: BamAudio.buildPersonalProfile({ floorDb: -80, peakDb: -37.8, durationMs: 850, avgZcr: 340 })
  };
  // 변조된 프로필 거부
  out.tamper = {
    low: BamAudio.setUserProfile({ coughPeakAbsDb: -120, coughMaxMs: 1200, coughZcrMin: 280 }),
    wide: BamAudio.setUserProfile({ coughPeakAbsDb: -46, coughMaxMs: 9000, coughZcrMin: 280 }),
    zcr: BamAudio.setUserProfile({ coughPeakAbsDb: -46, coughMaxMs: 1200, coughZcrMin: 5 }),
    extra: BamAudio.setUserProfile({ coughPeakAbsDb: -46, coughMaxMs: 1200, coughZcrMin: 280, audio: 'data:audio/wav;base64,AAAA' }),
    afterResetCfg: { peak: BamAudio.CFG.coughPeakAbsDb, maxMs: BamAudio.CFG.coughMaxMs, zcr: BamAudio.CFG.coughZcrMin }
  };
  // 민감도 프리셋과 개인 맞춤 우선순위: 맞춤은 기침 3문턱에 남고, 민감도는 나머지 문턱을 바꾼다
  const p2 = BamAudio.setUserProfile(BamAudio.buildPersonalProfile(measured));
  BamAudio.setSensitivity('high');
  out.overrideHigh = { peak: BamAudio.CFG.coughPeakAbsDb, maxMs: BamAudio.CFG.coughMaxMs, zcr: BamAudio.CFG.coughZcrMin, startAbsDb: BamAudio.CFG.startAbsDb };
  BamAudio.setSensitivity('normal');
  BamAudio.setUserProfile(null);
  out.finalCfg = { peak: BamAudio.CFG.coughPeakAbsDb, maxMs: BamAudio.CFG.coughMaxMs, zcr: BamAudio.CFG.coughZcrMin };
  return out;
}"""


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def start_server():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(QuietHandler, directory=str(ROOT)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, port


# 합성 파형: 첫 샘플 기준 0~2600ms 는 -80 dB 방 소음, 2600~3450ms 만 -38 dB · 영교차율 ~340(170Hz 사인) 기침 1번
CAL_SYNTH = r"""
(() => {
  window.__calSynth = { startAt: null, floorAmp: 0.0001414, peakAmp: 0.0178, burstAtMs: 2600, burstMs: 850, freq: 170, bgFreq: 60 };
  AnalyserNode.prototype.getFloatTimeDomainData = function (buf) {
    const S = window.__calSynth;
    if (!S || !S.startAt) { for (let i = 0; i < buf.length; i++) buf[i] = 0; return; }
    const sr = this.context.sampleRate;
    const t = performance.now() - S.startAt;
    const on = t >= S.burstAtMs && t < S.burstAtMs + S.burstMs;
    const amp = on ? S.peakAmp : S.floorAmp;
    const f = on ? S.freq : S.bgFreq;
    for (let i = 0; i < buf.length; i++) buf[i] = amp * Math.sin(2 * Math.PI * f * i / sr);
  };
})();
"""

PENDING_GUM = r"""
(() => {
  if (navigator.mediaDevices) {
    navigator.mediaDevices.getUserMedia = function () { return new Promise(function () {}); };
  }
})();
"""

FAKE_ARGS = ["--no-sandbox", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"]

srv, port = start_server()
base = f"http://127.0.0.1:{port}/"


def new_ctx(browser, w=390, h=844, init_script=None):
    ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, is_mobile=True, has_touch=True)
    ctx.grant_permissions(["microphone"], origin=base)
    if init_script:
        ctx.add_init_script(init_script)
    page = ctx.new_page()
    errs = {"console": [], "pageerror": [], "reqs": [], "telemetry": []}
    page.on("console", lambda m: errs["console"].append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errs["pageerror"].append(str(e)))
    page.on("request", lambda r: errs["reqs"].append(r.url))

    def _tele(route):
        errs["telemetry"].append(json.loads(route.request.post_data or "{}"))
        route.fulfill(status=201, content_type="application/json", body="")

    ctx.route("https://zynrvdbrcwybubgbihsd.supabase.co/**", _tele)
    return ctx, page, errs


def overflow(page):
    return page.evaluate("() => ({ sw: document.documentElement.scrollWidth, iw: innerWidth })")


with sync_playwright() as p:
    # ---------- 2) 순수 규칙 엔진·맞춤 계산 ----------
    b = p.chromium.launch(executable_path=EXE, args=FAKE_ARGS)
    ctx0, page0, errs0 = new_ctx(b)
    page0.goto(base, wait_until="load")
    page0.wait_for_timeout(300)
    sim = page0.evaluate(SIM_JS)
    report["sim"] = sim
    cfg = sim["cfg"]
    check(cfg == {"coughMaxMs": 1200, "coughZcrMin": 280, "coughCooldownMs": 650, "startAbsDb": -50, "coughPeakAbsDb": -46, "coughPeakDb": 15}, f"기본 보통 CFG: {cfg}")

    ld = sim["longDeep"]
    ll = sim["long850"]
    check(ll["cough"] == 1 and ll["loud"] == 0 and ll["snore"] == 0, f"긴 기침 850ms → coughLike 1·중복 0: { {k: ll[k] for k in ('cough', 'loud', 'snore')} }")
    check(ll["events"] and ll["events"][0]["durationMs"] == 850 and ll["events"][0]["peakDb"] == -38, f"긴 기침 길이 850ms·피크 -38 dB: {ll['events']}")
    dp = sim["deep"]
    check(dp["cough"] == 1 and dp["loud"] == 0 and dp["snore"] == 0, f"깊은 기침(zcr 340, -38 dB) → coughLike 1·코골이 0·큰 소리 0: { {k: dp[k] for k in ('cough', 'loud', 'snore')} }")
    check(dp["events"] and 280 <= dp["events"][0]["zcr"] <= 360, f"깊은 기침 평균 영교차율 ≈ 340(꼬리 프레임 포함 296): {dp['events']}")
    check(ld["cough"] == 1 and ld["loud"] == 0 and ld["snore"] == 0 and ld["types"] == ["coughLike"], f"길고 깊은 기침 850ms·zcr 340 → coughLike만 1회(코골이·큰 소리 0): {ld['types']}")
    check(sim["cough1200"]["cough"] == 1, f"1200ms 기침 → coughLike 1: {sim['cough1200']['cough']}")
    check(sim["cough1300"]["cough"] == 0, f"1300ms(최대 1200 초과) → 기침 아님: {sim['cough1300']['cough']}")
    check(sim["double750"]["cough"] == 2, f"빠른 두 번 기침(750ms 간격) → 2회: {sim['double750']['cough']}")
    check(sim["double400"]["cough"] == 1, f"400ms 간격은 쿨다운(650ms) 안 → 1회: {sim['double400']['cough']}")
    check(sim["stationary"] == [0, 0, 0], "12분 지속 배경 소음 3종 오탐 없음")
    q = sim["quiet"]
    check(q["cough"] == 0 and q["loud"] == 0, f"-77 dB 조용한 방 12분 + 숨소리·뒤척임 20회 → 0/0: cough {q['cough']} loud {q['loud']}")
    check(abs(q["floor"] + 77.1) < 0.6, f"-77 dB 방 배경 보정 유지: {q['floor']}")
    bf = sim["belowFloor"]
    check(bf["cough"] == 0 and bf["loud"] == 0, f"절대 하한 유지: -48 dB 깊은 기침은 기본(-46)에서 0회: {bf['cough']}/{bf['loud']}")
    sn = sim["snore"]
    check(sn["snore"] == 1 and sn["cough"] == 0, f"코골이 유사(1.5초·저주파)는 그대로 감지·기침 아님: snore {sn['snore']} cough {sn['cough']}")

    pa = sim["profileApply"]
    check(pa["profile"] is not None and pa["profile"]["coughPeakAbsDb"] == -56 and pa["profile"]["coughMaxMs"] == 600 and pa["profile"]["coughZcrMin"] == 420, f"조용한 기침 실측(-50 dB·400ms·zcr600) → 맞춤 문턱 -56/600/420: {pa['profile']}")
    check(pa["before"] == 0 and pa["applied"] == 1 and pa["reset"] == 0, f"맞춤 적용: -48 dB 기침 0→1→0회: {pa}")
    cl = sim["clamp"]
    check(cl["loud"]["coughPeakAbsDb"] == -40 and cl["loud"]["coughMaxMs"] == 600 and cl["loud"]["coughZcrMin"] == 420, f"클램프(큰 기침): -40/600/420: {cl['loud']}")
    check(cl["quiet"]["coughPeakAbsDb"] == -56 and cl["quiet"]["coughMaxMs"] == 600 and cl["quiet"]["coughZcrMin"] == 180, f"클램프(매우 작은 기침): -56/600/180 — 0-noise 민감화 차단: {cl['quiet']}")
    check(cl["noisy"]["coughPeakAbsDb"] == -40 and cl["noisy"]["coughMaxMs"] == 1400 and cl["noisy"]["coughZcrMin"] == 420 and cl["noisy"]["coughPeakAbsDb"] >= -48 + 8, f"클램프(시끄러운 방 -48 dB): 기준 -40(소음보다 8 dB 위)·1400·420: {cl['noisy']}")
    ty = cl["typical"]
    check(ty["coughPeakAbsDb"] == -43.8 and ty["coughMaxMs"] == 1300 and ty["coughZcrMin"] == 238, f"실제 아이폰 유사(-37.8 dB·850ms·zcr340) → -43.8/1300/238: {ty}")
    for name, pr in cl.items():
        check(-56 <= pr["coughPeakAbsDb"] <= -40 and 600 <= pr["coughMaxMs"] <= 1400 and 180 <= pr["coughZcrMin"] <= 420, f"안전 범위 안: {name} {pr['coughPeakAbsDb']}/{pr['coughMaxMs']}/{pr['coughZcrMin']}")
    tm = sim["tamper"]
    check(tm["low"] is None and tm["wide"] is None and tm["zcr"] is None, f"범위 밖 프로필 거부: {tm['low']}/{tm['wide']}/{tm['zcr']}")
    check(tm["extra"] is not None and set(tm["extra"].keys()) <= PROFILE_NUM_KEYS and "audio" not in tm["extra"], f"여분 필드(오디오 문자열 등) 제거·숫자만: {tm['extra']}")
    check(tm["afterResetCfg"] == {"peak": -46, "maxMs": 1200, "zcr": 280}, f"프로필 거부·해제 시 기본 문턱 복귀: {tm['afterResetCfg']}")
    oh = sim["overrideHigh"]
    check(oh["peak"] == -56 and oh["maxMs"] == 600 and oh["zcr"] == 420 and oh["startAbsDb"] == -54, f"개인 맞춤은 민감도 프리셋보다 우선(기침 3문턱 유지·나머지 -54): {oh}")
    check(sim["finalCfg"] == {"peak": -46, "maxMs": 1200, "zcr": 280}, f"최종 기본 복귀: {sim['finalCfg']}")
    check(not errs0["console"] and not errs0["pageerror"], f"시뮬레이션 페이지 오류 0: {errs0['console'][:2]} {errs0['pageerror'][:2]}")
    ctx0.close()

    # ---------- 3) E2E 390×844: idle → 맞춤 실행 → 적용 → 새로고침 유지 → 초기화 ----------
    ctx, page, errs = new_ctx(b, 390, 844, init_script=CAL_SYNTH)
    page.goto(base, wait_until="load")
    page.wait_for_timeout(400)
    home = page.evaluate("""() => {
      const h = document.getElementById('coughCalHintBtn'), r = h.getBoundingClientRect(), st = getComputedStyle(h);
      const m = document.getElementById('emailHintBtn').getBoundingClientRect();
      return { vis: st.display !== 'none' && !h.hidden, text: h.innerText, x: r.x, y: r.y, w: r.width, h: r.height, right: r.right, mb: {y: m.y, h: m.height}, sw: document.documentElement.scrollWidth, iw: innerWidth };
    }""")
    report["e2e"]["home_hint_390"] = home
    check(home["vis"] and "내 기침 1번 맞춰 보기" in home["text"], f"390: 홈 선택 안내 보임: {home['text']!r}")
    check(home["x"] >= 0 and home["right"] <= home["iw"] and home["sw"] <= home["iw"], f"390: 홈 안내 넘침 0: {home}")
    check(home["y"] + home["h"] <= home["mb"]["y"] + 0.5, f"390: 홈 안내 두 줄이 겹치지 않음: cal bottom {home['y'] + home['h']:.1f} vs mail top {home['mb']['y']:.1f}")

    page.click("#coughCalHintBtn")
    page.wait_for_timeout(900)
    inview = page.evaluate("""() => { const r = document.getElementById('coughCalRow').getBoundingClientRect(); return { top: r.top, bottom: r.bottom, ih: innerHeight, sw: document.documentElement.scrollWidth, iw: innerWidth, active: document.activeElement && document.activeElement.id }; }""")
    check(inview["bottom"] > 0 and inview["top"] < inview["ih"] and inview["sw"] <= inview["iw"], f"390: 홈 안내 클릭 → 설정 맞춤 행으로 이동: {inview}")
    page.evaluate("() => { const r = document.getElementById('coughCalRow'); r.scrollIntoView({ block: 'center' }); }")
    page.wait_for_timeout(300)
    idle_ui = page.evaluate("""() => ({
      echo: document.getElementById('coughCalEcho').innerText, btn: document.getElementById('coughCalBtn').innerText,
      btnDisabled: document.getElementById('coughCalBtn').disabled, resetHidden: document.getElementById('coughCalReset').hidden,
      row: (() => { const r = document.getElementById('coughCalRow').getBoundingClientRect(); return { x: r.x, right: r.right, w: r.width }; })(),
      sw: document.documentElement.scrollWidth, iw: innerWidth
    })""")
    report["e2e"]["idle_ui"] = idle_ui
    check("기본 기준 사용 중 · 기침 -46 dB" in idle_ui["echo"] and idle_ui["btn"] == "맞춰 보기" and idle_ui["resetHidden"] is True, f"390: 설정 idle 상태 문구: {idle_ui}")
    check(idle_ui["row"]["x"] >= 0 and idle_ui["row"]["right"] <= idle_ui["iw"] and idle_ui["sw"] <= idle_ui["iw"], f"390: 설정 맞춤 행 넘침 0: {idle_ui}")
    page.screenshot(path=str(OUT / "calibration-idle-390x844.png"))

    tele_before = len(errs["telemetry"])
    page.evaluate("() => { window.__calSynth.startAt = performance.now() + 100; }")
    page.click("#coughCalBtn")
    page.wait_for_selector("#coughCalSheet:not([hidden])", timeout=3000)
    page.wait_for_timeout(200)
    opening = page.inner_text("#coughCalMsg")
    report["e2e"]["opening_msg"] = opening
    # 2초 방 소음 → '기침 1번' 안내가 뜨는지
    try:
        page.wait_for_function("() => document.getElementById('coughCalMsg').textContent.includes('평소처럼 기침 1번')", timeout=5000)
        listen_ok = True
    except Exception:
        listen_ok = False
    check(listen_ok, f"맞춤 2단계 안내 표시: '평소처럼 기침 1번(또는 콜록) 해 주세요' (opening={opening!r})")
    page.wait_for_function("() => document.getElementById('coughCalMsg').textContent.includes('맞춤 적용됨')", timeout=8000)
    page.wait_for_timeout(300)
    succ = page.evaluate("""() => ({
      msg: document.getElementById('coughCalMsg').innerText, sub: document.getElementById('coughCalSub').innerText,
      detail: document.getElementById('coughCalDetail').innerText, detailHidden: document.getElementById('coughCalDetail').hidden,
      done: document.getElementById('coughCalDone').innerText, retryHidden: document.getElementById('coughCalRetry').hidden,
      sheet: (() => { const r = document.querySelector('#coughCalSheet .mic-sheet-card').getBoundingClientRect(); return { x: r.x, right: r.right, w: r.width }; })(),
      sw: document.documentElement.scrollWidth, iw: innerWidth,
      raw: localStorage.getItem('bamsum.userProfile'),
      allKeys: Object.keys(localStorage)
    })""")
    report["e2e"]["success"] = succ
    check("맞춤 적용됨 · 기침 기준 -" in succ["msg"], f"성공 문구 '맞춤 적용됨 · 기침 기준 -XX dB': {succ['msg']!r}")
    check(succ["retryHidden"] is True and succ["done"] == "확인" and succ["detailHidden"] is False and "이 기침:" in succ["detail"], f"성공 상세·확인 버튼: {succ['detail']!r}")
    check(succ["sheet"]["x"] >= 0 and succ["sheet"]["right"] <= succ["iw"] and succ["sw"] <= succ["iw"], f"390: 맞춤 시트 넘침 0: {succ['sheet']}")
    check(len(errs["telemetry"]) == tele_before, f"맞춤 측정은 텔레메트리 전송 0: {len(errs['telemetry']) - tele_before}")
    ext = [u for u in errs["reqs"] if not (u.startswith(base) or u.startswith("data:") or u.startswith(TELEMETRY_BASE))]
    check(not ext, f"맞춤 중 예상 밖 외부 요청 0: {ext[:3]}")

    prof = json.loads(succ["raw"])
    report["e2e"]["profile"] = prof
    check(set(prof.keys()) <= PROFILE_NUM_KEYS and all(isinstance(v, (int, float)) for v in prof.values()), f"localStorage bamsum.userProfile 숫자만(오디오 없음): {prof}")
    check(len(succ["raw"]) < 400 and "data:" not in succ["raw"] and "audio" not in succ["raw"].lower(), f"프로필 크기 작음·오디오 문자열 없음: {len(succ['raw'])}")
    check(not any(k.startswith("bamsum.audio") or "recording" in k.lower() for k in succ["allKeys"]), f"오디오 저장 키 없음: {succ['allKeys']}")
    check(abs(prof["floorDb"] + 80) < 2.0, f"방 소음 실측 ≈ -80 dB: {prof['floorDb']}")
    check(-40 <= prof["peakDb"] <= -36, f"기침 피크 실측 ≈ -38 dB: {prof['peakDb']}")
    check(750 <= prof["durationMs"] <= 950, f"기침 길이 실측 ≈ 850ms: {prof['durationMs']}")
    check(250 <= prof["avgZcr"] <= 400, f"기침 영교차율 실측 ≈ 340: {prof['avgZcr']}")
    lo = min(-40, max(-56, prof["floorDb"] + 10))
    exp_peak = round(max(lo, min(-40, round(prof["peakDb"] - 6, 1))), 1)
    exp_dur = max(600, min(1400, round(prof["durationMs"] * 1.5 / 50) * 50))
    exp_zcr = max(180, min(420, round(prof["avgZcr"] * 0.7)))
    check(prof["coughPeakAbsDb"] == exp_peak and prof["coughMaxMs"] == exp_dur and prof["coughZcrMin"] == exp_zcr, f"맞춤 문턱 계산식 일치: got {prof['coughPeakAbsDb']}/{prof['coughMaxMs']}/{prof['coughZcrMin']} exp {exp_peak}/{exp_dur}/{exp_zcr}")
    shown = [int(x) for x in re.findall(r"-(\d+)\s*dB", succ["msg"])]
    js_round = lambda v: int(math.floor(v + 0.5))
    check(shown and shown[0] == abs(js_round(prof["coughPeakAbsDb"])), f"표시 기준(-XX dB) = 저장 문턱 반올림: msg {succ['msg']!r} / {prof['coughPeakAbsDb']}")
    check(page.evaluate("() => JSON.stringify(BamApp.getUserProfile())") == json.dumps(prof, separators=(",", ":")), "BamApp.getUserProfile() == 저장값")

    page.click("#coughCalDone")
    page.wait_for_timeout(400)
    applied_ui = page.evaluate("""() => ({
      hidden: document.getElementById('coughCalSheet').hidden, echo: document.getElementById('coughCalEcho').innerText,
      btn: document.getElementById('coughCalBtn').innerText, resetHidden: document.getElementById('coughCalReset').hidden,
      resetVis: (() => { const r = document.getElementById('coughCalReset').getBoundingClientRect(); return r.width > 0 && r.height > 0; })(),
      cfgs: { peak: BamAudio.CFG.coughPeakAbsDb, maxMs: BamAudio.CFG.coughMaxMs, zcr: BamAudio.CFG.coughZcrMin },
      sw: document.documentElement.scrollWidth, iw: innerWidth
    })""")
    report["e2e"]["applied_ui"] = applied_ui
    exp_echo = f"맞춤 적용됨 · 기침 기준 {int(math.floor(prof['coughPeakAbsDb'] + 0.5))} dB"
    check(applied_ui["hidden"] is True and applied_ui["echo"] == exp_echo, f"390: 설정 applied 요약 '{exp_echo}': {applied_ui['echo']!r}")
    check(applied_ui["btn"] == "다시 맞추기" and applied_ui["resetHidden"] is False and applied_ui["resetVis"], f"390: 적용 후 다시 맞추기·초기화 버튼 보임: {applied_ui}")
    check(applied_ui["cfgs"] == {"peak": prof["coughPeakAbsDb"], "maxMs": prof["coughMaxMs"], "zcr": prof["coughZcrMin"]}, f"CFG 즉시 반영: {applied_ui['cfgs']}")
    check(applied_ui["sw"] <= applied_ui["iw"], f"390: 적용 후 넘침 0: {applied_ui['sw']}/{applied_ui['iw']}")
    page.evaluate("() => { document.getElementById('coughCalRow').scrollIntoView({ block: 'center' }); }")
    page.wait_for_timeout(250)
    page.screenshot(path=str(OUT / "calibration-applied-390x844.png"))

    # 새로고침 유지
    page.reload(wait_until="load")
    page.wait_for_timeout(500)
    after_reload = page.evaluate("""() => ({
      prof: BamApp.getUserProfile(), cfgs: { peak: BamAudio.CFG.coughPeakAbsDb, maxMs: BamAudio.CFG.coughMaxMs, zcr: BamAudio.CFG.coughZcrMin },
      echo: document.getElementById('coughCalEcho').innerText, hint: document.getElementById('coughCalHintBtn').innerText,
      resetHidden: document.getElementById('coughCalReset').hidden
    })""")
    report["e2e"]["after_reload"] = after_reload
    check(after_reload["prof"] == prof and after_reload["cfgs"] == {"peak": prof["coughPeakAbsDb"], "maxMs": prof["coughMaxMs"], "zcr": prof["coughZcrMin"]}, f"새로고침 후 프로필·CFG 유지: {after_reload['cfgs']}")
    check(after_reload["echo"] == exp_echo and after_reload["resetHidden"] is False and "맞춤 적용됨" in after_reload["hint"], f"새로고침 후 요약·초기화·홈 안내 유지: {after_reload}")

    # 초기화
    page.click("#dockSettings")
    page.wait_for_timeout(700)
    page.click("#coughCalReset")
    page.wait_for_timeout(300)
    after_reset = page.evaluate("""() => ({
      raw: localStorage.getItem('bamsum.userProfile'), prof: BamApp.getUserProfile(),
      cfgs: { peak: BamAudio.CFG.coughPeakAbsDb, maxMs: BamAudio.CFG.coughMaxMs, zcr: BamAudio.CFG.coughZcrMin },
      echo: document.getElementById('coughCalEcho').innerText, resetHidden: document.getElementById('coughCalReset').hidden,
      btn: document.getElementById('coughCalBtn').innerText, hint: document.getElementById('coughCalHintBtn').innerText
    })""")
    report["e2e"]["after_reset"] = after_reset
    check(after_reset["raw"] is None and after_reset["prof"] is None, f"초기화 → localStorage·메모리 제거: {after_reset['raw']}")
    check(after_reset["cfgs"] == {"peak": -46, "maxMs": 1200, "zcr": 280}, f"초기화 → 기본 문턱 복귀 -46/1200/280: {after_reset['cfgs']}")
    check("기본 기준 사용 중 · 기침 -46 dB" in after_reset["echo"] and after_reset["resetHidden"] is True and after_reset["btn"] == "맞춰 보기", f"초기화 후 idle UI: {after_reset}")
    check("내 기침 1번 맞춰 보기" in after_reset["hint"], f"초기화 후 홈 안내 기본 문구: {after_reset['hint']!r}")
    check(not errs["console"] and not errs["pageerror"], f"390: 콘솔 오류 0: {errs['console'][:2]} {errs['pageerror'][:2]}")
    ctx.close()

    # ---------- 4) 375×667: 넘침 0 · 콘솔 오류 0 · 전체 흐름 ----------
    ctx, page, errs = new_ctx(b, 375, 667, init_script=CAL_SYNTH)
    page.goto(base, wait_until="load")
    page.wait_for_timeout(400)
    h375 = page.evaluate("""() => { const h = document.getElementById('coughCalHintBtn'), r = h.getBoundingClientRect(); const m = document.getElementById('emailHintBtn').getBoundingClientRect();
      return { vis: !h.hidden && getComputedStyle(h).display !== 'none', x: r.x, y: r.y, w: r.width, h: r.height, right: r.right, cy: r.y + r.height / 2, my: m.y + m.height / 2, sw: document.documentElement.scrollWidth, iw: innerWidth }; }""")
    report["e2e"]["home_hint_375"] = h375
    check(h375["vis"] and h375["x"] >= 0 and h375["right"] <= h375["iw"] and h375["sw"] <= h375["iw"], f"375: 홈 안내 보임·넘침 0: {h375}")
    check(h375["cy"] < h375["my"], f"375: 홈 안내 두 줄 겹침 0: cal cy {h375['cy']:.1f} < mail cy {h375['my']:.1f}")
    page.click("#dockSettings")
    page.wait_for_timeout(800)
    page.evaluate("() => { document.getElementById('coughCalRow').scrollIntoView({ block: 'center' }); }")
    page.wait_for_timeout(250)
    s375 = page.evaluate("""() => {
      const row = document.getElementById('coughCalRow').getBoundingClientRect();
      const ids = ['coughCalEcho','coughCalBtn','coughCalReset'];
      const out = { row: { x: row.x, right: row.right }, sw: document.documentElement.scrollWidth, iw: innerWidth };
      for (const id of ids) { const r = document.getElementById(id).getBoundingClientRect(); out[id] = { x: r.x, right: r.right, y: r.y, bottom: r.bottom, vis: r.width > 0 && r.height > 0 }; }
      return out;
    }""")
    report["e2e"]["settings_375"] = s375
    over375 = [k for k in ("coughCalEcho", "coughCalBtn") if s375[k]["x"] < -0.5 or s375[k]["right"] > s375["iw"] + 0.5]
    check(s375["sw"] <= s375["iw"] and s375["row"]["x"] >= 0 and s375["row"]["right"] <= s375["iw"] and not over375, f"375: 설정 맞춤 행 넘침 0: over={over375} sw={s375['sw']}/{s375['iw']}")
    page.evaluate("() => { window.__calSynth.startAt = performance.now() + 100; }")
    page.click("#coughCalBtn")
    page.wait_for_selector("#coughCalSheet:not([hidden])", timeout=3000)
    page.wait_for_function("() => document.getElementById('coughCalMsg').textContent.includes('맞춤 적용됨')", timeout=9000)
    page.wait_for_timeout(250)
    sh375 = page.evaluate("""() => { const c = document.querySelector('#coughCalSheet .mic-sheet-card').getBoundingClientRect(); const m = document.getElementById('coughCalMsg').getBoundingClientRect(); const b = document.getElementById('coughCalDone').getBoundingClientRect();
      return { sw: document.documentElement.scrollWidth, iw: innerWidth, card: { x: c.x, right: c.right, top: c.top, bottom: c.bottom, h: c.height }, ih: innerHeight, msgRight: m.right, btnBottom: b.bottom, btnRight: b.right }; }""")
    report["e2e"]["sheet_375"] = sh375
    check(sh375["sw"] <= sh375["iw"] and sh375["card"]["x"] >= 0 and sh375["card"]["right"] <= sh375["iw"] and sh375["msgRight"] <= sh375["iw"] and sh375["btnRight"] <= sh375["iw"], f"375: 맞춤 시트 넘침 0: {sh375}")
    check(sh375["card"]["top"] >= 0 and sh375["card"]["bottom"] <= sh375["ih"] + 1, f"375: 맞춤 시트가 화면 안(스크롤 없이): top {sh375['card']['top']:.1f} bottom {sh375['card']['bottom']:.1f} ih {sh375['ih']}")
    page.click("#coughCalDone")
    page.wait_for_timeout(300)
    check(page.evaluate("() => BamApp.getUserProfile() !== null && document.getElementById('coughCalReset').hidden === false"), "375: 맞춤 저장·초기화 버튼 보임")
    check(not errs["console"] and not errs["pageerror"], f"375: 콘솔 오류 0: {errs['console'][:2]} {errs['pageerror'][:2]}")
    ctx.close()
    b.close()

    # ---------- 5) 측정 중 숨김 + 권한 팝업 25초 대기(짧은 워치독 없음) ----------
    b2 = p.chromium.launch(executable_path=EXE, args=FAKE_ARGS)
    ctx, page, errs = new_ctx(b2, 390, 844)
    page.goto(base, wait_until="load")
    page.wait_for_timeout(400)
    check(page.locator("#coughCalHintBtn").is_visible(), "측정 전 홈 기침 안내 보임")
    page.click("#startBtn")
    page.wait_for_selector("body.is-recording", timeout=6000)
    page.wait_for_timeout(300)
    check(not page.locator("#coughCalHintBtn").is_visible(), "측정 중에는 홈 기침 안내 숨김")
    check(not page.locator("#emailHintBtn").is_visible(), "측정 중 홈 메일 안내 숨김(기존 유지)")
    # 측정 중 설정 드로어의 맞춤 버튼은 비활성
    page.click("#dockSettings")
    page.wait_for_timeout(600)
    dis = page.evaluate("() => ({ d: document.getElementById('coughCalBtn').disabled, aria: document.getElementById('coughCalBtn').getAttribute('aria-disabled') })")
    check(dis["d"] is True and dis["aria"] == "true", f"측정 중 맞춤 버튼 비활성: {dis}")
    page.click("#dockStart")
    page.wait_for_timeout(400)
    page.click("#stopBtn")
    page.wait_for_timeout(900)
    check(page.locator("#coughCalHintBtn").is_visible(), "측정 종료 후 홈 기침 안내 다시 보임")
    check(not errs["console"] and not errs["pageerror"], f"측정 중/후 콘솔 오류 0: {errs['console'][:2]} {errs['pageerror'][:2]}")
    ctx.close()

    ctx, page, errs = new_ctx(b2, 390, 844, init_script=PENDING_GUM)
    page.goto(base, wait_until="load")
    page.wait_for_timeout(400)
    page.click("#dockSettings")
    page.wait_for_timeout(700)
    page.click("#coughCalBtn")
    page.wait_for_selector("#coughCalSheet:not([hidden])", timeout=2000)
    page.wait_for_timeout(5200)  # 예전 4초 워치독이었다면 이미 실패로 끊겼을 시간 — 25초 대기 유지 확인
    pend = page.evaluate("""() => ({ msg: document.getElementById('coughCalMsg').innerText, retryHidden: document.getElementById('coughCalRetry').hidden, sheetHidden: document.getElementById('coughCalSheet').hidden, busy: BamApp.getCoughCalState().busy })""")
    report["e2e"]["pending_gum_5s"] = pend
    check(pend["sheetHidden"] is False and pend["retryHidden"] is True and "마이크를 준비하고 있어요" in pend["msg"] and pend["busy"] is True, f"권한 팝업 5초 대기 중에도 실패로 끊지 않음(25초 상한 유지): {pend}")
    page.click("#coughCalDone")
    page.wait_for_timeout(300)
    closed = page.evaluate("() => ({ hidden: document.getElementById('coughCalSheet').hidden, busy: BamApp.getCoughCalState().busy })")
    check(closed["hidden"] is True and closed["busy"] is False, f"대기 중 취소 → 시트 닫힘·정리: {closed}")
    check(not errs["console"] and not errs["pageerror"], f"권한 대기 취소 콘솔 오류 0: {errs['console'][:2]} {errs['pageerror'][:2]}")
    ctx.close()
    b2.close()

srv.shutdown()

report["ok"] = len(report["errors"]) == 0
(OUT / "cough-calibration-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({"ok": report["ok"], "errors": report["errors"], "n": len(report["checks"])}, ensure_ascii=False))
sys.exit(0 if report["ok"] else 1)
