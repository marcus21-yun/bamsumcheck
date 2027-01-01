#!/usr/bin/env python3
"""밤숨체크 PR #9 추가 검증 — 참고용 숙면 소리 패턴(숫자만 · 원본 음성 0 B)
- 정적: SQL additive ALTER(ADD COLUMN IF NOT EXISTS 6개 · DROP/DELETE 없음) · telemetry/app/detector 배선
- 규칙 엔진 합성 검증(detector.js):
  ① 코골이 유사 2회(1.5초·저주파) 12초 간격 → snoreLike 2 · pauseCount 1 · maxPauseSec ≈ 12
  ② 기침만 → snoreLike 0 · pauseMeasurable false (pause 는 NULL 로 남음)
  ③ 코골이 유사 2회 5초 간격 → pauseCount 0 · maxPauseSec ≈ 5
  ④ 중간에 프레임 끊김(>2초) → 끊긴 구간은 조용함으로 세지 않아 pauseMeasurable false
  ⑤ 큰 소리(고주파 1.5초)는 코골이 유사로 세지 않음
- E2E: 실제 마이크 시작(>5초 보정 후) → 화면 숨김 1회 → 종료
  · telemetry stop payload: snore_count·snore_minutes·quiet_ratio·interrupted_count 정수, pause 없음(측정 불가)
  · 자동 요약 메일 payload·로컬 세션 pattern 도 같은 숫자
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
NEW_COLS = ["snore_count", "snore_minutes", "pause_count", "max_pause_sec", "quiet_ratio", "interrupted_count"]

report = {"errors": [], "checks": {}}


def check(cond, msg):
    report["checks"][msg] = bool(cond)
    if not cond:
        report["errors"].append(msg)
        print("FAIL:", msg)
    return bool(cond)


# ---------------- 1) 정적 ----------------
for rel in FILES:
    t = (ROOT / rel).read_text(encoding="utf-8")
    check(not {w: t.count(w) for w in FORBIDDEN if t.count(w)}, f"금지어 0: {rel}")

sql = (ROOT / "supabase/bamsum_sessions.sql").read_text(encoding="utf-8")
sql_code = "\n".join(line for line in sql.splitlines() if not line.strip().startswith("--"))
check("add column if not exists" in sql_code.lower(), "SQL: ADD COLUMN IF NOT EXISTS (additive)")
for col in NEW_COLS:
    check(re.search(r"add column if not exists\s+" + col + r"\b", sql_code, re.I) is not None, f"SQL: {col} 컬럼 추가")
    check(re.search(r"check\s*\(\s*" + col + r"\s+is null or", sql_code, re.I) is not None, f"SQL: {col} 범위 CHECK")
check(not re.search(r"\b(drop|truncate|delete|update)\b", sql_code, re.I), "SQL: DROP/TRUNCATE/DELETE/UPDATE 없음(기존 데이터 보존)")
check("의료 지표 아님" in sql and "NULL" in sql, "SQL: 의료 지표 아님·측정 불가 NULL 주석")

tele = (ROOT / "js/telemetry.js").read_text(encoding="utf-8")
for k in ["snore_count", "snore_minutes", "pause_count", "max_pause_sec", "quiet_ratio", "interrupted_count"]:
    check(k in tele, f"telemetry.js: {k} 전송")
check("clampInt(info.quietPct, 0, 100)" in tele and "clampInt(info.interruptedCount, 0, 1000)" in tele, "telemetry.js: quiet 0..100·중단 횟수 범위")
check("APP_VERSION = 'web-20270101e'" in tele, "telemetry.js: 버전 web-20270101e")

det = (ROOT / "js/detector.js").read_text(encoding="utf-8")
check("type: 'snoreLike'" in det and "snoreZcrMax" in det and "pauseFrameGapMs" in det, "detector.js: 코골이 유사·정적 간격 추정 규칙")
appjs = (ROOT / "js/app.js").read_text(encoding="utf-8")
for f in ["patternFromRec", "viewPattern", "snoreCount", "pauseMeasurable", "interruptedCount"]:
    check(f in appjs, f"app.js: {f} 배선")

# ---------------- 2) 규칙 엔진 합성 검증 ----------------
SIM_JS = r"""() => {
  function run(frames) {
    const h = BamAudio.createHeuristic(0, BamAudio.CFG);
    frames.forEach((f) => h.feed(f[0], f[1], f[2]));
    const st = h.getState();
    return { floor: Math.round(st.floor * 10) / 10, pattern: st.pattern };
  }
  const step = 50, cal = 100; // 5초 보정
  const bg = (n, db) => { const a = []; for (let i = 0; i < n; i++) a.push([db + 0.2 * Math.sin(i * 0.13), 150]); return a; };
  function withTimes(arr) { return arr.map((x, i) => [x[0], x[1], i * step]); }
  function twoSnores(gapMs) {
    const total = cal + Math.round((gapMs + 20000) / step);
    const f = bg(total, -72);
    const t1 = cal + 40; // 2초 뒤
    const len = 30;      // 1.5초
    for (let j = 0; j < len; j++) f[t1 + j] = [-40, 200];
    const t2 = t1 + len + Math.round(gapMs / step);
    for (let j = 0; j < len; j++) f[t2 + j] = [-40, 200];
    return withTimes(f);
  }
  const out = {};
  out.pause12 = run(twoSnores(12000));
  out.pause5 = run(twoSnores(5000));
  const coughOnly = bg(cal + 600, -72); const ic = cal + 100;
  for (let j = 0; j < 5; j++) coughOnly[ic + j] = [-30, 1500];
  out.coughOnly = run(withTimes(coughOnly));
  // 고주파 지속 소리(1.5초, zcr 1500) → 코골이 유사 아님
  const highZcr = bg(cal + 600, -72); const ih = cal + 100;
  for (let j = 0; j < 30; j++) highZcr[ih + j] = [-30, 1500];
  out.highZcr = run(withTimes(highZcr));
  // 코골이 2회 사이 프레임 시각이 15초 점프(탭 숨김 등) → 조용함으로 세지 않음
  const seq = [];
  for (let i = 0; i < cal + 40; i++) seq.push([-72, 150, i * step]);
  for (let j = 0; j < 30; j++) seq.push([-40, 200, (cal + 40 + j) * step]);
  let t = (cal + 40 + 30) * step;
  for (let j = 0; j < 80; j++) seq.push([-72, 150, t + j * step]); // 4초 조용
  const jump = t + 80 * step + 15000;
  for (let j = 0; j < 20; j++) seq.push([-72, 150, jump + j * step]);
  const t2 = jump + 20 * step;
  for (let j = 0; j < 30; j++) seq.push([-40, 200, t2 + j * step]);
  for (let j = 0; j < 20; j++) seq.push([-72, 150, t2 + 30 * step + j * step]);
  out.gapJump = run(seq);
  // 민감도 프리셋
  const sens = {};
  ['low', 'normal', 'high'].forEach(lv => { BamAudio.setSensitivity(lv); sens[lv] = { snorePeakDb: BamAudio.CFG.snorePeakDb, snorePeakAbsDb: BamAudio.CFG.snorePeakAbsDb, pauseMinSec: BamAudio.CFG.pauseMinSec }; });
  BamAudio.setSensitivity('normal');
  out.sens = sens;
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


srv, port = start_server()
base = f"http://127.0.0.1:{port}/"

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=EXE, args=["--no-sandbox"])
    pg = b.new_page()
    errs0 = []
    pg.on("pageerror", lambda e: errs0.append(str(e)))
    pg.goto(base, wait_until="load")
    pg.wait_for_timeout(300)
    sim = pg.evaluate(SIM_JS)
    report["sim"] = sim
    p12 = sim["pause12"]["pattern"]
    check(p12["snoreLike"] == 2 and p12["snoreMinutes"] == 1, f"① 코골이 유사 2회·1분: {p12}")
    check(p12["pauseMeasurable"] is True and p12["pauseCount"] == 1 and 11 <= p12["maxPauseSec"] <= 13, f"① 12초 간격 → pause 1회·최대 12초: {p12}")
    check(p12["quietRatio"] is not None and 80 <= p12["quietRatio"] <= 100, f"① 조용한 시간 비율 80~100%: {p12['quietRatio']}")
    p5 = sim["pause5"]["pattern"]
    check(p5["snoreLike"] == 2 and p5["pauseMeasurable"] is True and p5["pauseCount"] == 0 and 4 <= p5["maxPauseSec"] <= 6, f"③ 5초 간격 → 10초 이상 정적 간격 0회·최대 ~5초: {p5}")
    cg = sim["coughOnly"]["pattern"]
    check(cg["snoreLike"] == 0 and cg["pauseMeasurable"] is False and cg["quietRatio"] >= 90, f"② 기침만 → 코골이 0·pause 측정 불가: {cg}")
    hz = sim["highZcr"]["pattern"]
    check(hz["snoreLike"] == 0, f"⑤ 고주파 지속 소리는 코골이 유사 아님: {hz}")
    gj = sim["gapJump"]["pattern"]
    check(gj["snoreLike"] == 2 and gj["pauseMeasurable"] is False, f"④ 프레임 끊김 구간은 정적 간격으로 세지 않음: {gj}")
    s = sim["sens"]
    check(s["low"]["snorePeakAbsDb"] == -42 and s["normal"]["snorePeakAbsDb"] == -46 and s["high"]["snorePeakAbsDb"] == -50 and s["normal"]["pauseMinSec"] == 10, f"민감도별 코골이 하한 -42/-46/-50·pause 10초: {s}")
    check(not errs0, f"시뮬레이션 pageerror 0: {errs0[:2]}")
    pg.close()

    # ---------------- 3) E2E: 5초 보정 후 종료 + 화면 숨김 1회 → 텔레메트리·메일 숫자 ----------------
    bm = p.chromium.launch(executable_path=EXE, args=["--no-sandbox", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
    ctx = bm.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    ctx.grant_permissions(["microphone"], origin=base)
    page = ctx.new_page()
    errs = {"console": [], "pageerror": [], "telemetry": [], "mail": []}
    page.on("console", lambda m: errs["console"].append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errs["pageerror"].append(str(e)))

    def _tele(route):
        errs["telemetry"].append(json.loads(route.request.post_data or "{}"))
        route.fulfill(status=201, content_type="application/json", body="")

    def _mail(route):
        errs["mail"].append(json.loads(route.request.post_data or "{}"))
        route.fulfill(status=200, content_type="text/plain", body='{"ok":true}')

    ctx.route("https://zynrvdbrcwybubgbihsd.supabase.co/**", _tele)
    ctx.route("https://script.google.com/**", _mail)
    page.goto(base, wait_until="load")
    page.wait_for_timeout(400)
    page.evaluate("() => { localStorage.setItem('bamsum.summaryEmail', 'night-test@example.org'); localStorage.setItem('bamsum.summaryConsent', '1'); }")
    page.reload(wait_until="load")
    page.wait_for_timeout(400)
    page.click("#startBtn")
    page.wait_for_selector("body.is-recording", timeout=6000)
    page.wait_for_timeout(6500)  # 5초 보정 후 조용한 프레임 누적
    page.evaluate("""() => {
      try { Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' }); } catch (e) {}
      document.dispatchEvent(new Event('visibilitychange'));
    }""")
    page.wait_for_timeout(300)
    page.evaluate("""() => {
      try { Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'visible' }); } catch (e) {}
      document.dispatchEvent(new Event('visibilitychange'));
    }""")
    page.wait_for_timeout(500)
    page.click("#stopBtn")
    page.wait_for_timeout(900)
    stop_rows = [t for t in errs["telemetry"] if t.get("event_type") == "stop"]
    check(len(stop_rows) == 1, f"E2E stop 텔레메트리 1건: {[t.get('event_type') for t in errs['telemetry']]}")
    stp = stop_rows[0] if stop_rows else {}
    report["stop_payload"] = {k: stp.get(k) for k in ["snore_count", "snore_minutes", "pause_count", "max_pause_sec", "quiet_ratio", "interrupted_count"]}
    check(stp.get("snore_count") == 0 and stp.get("snore_minutes") == 0, f"E2E 조용한 가짜 마이크 → 코골이 유사 0: {report['stop_payload']}")
    check(isinstance(stp.get("quiet_ratio"), int) and 0 <= stp["quiet_ratio"] <= 100, f"E2E quiet_ratio 정수 0..100: {stp.get('quiet_ratio')!r}")
    check(stp.get("interrupted_count") == 1, f"E2E 화면 숨김 1회 → interrupted_count 1: {stp.get('interrupted_count')!r}")
    check("pause_count" not in stp and "max_pause_sec" not in stp, f"E2E 코골이 없음 → pause 는 NULL(전송 생략): {stp.get('pause_count')!r}")
    st_local = page.evaluate("() => JSON.parse(localStorage.getItem('bamsum.web.v1')).night_sessions.slice(-1)[0].pattern")
    report["session_pattern"] = st_local
    check(st_local and st_local["snoreCount"] == 0 and st_local["pauseCount"] is None and st_local["maxPauseSec"] is None, f"E2E 로컬 세션 pattern: {st_local}")
    check(st_local and isinstance(st_local["quietPct"], int) and 0 <= st_local["quietPct"] <= 100 and st_local["interruptedCount"] == 1, f"E2E 로컬 quietPct·중단 1회: {st_local}")
    check(len(errs["mail"]) == 1, f"E2E 자동 요약 메일 1회: {len(errs['mail'])}")
    if errs["mail"]:
        sm = errs["mail"][0].get("summary") or {}
        report["mail_summary"] = sm
        check(sm.get("snore") == 0 and sm.get("snoreMin") == 0 and sm.get("interrupted") == 1, f"E2E 메일 숫자 요약 snore·interrupted: {sm}")
        check(isinstance(sm.get("quietPct"), int) and 0 <= sm["quietPct"] <= 100, f"E2E 메일 quietPct 정수: {sm.get('quietPct')!r}")
        check("pause" not in sm and "maxPauseSec" not in sm, f"E2E 메일 pause 생략(측정 불가): {sm}")
        check(all(isinstance(sm.get(k), int) for k in ("cough", "loud", "snore", "snoreMin", "interrupted")), "E2E 메일 소리 수치 정수")
    beta = page.evaluate("() => BamApp.buildBetaText()")
    check("참고용 소리 패턴" in beta and "코골이 유사" in beta and "측정 안 됨(코골이 유사 감지 부족)" in beta and "화면 숨김·마이크 중단: 1회" in beta, "E2E 메일 본문 요약(buildBetaText)에 패턴·정직 표기")
    check(not errs["console"] and not errs["pageerror"], f"E2E 콘솔 오류 0: {errs['console'][:2]} {errs['pageerror'][:2]}")
    ctx.close()
    bm.close()

srv.shutdown()
report["ok"] = not report["errors"]
(OUT / "sleep-pattern-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({"ok": report["ok"], "errors": report["errors"], "n": len(report["checks"])}, ensure_ascii=False))
sys.exit(0 if report["ok"] else 1)
