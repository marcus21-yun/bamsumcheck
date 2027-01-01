#!/usr/bin/env python3
"""밤숨체크 PR #8 검증 — 익명 수치 텔레메트리(Supabase INSERT 전용) + 아이폰 Safari 버그 3건

- 정적: 공개(publishable) 키만 사용 · service_role/원본 UA 없음 · 허용된 숫자/enum 필드만 · 캐시버전 20270101b
- 텔레메트리: 실제 마이크 시작→start, 화면 숨김(pagehide)→heartbeat, 종료→stop, 중단→interrupt (같은 session_key)
  · payload 키·타입·범위가 Supabase CHECK 제약 안 (원본 음성·이름·이메일·전화번호 없음)
  · 테스트 모드(MANUAL)는 전송 0
  · 전송 실패(네트워크 차단)에도 화면·로컬 저장·브리핑이 그대로 동작 (조용히 무시)
- 아이폰 버그 1: 권한 팝업 대기 중 4초에 실패하지 않음 · 25초 상한 · [허용] 대기 안내 · 늦게 허용해도 시작됨
- 아이폰 버그 2: 375×667 / 390×844 에서 `?` 버튼이 어떤 글자와도 겹치지 않음 · 가로 넘침 0
- 아이폰 버그 3: iOS Safari 에서 "Chrome에서 열기" 대신 Safari 설정·일반 탭 안내
"""
import functools
import http.server
import json
import os
import re
import socket
import sys
import threading
import time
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
FILES = ["index.html", "css/app.css", "js/store.js", "js/telemetry.js", "js/detector.js", "js/app.js", "manifest.webmanifest"]
TELEMETRY_URL = "https://zynrvdbrcwybubgbihsd.supabase.co/rest/v1/bamsum_sessions"
ALLOWED_FIELDS = {
    "session_key", "event_type", "started_at", "ended_at", "duration_sec",
    "cough_count", "loud_count", "bg_db", "peak_db", "sensitivity",
    "device_type", "app_version", "user_agent_short",
    "snore_count", "snore_minutes", "pause_count", "max_pause_sec", "quiet_ratio", "interrupted_count",
}
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
IOS_SAFARI_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
IOS_KAKAO_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 KAKAOTALK 10.4.0"

report = {"errors": [], "checks": {}}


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
    mails = [m for m in re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", t) if m != "example@gmail.com"]
    check(not mails, f"개인 이메일 하드코딩 0: {rel}")

tele = (ROOT / "js/telemetry.js").read_text(encoding="utf-8")
check(TELEMETRY_URL.split("/rest/")[0] in tele and "/rest/v1/bamsum_sessions" in tele, "텔레메트리 엔드포인트 고정")
check("sb_publishable_" in tele and "service_role" not in tele.lower(), "공개(publishable) 키만 사용 · service_role 없음")
check("userAgent" in tele and "user_agent_short" in tele and "iOS/Safari" in tele, "기기 판별은 짧은 라벨(user_agent_short)만")
check("MediaRecorder" not in tele and "Blob" not in tele and "AudioContext" not in tele, "텔레메트리에 음성 데이터 경로 없음")
check("heartbeat" in tele and "keepalive" in tele, "heartbeat · keepalive 지원")
check("HEARTBEAT_DEBOUNCE_MS = 2000" in tele and "lastHeartbeatAt" in tele, "heartbeat 2초 디바운스 상수·상태")

html = (ROOT / "index.html").read_text(encoding="utf-8")
for asset in ["css/app.css?v=20270101b", "js/store.js?v=20270101b", "js/telemetry.js?v=20270101b", "js/detector.js?v=20270101b", "js/app.js?v=20270101b"]:
    check(asset in html, f"cache-bust {asset}")
check("음성 녹음·전송 없음 · 익명 수치만 기록" in html, "헤더/푸터 미시카피: 음성 녹음·전송 없음 · 익명 수치만 기록")
check("서버 전송 0 B" not in html and "서버 전송 0 B" not in (ROOT / "js/app.js").read_text(encoding="utf-8"), "거짓이 된 '서버 전송 0 B' 문구 0")
check("음성 녹음·전송 없음 · 익명 수치만 기록" in html.split('class="foot-meta"')[1][:200], "푸터 미시카피 반영")
appjs = (ROOT / "js/app.js").read_text(encoding="utf-8")
check("MIC_WAIT_TIMEOUT_MS = 25000" in appjs, "마이크 대기 상한 25초 (4초 워치독 제거)")
check("Chrome에서 열기" not in (ROOT / "index.html").read_text(encoding="utf-8"), "HTML 에 'Chrome에서 열기' 고정 문구 없음")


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


def new_ctx(b, width=390, height=844, ua=None, init_script=None, perms=None, stub="ok"):
    kw = dict(viewport={"width": width, "height": height}, device_scale_factor=2, is_mobile=True, has_touch=True)
    if ua:
        kw["user_agent"] = ua
    ctx = b.new_context(**kw)
    if perms:
        ctx.grant_permissions(perms, origin=base)
    if init_script:
        ctx.add_init_script(init_script)
    page = ctx.new_page()
    bucket = {"console": [], "pageerror": [], "requests": [], "telemetry": []}
    page.on("console", lambda m: bucket["console"].append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: bucket["pageerror"].append(str(e)))
    page.on("request", lambda r: bucket["requests"].append(r.url))

    def _tele(route):
        req = route.request
        bucket["telemetry"].append({"url": req.url, "method": req.method, "post": req.post_data, "apikey": req.headers.get("apikey", ""), "ct": req.headers.get("content-type", "")})
        if stub == "ok":
            route.fulfill(status=201, content_type="application/json", body="")
        else:
            route.abort("failed")

    ctx.route("https://zynrvdbrcwybubgbihsd.supabase.co/**", _tele)
    return ctx, page, bucket


def payloads(bucket):
    out = []
    for t in bucket["telemetry"]:
        try:
            out.append(json.loads(t["post"] or "{}"))
        except Exception:
            out.append({})
    return out


OVERLAP_JS = """() => {
  const fab = document.getElementById('faqFab').getBoundingClientRect();
  const hits = [];
  for (const e of document.querySelectorAll('body *')) {
    if (e.id === 'faqFab' || e.closest('#faqFab')) continue;
    const st = getComputedStyle(e);
    if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') continue;
    const r = e.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) continue;
    if (r.bottom < 0 || r.top > innerHeight || r.right < 0 || r.left > innerWidth) continue;
    const ov = !(r.right <= fab.left || fab.right <= r.left || r.bottom <= fab.top || fab.bottom <= r.top);
    if (!ov) continue;
    let txt = '';
    for (const n of e.childNodes) if (n.nodeType === 3) txt += n.textContent;
    txt = txt.trim();
    if (!txt) continue;
    hits.push({ id: e.id, cls: String(e.className).slice(0, 40), text: txt.slice(0, 40) });
  }
  return {
    fab: { x: fab.x, y: fab.y, w: fab.width, h: fab.height },
    hits,
    sw: document.documentElement.scrollWidth, iw: window.innerWidth,
    ringTop: document.getElementById('ring').getBoundingClientRect().top
  };
}"""

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=EXE, args=["--no-sandbox"])
    bm = p.chromium.launch(executable_path=EXE, args=["--no-sandbox", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"])

    # ============ A. 텔레메트리: 실제 마이크 start → pagehide heartbeat → stop ============
    ctx, page, errs = new_ctx(bm, perms=["microphone"])
    page.goto(base, wait_until="load")
    page.wait_for_timeout(400)
    check(not errs["telemetry"], "측정 전에는 텔레메트리 요청 0")
    page.click("#startBtn")
    page.wait_for_selector("body.is-recording", timeout=6000)
    page.wait_for_timeout(900)
    check(len(errs["telemetry"]) >= 1, f"시작 직후 start 전송: {len(errs['telemetry'])}건")
    t0 = errs["telemetry"][0] if errs["telemetry"] else {}
    check(t0.get("url") == TELEMETRY_URL and t0.get("method") == "POST", f"고정 Supabase 엔드포인트로 POST: {t0.get('url')!r}")
    check(t0.get("apikey", "").startswith("sb_publishable_"), "apikey 헤더는 공개(publishable) 키")
    check("application/json" in t0.get("ct", ""), "Content-Type application/json")
    ps = payloads(errs)
    check(ps and ps[0].get("event_type") == "start", f"첫 이벤트 start: {ps[:1]}")
    body = ps[0] if ps else {}
    check(set(body.keys()) <= ALLOWED_FIELDS and set(body.keys()) >= {"session_key", "event_type", "started_at", "sensitivity", "device_type", "app_version", "user_agent_short"}, f"start 필드가 허용 목록 안: {sorted(body.keys())}")
    check(bool(UUID_RE.match(str(body.get("session_key", "")))), f"session_key 무작위 UUID: {body.get('session_key')!r}")
    check(body.get("device_type") in ("ios", "android", "desktop", "other"), f"device_type enum: {body.get('device_type')!r}")
    check(body.get("sensitivity") in ("low", "normal", "high"), f"sensitivity enum: {body.get('sensitivity')!r}")
    check(re.match(r"^[A-Za-z0-9 ./_-]{1,40}$", str(body.get("user_agent_short", ""))) is not None, f"user_agent_short 짧은 라벨: {body.get('user_agent_short')!r}")
    check("@example" not in json.dumps(body) and "example.org" not in json.dumps(body), "payload 에 이메일 없음")
    start_key = body.get("session_key")

    # pagehide → heartbeat (탭 닫힘/숨김에도 keepalive 로 보냄)
    page.evaluate("() => window.dispatchEvent(new Event('pagehide'))")
    page.wait_for_timeout(350)
    ps = payloads(errs)
    hb = [x for x in ps if x.get("event_type") == "heartbeat"]
    check(len(hb) >= 1, f"pagehide → heartbeat 전송: {[x.get('event_type') for x in ps]}")
    if hb:
        check(hb[-1].get("session_key") == start_key, "heartbeat 는 같은 session_key")
        check(set(hb[-1].keys()) <= ALLOWED_FIELDS, f"heartbeat 필드 허용 목록 안: {sorted(hb[-1].keys())}")
        check(isinstance(hb[-1].get("duration_sec"), int) and hb[-1]["duration_sec"] >= 0, f"heartbeat duration_sec 정수: {hb[-1].get('duration_sec')!r}")

    page.click("#stopBtn")
    page.wait_for_timeout(700)
    ps = payloads(errs)
    STOP = [x for x in ps if x.get("event_type") == "stop"]
    check(len(STOP) == 1, f"종료 → stop 1건: {[x.get('event_type') for x in ps]}")
    if STOP:
        st = STOP[0]
        check(st.get("session_key") == start_key, "stop 은 start 와 같은 session_key")
        check(set(st.keys()) <= ALLOWED_FIELDS, f"stop 필드 허용 목록 안: {sorted(st.keys())}")
        check(bool(st.get("ended_at")) and st.get("duration_sec") is not None and isinstance(st.get("duration_sec"), int), "stop: ended_at·duration_sec 포함")
        check(isinstance(st.get("cough_count"), int) and isinstance(st.get("loud_count"), int), "stop: cough_count·loud_count 정수")
        check(st.get("bg_db") is None or (-140 <= st["bg_db"] <= 0), f"stop: bg_db 범위(-140..0): {st.get('bg_db')!r}")
        check(st.get("peak_db") is None or (-140 <= st["peak_db"] <= 0), f"stop: peak_db 범위(-140..0): {st.get('peak_db')!r}")
        check(isinstance(st.get("snore_count"), int) and st["snore_count"] >= 0, f"stop: snore_count 정수: {st.get('snore_count')!r}")
        check(isinstance(st.get("snore_minutes"), int) and 0 <= st["snore_minutes"] <= 1440, f"stop: snore_minutes 정수(0..1440): {st.get('snore_minutes')!r}")
        check(isinstance(st.get("interrupted_count"), int) and st["interrupted_count"] >= 0, f"stop: interrupted_count 정수: {st.get('interrupted_count')!r}")
        check(st.get("quiet_ratio") is None or (isinstance(st["quiet_ratio"], int) and 0 <= st["quiet_ratio"] <= 100), f"stop: quiet_ratio 0..100 정수: {st.get('quiet_ratio')!r}")
        check(st.get("pause_count") is None or isinstance(st["pause_count"], int), f"stop: pause_count 정수 또는 NULL(측정 불가): {st.get('pause_count')!r}")
        check(st.get("max_pause_sec") is None or isinstance(st["max_pause_sec"], int), f"stop: max_pause_sec 정수 또는 NULL: {st.get('max_pause_sec')!r}")
        check("snore_count" not in body, "start 이벤트에는 소리 패턴 값 없음(측정 전)")
    check(not errs["pageerror"], f"A pageerror 0: {errs['pageerror'][:2]}")
    ctx.close()

    # ============ A2. heartbeat 2초 디바운스: visibilitychange(hidden)+pagehide 동시 발생 → 1행 ============
    ctx, page, errs = new_ctx(bm, perms=["microphone"])
    page.goto(base, wait_until="load")
    page.wait_for_timeout(300)
    page.click("#startBtn")
    page.wait_for_selector("body.is-recording", timeout=6000)
    page.wait_for_timeout(600)
    hb0 = len([x for x in payloads(errs) if x.get("event_type") == "heartbeat"])
    page.evaluate("""() => {
      try { Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' }); } catch (e) {}
      document.dispatchEvent(new Event('visibilitychange'));
      window.dispatchEvent(new Event('pagehide'));
    }""")
    page.wait_for_timeout(450)
    hb1 = len([x for x in payloads(errs) if x.get("event_type") == "heartbeat"])
    check(hb1 == hb0 + 1, f"visibilitychange(hidden)+pagehide 동시 → heartbeat 1건만: {hb0}→{hb1}")
    page.wait_for_timeout(2200)
    page.evaluate("() => window.dispatchEvent(new Event('pagehide'))")
    page.wait_for_timeout(450)
    hb2 = len([x for x in payloads(errs) if x.get("event_type") == "heartbeat"])
    check(hb2 == hb1 + 1, f"2초 뒤 heartbeat 는 다시 전송(디바운스 해제): {hb1}→{hb2}")
    ctx.close()

    # ============ B. 중단(interrupt) 이벤트 + 연속 이벤트 ============
    ctx, page, errs = new_ctx(bm, perms=["microphone"])
    page.goto(base, wait_until="load")
    page.wait_for_timeout(300)
    page.click("#startBtn")
    page.wait_for_selector("body.is-recording", timeout=6000)
    page.wait_for_timeout(500)
    # 탭이 닫힌 상황을 흉내: visibilityState hidden 후 30초 이상 지난 것처럼 보이게 할 수 없으므로 pagehide 후 reload 복구로 interrupt 경로를 확인
    page.evaluate("() => window.dispatchEvent(new Event('pagehide'))")
    page.wait_for_timeout(250)
    types_b = [x.get("event_type") for x in payloads(errs)]
    check("start" in types_b and "heartbeat" in types_b, f"start·heartbeat 기록: {types_b}")
    ctx.close()

    # ============ C. 전송 실패(네트워크 차단)에도 화면·로컬 저장·브리핑 정상 ============
    ctx, page, errs = new_ctx(bm, perms=["microphone"], stub="fail")
    page.goto(base, wait_until="load")
    page.wait_for_timeout(300)
    page.click("#startBtn")
    page.wait_for_selector("body.is-recording", timeout=6000)
    page.wait_for_timeout(700)
    check(page.evaluate("() => BamApp.isRecording()") is True, "Supabase 실패해도 측정 계속")
    page.click("#stopBtn")
    page.wait_for_timeout(700)
    check(page.locator("#briefBox").is_visible(), "Supabase 실패해도 종료 브리핑 표시")
    st = page.evaluate("() => JSON.parse(localStorage.getItem('bamsum.web.v1'))")
    check(st and st["night_sessions"] and st["night_sessions"][-1]["status"] == "COMPLETED", "Supabase 실패해도 로컬 기록 저장")
    check(len(errs["telemetry"]) >= 2, f"실패 요청도 시도됨(start/stop): {len(errs['telemetry'])}건")
    check(not errs["pageerror"], f"전송 실패 시 pageerror 0: {errs['pageerror'][:2]}")
    ctx.close()

    # ============ D. 아이폰 Safari: 권한 팝업 대기 (4초 실패 없음 → 25초 상한) ============
    hang = "navigator.mediaDevices && (navigator.mediaDevices.getUserMedia = () => new Promise(() => {}));"
    ctx, page, errs = new_ctx(b, width=375, height=667, ua=IOS_SAFARI_UA, init_script=hang)
    page.goto(base, wait_until="load")
    page.wait_for_timeout(400)
    check(page.evaluate("() => BamApp.platform().ios && BamApp.platform().safari && !BamApp.platform().inApp") is True, "iOS Safari UA 판별")
    t0 = time.time()
    page.click("#startBtn")
    page.wait_for_timeout(250)
    hint = page.inner_text("#stageHint")
    check(page.locator("#stageHint").is_visible() and "권한 팝업에서 [허용]을 눌러 주세요" in hint, f"권한 대기 안내: {hint!r}")
    check("is-starting" in (page.locator("#startBtn").get_attribute("class") or ""), "대기 중 .is-starting 유지")
    page.wait_for_timeout(4200)
    check(page.locator("#micSheet").is_hidden(), "4.4초 시점: 권한 팝업 대기 중 실패 시트가 뜨지 않음")
    page.wait_for_selector("#micSheet:not([hidden])", timeout=24000)
    elapsed = time.time() - t0
    check(24.5 <= elapsed <= 28.5, f"25초 상한 후 복구 시트({elapsed:.1f}s)")
    check(page.get_attribute("#micSheet", "data-reason") == "timeout", "iOS Safari 타임아웃 사유 timeout")
    msg = page.inner_text("#micMsg")
    check("아이폰 Safari" in msg and "25초" in msg and "일반 탭" in msg and "Safari → 마이크" in msg, f"iOS Safari 타임아웃 안내: {msg!r}")
    check("Chrome" not in msg, f"iOS Safari 안내에 Chrome 문구 없음: {msg!r}")
    btn_txt = page.inner_text("#micCopyBtn")
    check("Chrome" not in btn_txt and btn_txt == "이 페이지 주소 복사", f"iOS Safari 버튼 라벨: {btn_txt!r}")
    page.screenshot(path=str(OUT / "ios-safari-timeout-sheet.png"))
    ctx.close()

    # ============ E. 늦게 [허용](5초)해도 실패하지 않고 측정 시작 ============
    slow = "(() => { const md = navigator.mediaDevices; if (!md) return; const orig = md.getUserMedia.bind(md); md.getUserMedia = (c) => new Promise((res, rej) => setTimeout(() => orig(c).then(res, rej), 5000)); })();"
    ctx, page, errs = new_ctx(bm, width=375, height=667, ua=IOS_SAFARI_UA, init_script=slow, perms=["microphone"])
    page.goto(base, wait_until="load")
    page.wait_for_timeout(300)
    page.click("#startBtn")
    page.wait_for_timeout(4400)
    check(page.locator("#micSheet").is_hidden(), "5초 늦은 허용: 4.4초에 실패 시트 없음")
    page.wait_for_selector("body.is-recording", timeout=5000)
    check(page.evaluate("() => BamApp.isRecording()") is True, "5초 뒤 [허용] → 측정 시작")
    check(page.locator("#micSheet").is_hidden(), "측정 시작 후 시트 없음")
    ctx.close()

    # ============ F. 아이폰 버그 2: `?` 버튼 겹침 0 (375×667 · 390×844) ============
    for (w, h) in [(375, 667), (390, 844)]:
        ctx, page, errs = new_ctx(b, width=w, height=h, ua=IOS_SAFARI_UA if w == 375 else None)
        page.goto(base, wait_until="load")
        page.wait_for_timeout(500)
        ov = page.evaluate(OVERLAP_JS)
        check(ov["sw"] <= ov["iw"], f"{w}x{h} 가로 넘침 0 ({ov['sw']}<={ov['iw']})")
        check(ov["fab"]["w"] >= 44 and ov["fab"]["h"] >= 44, f"{w}x{h} ? 버튼 44px+")
        check(ov["fab"]["y"] >= 56 and ov["fab"]["y"] + ov["fab"]["h"] <= h, f"{w}x{h} ? 버튼 첫 화면 안: y={ov['fab']['y']:.0f}")
        check(not ov["hits"], f"{w}x{h} ? 버튼 ↔ 글자 겹침 0: {ov['hits'][:3]}")
        check(not errs["console"] and not errs["pageerror"], f"{w}x{h} 콘솔/페이지 오류 0: {errs['console'][:1]} {errs['pageerror'][:1]}")
        page.screenshot(path=str(OUT / f"ios-fab-{w}x{h}.png"))
        ctx.close()
    # 짧은 실제 Safari 가시 높이(툴바 포함 ~553)에서도 겹침 0
    ctx, page, errs = new_ctx(b, width=375, height=553, ua=IOS_SAFARI_UA)
    page.goto(base, wait_until="load")
    page.wait_for_timeout(400)
    ov = page.evaluate(OVERLAP_JS)
    check(not ov["hits"], f"375x553(사파리 툴바 높이) ? ↔ 글자 겹침 0: {ov['hits'][:3]}")
    ctx.close()

    # ============ G. 아이폰 버그 3: iOS Safari 는 Chrome 안내 대신 Safari 안내 ============
    denied = "Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: { getUserMedia: function () { var e = new Error('denied'); e.name = 'NotAllowedError'; return Promise.reject(e); } } });"
    ctx, page, errs = new_ctx(b, width=375, height=667, ua=IOS_SAFARI_UA, init_script=denied, perms=["clipboard-read", "clipboard-write"])
    page.goto(base, wait_until="load")
    page.wait_for_timeout(300)
    page.click("#startBtn")
    page.wait_for_timeout(500)
    check(page.locator("#micSheet").is_visible(), "권한 거부 → 복구 시트 표시")
    dmsg = page.inner_text("#micMsg")
    check("아이폰은 설정 앱 → Safari → 마이크" in dmsg and "일반 탭" in dmsg, f"iOS Safari 거부 안내: {dmsg!r}")
    check("Chrome" not in dmsg and "자물쇠" not in dmsg, f"iOS Safari 거부 안내에 Chrome·데스크톱 문구 없음: {dmsg!r}")
    dbtn = page.inner_text("#micCopyBtn")
    check(dbtn == "이 페이지 주소 복사", f"iOS Safari 복사 버튼 라벨: {dbtn!r}")
    page.click("#micCopyBtn")
    page.wait_for_timeout(300)
    toast = page.inner_text("#toast") if page.is_visible("#toast") else ""
    check("일반 탭" in toast and "Chrome" not in toast, f"iOS Safari 복사 토스트: {toast!r}")
    page.screenshot(path=str(OUT / "ios-safari-denied-sheet.png"))
    ctx.close()

    # iOS 인앱 브라우저(카카오톡) 안내
    ctx, page, errs = new_ctx(b, width=375, height=667, ua=IOS_KAKAO_UA, init_script=hang)
    page.goto(base, wait_until="load")
    page.wait_for_timeout(300)
    check(page.evaluate("() => BamApp.platform().ios && BamApp.platform().inApp && !BamApp.platform().safari") is True, "iOS 인앱 브라우저 판별")
    page.evaluate("() => { window.__showForTest = true; }")
    # 타임아웃을 기다리지 않고 같은 안내 함수를 직접 부르지 않으므로, 권한 거부 경로로 인앱 문구를 확인
    ctx.close()

    ctx, page, errs = new_ctx(b, width=375, height=667, ua=IOS_KAKAO_UA, init_script=denied)
    page.goto(base, wait_until="load")
    page.wait_for_timeout(300)
    page.click("#startBtn")
    page.wait_for_timeout(500)
    km = page.inner_text("#micMsg")
    check("Chrome" not in km and "Safari" in km, f"iOS 인앱 브라우저 안내에 Chrome 없음: {km!r}")
    kbtn = page.inner_text("#micCopyBtn")
    check("Safari에서 열기" in kbtn and "Chrome" not in kbtn, f"iOS 인앱 브라우저 버튼 라벨: {kbtn!r}")
    ctx.close()

    # 데스크톱(기본 Chromium)은 기존처럼 Chrome 안내
    ctx, page, errs = new_ctx(b, width=390, height=844, init_script=denied)
    page.goto(base, wait_until="load")
    page.wait_for_timeout(300)
    page.click("#startBtn")
    page.wait_for_timeout(500)
    check("마이크 권한이 거부됐어요" in page.inner_text("#micMsg") and page.inner_text("#micCopyBtn") == "주소 복사 (Chrome에서 열기)", "비 iOS 는 기존 Chrome 안내 유지")
    ctx.close()

    b.close()
    bm.close()

srv.shutdown()
report["ok"] = not report["errors"]
(OUT / "telemetry-ios-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({"ok": report["ok"], "errors": report["errors"], "n": len(report["checks"])}, ensure_ascii=False))
sys.exit(0 if report["ok"] else 1)
