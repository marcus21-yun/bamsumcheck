#!/usr/bin/env python3
"""밤숨체크 원클릭 시작(?start=1) + 중앙 잠자기 버튼 + 하단 고정 메뉴 + 원형 링/점 + 복구 시트 검증 (390x844 모바일)"""
import json
import os
import re
import sys
import time
import threading
import functools
import http.server
import socket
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
EXE = "/workspace/tools/chs/chrome-headless-shell-linux64/chrome-headless-shell"
FORBIDDEN = ["진단", "처방", "치료", "확진", "판정", "완치", "의료기기", "수면무호흡", "질환", "환자", "스크리닝", "위험군 판별"]
FILES = ["index.html", "css/app.css", "js/store.js", "js/telemetry.js", "js/detector.js", "js/app.js", "manifest.webmanifest"]
TELEMETRY_BASE = "https://zynrvdbrcwybubgbihsd.supabase.co/rest/v1/bamsum_sessions"


def unexpected_external(url):
    return not (url.startswith(base) or url.startswith("data:") or url.startswith(TELEMETRY_BASE))

report = {"errors": [], "checks": {}}
def rec_on(page):
    return page.evaluate("() => document.body.classList.contains('is-recording')")
def check(cond, msg):
    report["checks"][msg] = bool(cond)
    if not cond:
        report["errors"].append(msg); print("FAIL:", msg)
    return bool(cond)

class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass

def start_server():
    sock = socket.socket(); sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]; sock.close()
    handler = functools.partial(QuietHandler, directory=str(ROOT))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, port

# ---- static scan ----
for rel in FILES:
    t = (ROOT / rel).read_text(encoding="utf-8")
    hits = {w: t.count(w) for w in FORBIDDEN if t.count(w)}
    check(not hits, f"forbidden 0: {rel}")
    check("MediaRecorder" not in t, f"MediaRecorder 0: {rel}")
    check(not re.search(r"(?:src|href)\s*=\s*[\"']https?://", t), f"external src/href 0: {rel}")
check((ROOT / "CNAME").read_text().strip() == "bamsumcheck.diariolabs.com", "CNAME intact")
check('?v=20270101c' in (ROOT / "index.html").read_text(encoding="utf-8"), "cache-bust ?v=20270101c")
for rel in FILES:
    t = (ROOT / rel).read_text(encoding="utf-8")
    mails = [m for m in re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", t) if m != "example@gmail.com"]
    check(not mails, f"개인 이메일 하드코딩 0: {rel}")

mf = json.loads((ROOT / "manifest.webmanifest").read_text(encoding="utf-8"))
check(mf["start_url"].endswith("?start=1"), "manifest start_url ?start=1")
check(mf["display"] == "standalone" and mf["theme_color"].lower() == "#0b1020", "manifest standalone/dark theme")
check(any(i["sizes"] == "192x192" for i in mf["icons"]) and any(i["sizes"] == "512x512" for i in mf["icons"]), "manifest icons 192/512")
check(any(s["url"].endswith("?start=1") for s in mf.get("shortcuts", [])), "manifest shortcut ?start=1")
for i in mf["icons"]:
    check((ROOT / i["src"]).exists(), f"icon exists {i['src']}")

srv, port = start_server()
base = f"http://127.0.0.1:{port}/"

def new_ctx(b, init_script=None, perms=None):
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    if perms: ctx.grant_permissions(perms, origin=base)
    if init_script: ctx.add_init_script(init_script)
    page = ctx.new_page()
    bucket = {"console": [], "pageerror": [], "requests": [], "telemetry": []}
    page.on("console", lambda m: bucket["console"].append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: bucket["pageerror"].append(str(e)))
    page.on("request", lambda r: bucket["requests"].append(r.url))
    ctx.on("page", lambda p: bucket["console"].append("unexpected page"))

    def _telemetry_stub(route):
        req = route.request
        bucket["telemetry"].append({"url": req.url, "method": req.method, "post": req.post_data, "apikey": req.headers.get("apikey", "")})
        route.fulfill(status=201, content_type="application/json", body="")

    ctx.route("https://zynrvdbrcwybubgbihsd.supabase.co/**", _telemetry_stub)
    return ctx, page, bucket

def in_vp(box, vp, tol=1.0):
    return box and box["y"] >= -tol and box["x"] >= -tol and box["y"] + box["height"] <= vp["height"] + tol and box["x"] + box["width"] <= vp["width"] + tol

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=EXE, args=["--no-sandbox"])
    b2 = p.chromium.launch(executable_path=EXE, args=["--no-sandbox", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
    vp = {"width": 390, "height": 844}

    # ---- A. 홈 화면 (권한 없음) ----
    ctx, page, errs = new_ctx(b, perms=["clipboard-read", "clipboard-write"])
    page.goto(base, wait_until="load"); page.wait_for_timeout(500)
    box = page.locator("#startBtn .sleep-disc").bounding_box()
    btn = page.locator("#startBtn").bounding_box()
    report["home"] = {"disc": box, "btn": btn, "vp": vp,
                      "label": page.inner_text("#startBtn"),
                      "startLabel": page.inner_text("#startBtnText"),
                      "cap": page.inner_text(".stage-cap")}
    check(box and 180 <= box["width"] <= 230 and abs(box["width"] - box["height"]) < 1, "홈 잠자기 원형 버튼 180~230px")
    check(box and 200 <= box["width"] <= 220, f"홈 버튼 200~220px ({box['width']:.0f})")
    check(btn and btn["y"] + btn["height"] <= vp["height"], "홈 중앙 버튼 스크롤 없이 첫 화면 안")
    cx = box["x"] + box["width"] / 2
    check(abs(cx - vp["width"] / 2) < 2, "홈 중앙 버튼 가로 중앙")
    check("오늘 밤 체크 시작" in report["home"]["label"], "홈 버튼 라벨(접근성 텍스트)")
    check(report["home"]["startLabel"] == "시작", f"홈 버튼 시작 문구: {report['home']['startLabel']!r}")
    sb = page.locator(".hero.stage").bounding_box()
    check(abs((box["y"] + box["height"] / 2) - (sb["y"] + sb["height"] / 2)) < 2, "홈 버튼 세로 정중앙")
    check(page.locator("#homeRing").is_visible(), "홈 원형 링 표시")
    check(page.locator("#ringTicks line").count() == 24, "홈 원형 링 눈금 24개")
    check(page.locator("#bsRingDots circle").count() == 0, "홈 idle 점 표시 없음")
    check(page.locator("#homeRingArc").get_attribute("stroke-dashoffset") == "0", "홈 idle 링 꽉 찬 상태")
    chip = page.locator(".session-chip")
    check(chip.is_visible() and "익명 수치만 기록" in chip.inner_text() and chip.get_attribute("href") == "#infoSec", "상단 칩: 음성 녹음·전송 없음 · 익명 수치만 기록 → #infoSec")
    cb = chip.bounding_box(); bb = page.locator(".topbar .brand").bounding_box()
    check(cb["x"] > bb["x"] + bb["width"] and abs(cb["y"] + cb["height"]/2 - (bb["y"] + bb["height"]/2)) < 3, "상단 좌측 제목 · 우측 칩 한 줄")
    check(page.locator("#stageSub").bounding_box()["y"] > vp["height"], "캡션/안내는 첫 화면 아래(하단 정보 영역)")
    vis_in_stage = page.evaluate("() => Array.from(document.querySelectorAll('.hero.stage > *')).filter(e => e.offsetParent !== null && !e.classList.contains('sr-only') && !e.hidden).map(e => e.id || e.className)")
    check(vis_in_stage == ["ring", "scopeBar"], f"중앙 영역 눈에 보이는 요소는 원형+카운터 자리표시 2개(단일 고정 뼈대): {vis_in_stage}")
    check(page.locator(".hero.stage .sleep-btn").count() == 1, "홈 첫 화면 버튼 하나만")
    sw = page.evaluate("() => ({dw: document.documentElement.scrollWidth, iw: window.innerWidth})")
    check(sw["dw"] <= sw["iw"], "홈 가로 넘침 0")

    # 하단 고정 메뉴: 시작 · 정보 · 설정 (3개 동일 폭, 44px+, 첫 화면 안)
    dock = page.locator("#quickDock")
    db = dock.bounding_box()
    report["dock"] = db
    check(dock.is_visible() and db and abs((db["y"] + db["height"]) - vp["height"]) < 1.5, "하단 메뉴 첫 화면 맨 아래에 보임")
    check(db and db["y"] < vp["height"] and db["height"] >= 56, "하단 메뉴 높이/위치")
    dbtns = [page.locator(sel) for sel in ["#dockStart", "#dockInfo", "#dockSettings"]]
    texts = [x.inner_text().strip() for x in dbtns]
    report["dock_texts"] = texts
    check(texts == ["시작", "정보", "설정"], f"하단 메뉴 라벨 정확히 시작·정보·설정: {texts}")
    dbxs = [x.bounding_box() for x in dbtns]
    check(all(x and x["height"] >= 44 for x in dbxs), "하단 메뉴 터치 영역 44px+")
    check(max(x["width"] for x in dbxs) - min(x["width"] for x in dbxs) < 1.5, "하단 메뉴 3개 동일 폭")
    check(all(in_vp(x, vp) for x in dbxs), "하단 메뉴 버튼 모두 첫 화면 안")
    check("is-active" in (dbtns[0].get_attribute("class") or ""), "하단 메뉴 시작 활성 표시")
    fab_box = page.locator("#faqFab").bounding_box()
    check(fab_box and fab_box["width"] >= 44 and fab_box["height"] >= 44 and fab_box["y"] + fab_box["height"] <= db["y"] + 1, "? 도움말 버튼 44px+ 하단 메뉴 위")
    check(page.locator("#installHint").is_visible(), "홈 화면 추가 안내 보임")
    check(page.locator("#installHint").bounding_box()["y"] > vp["height"], "설치 안내는 첫 화면 아래(아래로 스크롤)")
    page.screenshot(path=str(OUT / "local-oneclick-home.png"))

    # 설치 안내 클릭 → 1줄 가이드 / 닫기
    page.click("#installBtn"); page.wait_for_timeout(150)
    check(page.locator("#installGuide").is_visible(), "설치 안내 가이드 펼침(앱 설치 미지원 시)")
    page.click("#installClose"); page.wait_for_timeout(100)
    check(not page.locator("#installHint").is_visible(), "설치 안내 닫힘")
    page.reload(wait_until="load"); page.wait_for_timeout(300)
    check(not page.locator("#installHint").is_visible(), "설치 안내 닫힘 유지(로컬 저장)")

    # 도와줘/도움말 열림
    page.click("#faqFab"); page.wait_for_timeout(200)
    check(page.evaluate("() => document.getElementById('faqDialog').open") is True, "도와줘 도움말 열림")
    page.keyboard.press("Escape"); page.wait_for_timeout(200)

    # 하단 메뉴 이동: 정보 / 설정 / 시작
    page.click("#dockInfo"); page.wait_for_timeout(900)
    itop = page.locator("#infoSec").bounding_box()["y"]
    check(0 <= itop <= 170, f"정보 메뉴 → #infoSec 바로 아래: {itop}")
    check("is-active" in (page.locator("#dockInfo").get_attribute("class") or ""), "정보 메뉴 활성 표시")
    page.click("#dockSettings"); page.wait_for_timeout(900)
    stop = page.locator("#settingsSec").bounding_box()["y"]
    check(0 <= stop <= 170, f"설정 메뉴 → #settingsSec 바로 아래: {stop}")
    check("is-active" in (page.locator("#dockSettings").get_attribute("class") or ""), "설정 메뉴 활성 표시")
    check(page.locator(".target-pill").count() == 4, "권장 수면 시간 6/7/8/9시간 4개")
    check(page.locator('.target-pill[data-hours="8"]').get_attribute("aria-pressed") == "true", "권장 수면 기본 8시간")
    check(page.locator("#voiceBriefToggle").get_attribute("aria-checked") == "true", "종료 음성 브리핑 기본 켜짐")
    check(page.locator("#settingsHelpBtn").is_visible() and page.locator("#settingsTestBtn").is_visible(), "설정 안 도움말·테스트 버튼 보임")
    page.click('.target-pill[data-hours="9"]'); page.wait_for_timeout(200)
    check(page.evaluate("() => localStorage.getItem('bamsum.targetSleepHours')") == "9", "권장 수면 9시간 저장")
    check(page.inner_text("#targetHoursEcho") == "9시간", "권장 수면 9시간 표시")
    page.reload(wait_until="load"); page.wait_for_timeout(300)
    check(page.evaluate("() => BamApp.getTargetHours()") == 9, "권장 수면 새로고침 유지")
    check("9시간" in page.inner_text("#sleepTargetNote"), "정보 안내 권장 수면 9시간 반영")
    page.click("#dockStart"); page.wait_for_timeout(900)
    sy = page.evaluate("() => window.scrollY")
    check(sy < 5, f"시작 메뉴 → 맨 위로: scrollY={sy}")
    check("is-active" in (page.locator("#dockStart").get_attribute("class") or ""), "시작 메뉴 활성 표시")

    txt = page.inner_text("body")
    check(not {w: txt.count(w) for w in FORBIDDEN if txt.count(w)}, "홈 렌더 텍스트 금지어 0")
    ext = [u for u in errs["requests"] if unexpected_external(u)]
    check(not ext, f"홈 예상 밖 외부 요청 0 ({ext[:3]})")
    check(not errs["console"] and not errs["pageerror"], f"홈 콘솔 오류 0 {errs['console'][:2]} {errs['pageerror'][:2]}")
    ctx.close()

    # ---- B. /?start=1, 자동 시작이 막힌 경우 (첫 getUserMedia만 NotAllowedError) ----
    init = "(() => { const md = navigator.mediaDevices; if(!md) return; const orig = md.getUserMedia.bind(md); let n=0; md.getUserMedia = (c) => { n++; if(n===1) return Promise.reject(new DOMException('needs gesture','NotAllowedError')); return orig(c); }; })();"
    ctx, page, errs = new_ctx(b2, init_script=init)
    page.goto(base + "?start=1", wait_until="load"); page.wait_for_timeout(800)
    check(page.locator("#micSheet").is_visible(), "?start=1 자동 시작 막히면 화면 안쪽 복구 시트 표시")
    check(not rec_on(page), "?start=1 아직 야간 화면 아님")
    check(page.locator("#quickDock").is_visible(), "?start=1 첫 화면에 하단 메뉴 존재")
    shbox = page.locator("#micSheet .mic-sheet-card").bounding_box()
    check(in_vp(shbox, vp), "복구 시트가 화면 안쪽(스크롤 아래 아님)")
    st = page.inner_text("#micMsg")
    check("마이크 권한이 거부됐어요" in st, f"복구 시트 사유 문구: {st!r}")
    for sel, label in [("#micCopyBtn", "주소 복사"), ("#micTestBtn", "마이크 없이 야간 화면"), ("#micRetryBtn", "다시 시도"), ("#micCloseBtn", "닫기")]:
        b1 = page.locator(sel).bounding_box()
        check(page.locator(sel).is_visible() and in_vp(b1, vp) and b1["height"] >= 44, f"복구 시트 버튼 {label} 화면 안 + 44px+")
    page.screenshot(path=str(OUT / "local-oneclick-start-param.png"))
    page.click("#micRetryBtn"); page.wait_for_timeout(1000)
    check(rec_on(page), "복구 시트 '다시 시도' → 야간 측정 화면 진입")
    check(page.evaluate("() => window.BamApp.isRecording()") is True, "측정 시작됨(rec)")
    check(page.locator("#micSheet").is_hidden(), "성공 후 복구 시트 숨김")
    ctx.close()

    # ---- C. /?start=1, 권한 허용 + 가짜 마이크 → 누르지 않아도 자동 시작 ----
    ctx, page, errs = new_ctx(b2, perms=["microphone"])
    page.goto(base + "?start=1", wait_until="load"); page.wait_for_timeout(1800)
    check(rec_on(page), "?start=1 자동 시작 → 야간 화면 바로")
    check(page.evaluate("() => window.BamApp.isRecording()") is True, "자동 시작 측정 중")
    check(page.locator("#micSheet").is_hidden(), "자동 시작 뒤 복구 시트 숨김")
    ctx.close()

    # ---- D. 권한 거부 → 복구 시트 → 테스트 모드 (마이크 없이 야간 화면, 소리 측정 없음) ----
    ctx, page, errs = new_ctx(b, init_script="""
      Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: {
        getUserMedia: function () { var e = new Error('denied'); e.name = 'NotAllowedError'; return Promise.reject(e); }
      }});
    """)
    page.goto(base, wait_until="load"); page.wait_for_timeout(300)
    page.click("#startBtn"); page.wait_for_timeout(400)
    check(page.locator("#micSheet").is_visible(), "권한 거부 → 복구 시트 즉시 표시")
    check(page.locator("#micFallbackRow").is_visible(), "권한 거부 대체 버튼 표시")
    page.click("#micTestBtn"); page.wait_for_timeout(600)
    check(rec_on(page) and page.evaluate("() => BamApp.isRecording()") is True, "테스트 모드 → 야간 화면 열림")
    check("화면 테스트" in page.inner_text("#bsBrandText"), "테스트 모드 상단 배지")
    check("마이크 없음" in page.inner_text("#bsZero"), "테스트 모드 원본 음성 배지 대신 정직 표시")
    check(page.inner_text("#bsCough") == "—" and page.inner_text("#bsLoud") == "—", "테스트 모드 가짜 횟수 없음(—)")
    rem0 = page.inner_text("#bsRemain")
    check(rem0.startswith("07:5"), f"테스트 모드 남은 권장 수면 표시: {rem0}")
    page.wait_for_timeout(1500)
    rem1 = page.inner_text("#bsRemain")
    check(rem1 < rem0, f"테스트 모드 권장 수면 링 줄어듦: {rem0} → {rem1}")
    page.click("#stopBtn"); page.wait_for_timeout(600)
    check(not rec_on(page), "테스트 모드 종료 → 야간 화면 닫힘")
    check(page.locator("#briefBox").is_visible() and in_vp(page.locator("#briefBox").bounding_box(), vp), "종료 브리핑 상자 화면 안 표시")
    btxt = page.inner_text("#briefText")
    check("밤숨체크를 종료합니다" in btxt and "화면 테스트" in btxt and "원본 음성은 저장하지 않았어요" in btxt, f"테스트 모드 브리핑 문구: {btxt!r}")
    check("기침 유사" not in btxt, "테스트 모드 브리핑은 가짜 횟수 없음")
    check(page.locator("#briefReplayBtn").is_visible() and page.locator("#briefCloseBtn").is_visible(), "브리핑 다시 듣기·닫기 버튼")
    st3 = page.evaluate("() => JSON.parse(localStorage.getItem('bamsum.web.v1'))")
    sess = st3["night_sessions"][-1]
    check(sess["mode"] == "MANUAL" and sess["status"] == "COMPLETED" and sess["interruptReason"] == "MANUAL_TEST", "테스트 모드 세션 mode MANUAL 저장")
    check(not [x for x in st3["event_buckets_10m"] if x["sessionId"] == sess["id"]], "테스트 모드 소리 버킷 0")
    page.click("#briefCloseBtn"); page.wait_for_timeout(150)
    check(page.locator("#briefBox").is_hidden(), "브리핑 닫기")
    page.click("#dockSettings"); page.wait_for_timeout(800)
    page.click("#settingsTestBtn"); page.wait_for_timeout(400)
    check(rec_on(page), "설정 탭 테스트 모드 버튼도 동작")
    page.click("#stopBtn"); page.wait_for_timeout(400)
    page.click("#briefCloseBtn")
    ext = [u for u in errs["requests"] if unexpected_external(u)]
    check(not errs["console"] and not errs["pageerror"], f"테스트 모드 콘솔 오류 0 {errs['console'][:2]} {errs['pageerror'][:2]}")
    check(not ext, "테스트 모드 예상 밖 외부 요청 0")
    check(not errs["telemetry"], f"테스트 모드(마이크 없음)는 익명 수치도 보내지 않음: {errs['telemetry'][:1]}")
    ctx.close()

    # ---- E. getUserMedia 멈춤(hang) → 25초 워치독 → 복구 시트 + 주소 복사 ----
    ctx, page, errs = new_ctx(b, init_script="navigator.mediaDevices && (navigator.mediaDevices.getUserMedia = () => new Promise(() => {}));", perms=["clipboard-read", "clipboard-write"])
    page.goto(base, wait_until="load"); page.wait_for_timeout(300)
    t0 = time.time()
    page.click("#startBtn"); page.wait_for_timeout(180)
    check("is-starting" in (page.locator("#startBtn").get_attribute("class") or ""), "탭 즉시 .is-starting 상태")
    hint_text = page.inner_text("#stageHint")
    check(page.locator("#stageHint").is_visible() and any(k in hint_text for k in ("[허용]", "밤숨체크 시작합니다", "차단")), f"탭 즉시 권한 대기 안내 표시: {hint_text!r}")
    check(page.locator("#micSheet").is_hidden(), "권한 팝업을 기다리는 동안에는 실패 시트가 먼저 뜨지 않음(4초 시점)")
    page.wait_for_timeout(4000)
    check(page.locator("#micSheet").is_hidden(), "4초가 지나도 실패 시트 미표시(권한 대기)")
    page.wait_for_selector("#micSheet:not([hidden])", timeout=23000)
    elapsed = time.time() - t0
    check(23.5 <= elapsed <= 27.0, f"워치독 ~25초 후 복구 시트({elapsed:.2f}s)")
    check(page.get_attribute("#micSheet", "data-reason") == "timeout", "복구 시트 사유 timeout")
    msg = page.inner_text("#micMsg")
    check("인앱 브라우저나 권한 설정 때문에 마이크가 막혔어요" in msg and "25초" in msg, f"타임아웃 사유 문구: {msg!r}")
    check("is-starting" not in (page.locator("#startBtn").get_attribute("class") or ""), "타임아웃 후 시작 버튼 상태 해제")
    check(page.locator("#startBtn").is_enabled(), "타임아웃 후 시작 버튼 다시 누를 수 있음")
    page.wait_for_timeout(450)  # 슬라이드 애니메이션 종료 후 좌표 확인
    check(in_vp(page.locator("#micSheet .mic-sheet-card").bounding_box(), vp), "타임아웃 복구 시트 화면 안")
    page.screenshot(path=str(OUT / "local-click-mic-sheet.png"))
    page.click("#micCopyBtn"); page.wait_for_timeout(250)
    try:
        clip = page.evaluate("() => navigator.clipboard.readText()")
    except Exception as e:
        clip = "ERR:" + str(e)[:80]
    check(clip == "https://bamsumcheck.diariolabs.com/?start=1", f"주소 복사 버튼 클립보드: {clip!r}")
    page.click("#micCloseBtn"); page.wait_for_timeout(150)
    check(page.locator("#micSheet").is_hidden() and page.locator("#startBtn").is_visible(), "복구 시트 닫기 → 홈")
    check(not errs["console"] and not errs["pageerror"], f"워치독 콘솔 오류 0 {errs['console'][:2]} {errs['pageerror'][:2]}")
    ctx.close()

    # ---- F. 가짜 마이크: 즉시 피드백 → 야간 화면 → 원형 링 카운트다운 → 종료 브리핑 ----
    slow = "(() => { const md = navigator.mediaDevices; if(!md) return; const orig = md.getUserMedia.bind(md); md.getUserMedia = (c) => new Promise((res, rej) => setTimeout(() => orig(c).then(res, rej), 350)); })();"
    ctx, page, errs = new_ctx(b2, init_script=slow, perms=["microphone"])
    page.goto(base, wait_until="load"); page.wait_for_timeout(300)
    page.click("#startBtn"); page.wait_for_timeout(120)
    check("is-starting" in (page.locator("#startBtn").get_attribute("class") or ""), "마이크 시작 중 즉시 .is-starting 애니메이션")
    check(page.locator("#stageHint").is_visible() and ("밤숨체크 시작합니다" in page.inner_text("#stageHint") or "[허용]" in page.inner_text("#stageHint")), "마이크 시작 중 즉시 안내 문구")
    page.wait_for_selector("body.is-recording", timeout=6000)
    page.wait_for_timeout(300)
    check(page.locator("#bsStartBanner").is_visible() and page.inner_text("#bsStartBanner") == "밤숨체크 시작합니다", "야간 화면 상단 '밤숨체크 시작합니다' 안내")
    check(page.locator("#toast").is_visible() and "밤숨체크 시작합니다" in page.inner_text("#toast"), "시작 토스트 표시")
    check(page.inner_text("#stopBtnLabel") == "종료", "야간 화면 원형 버튼 라벨 '종료'")
    check(page.inner_text("#bsTargetLabel") == "권장 수면 8시간", "기본 권장 수면 8시간 표시")
    check(page.locator(".scope-count").count() == 2 and page.locator(".scope-count.cough .sc-dot").count() == 1 and page.locator(".scope-count.loud .sc-dot").count() == 1, "측정 중 카운터 2칸(기침 유사 노랑 · 큰 소리 분홍)")
    remA = page.inner_text("#bsRemain")
    check(remA.startswith("07:5"), f"카운트다운 시작 표시: {remA}")
    dashA = page.evaluate("() => document.getElementById('homeRingArc').style.strokeDashoffset")
    page.wait_for_timeout(1800)
    remB = page.inner_text("#bsRemain")
    dashB = page.evaluate("() => document.getElementById('homeRingArc').style.strokeDashoffset")
    check(remB < remA, f"권장 수면 링 실시간 카운트다운: {remA} → {remB}")
    check(dashB != dashA and float(dashB) > 0, f"SVG 링 stroke-dashoffset 감소: {dashA} → {dashB}")
    page.screenshot(path=str(OUT / "local-click-bedside.png"))
    page.click("#stopBtn"); page.wait_for_timeout(500)
    check(not rec_on(page), "종료 버튼 → 야간 화면 닫힘")
    check(not page.evaluate("() => BamApp.isRecording()"), "종료 후 측정 중지")
    check(page.locator("#briefBox").is_visible() and in_vp(page.locator("#briefBox").bounding_box(), vp), "종료 브리핑 상자 화면 안")
    bt = page.inner_text("#briefText")
    check("밤숨체크를 종료합니다" in bt and "기침 유사" in bt and "큰 소리" in bt and "원본 음성은 저장하지 않았어요" in bt, f"종료 브리핑 문구: {bt!r}")
    check(not {w: bt.count(w) for w in FORBIDDEN if bt.count(w)}, "브리핑 금지어 0")
    check(page.locator("#briefReplayBtn").is_visible() and page.locator("#briefCloseBtn").is_visible(), "브리핑 다시 듣기·닫기 버튼")
    page.click("#briefReplayBtn"); page.wait_for_timeout(150)
    page.click("#briefCloseBtn"); page.wait_for_timeout(150)
    check(page.locator("#briefBox").is_hidden(), "브리핑 닫기")
    lbl = page.evaluate("() => ({start: document.getElementById('startBtnText').textContent, stop: document.getElementById('stopBtnLabel').textContent})")
    check(lbl["start"] == "시작" and lbl["stop"] == "종료", f"시작/종료 라벨 기본값: {lbl}")
    st4 = page.evaluate("() => JSON.parse(localStorage.getItem('bamsum.web.v1'))")
    s4 = st4["night_sessions"][-1]
    check(s4["status"] == "COMPLETED" and s4["interruptReason"] == "USER_STOP" and s4["mode"] == "MIC", "마이크 세션 정상 종료 저장")
    check(not errs["console"] and not errs["pageerror"], f"마이크 모드 콘솔 오류 0 {errs['console'][:2]} {errs['pageerror'][:2]}")
    ctx.close()

    # ---- G. 실시간 소리 감지 점 (합성 파형 → 링 위 점) + 중단 시각 알림 ----
    synth = """
    (() => {
      const orig = AnalyserNode.prototype.getFloatTimeDomainData;
      let t0 = null;
      AnalyserNode.prototype.getFloatTimeDomainData = function (buf) {
        if (t0 === null) t0 = performance.now();
        const t = performance.now() - t0;
        for (let i = 0; i < buf.length; i++) {
          let v = ((i % 2) ? 1 : -1) * 0.0006;           /* 조용한 배경 (보정) */
          if (t >= 6400 && t < 7700) v = 0.4;             /* 큰 소리 1.3초 */
          else if (t >= 8200 && t < 8500) v = ((i % 2) ? 1 : -1) * 0.5; /* 기침 유사 0.3초 */
          buf[i] = v;
        }
      };
      const md = navigator.mediaDevices;
      if (md) {
        const og = md.getUserMedia.bind(md);
        md.getUserMedia = (c) => og(c).then((stream) => { window.__bamTracks = stream.getAudioTracks(); return stream; });
      }
    })();
    """
    ctx, page, errs = new_ctx(b2, init_script=synth, perms=["microphone"])
    page.goto(base, wait_until="load"); page.wait_for_timeout(300)
    page.click("#startBtn"); page.wait_for_selector("body.is-recording", timeout=6000)
    try:
        page.wait_for_function("() => BamApp.getRingMarkers().length >= 2", timeout=16000)
    except Exception:
        pass
    markers = page.evaluate("() => BamApp.getRingMarkers()")
    kinds = sorted(set(m.get("kind") for m in markers))
    dots = page.locator("#bsRingDots circle").count()
    report["ring_markers"] = {"markers": markers[:5], "dots": dots}
    check("coughLike" in kinds and "loudBurst" in kinds, f"실시간 소리 감지 점 2종 기록: {kinds}")
    check(dots >= 2, f"SVG 링 위 점 렌더: {dots}개")
    check(page.locator("#bsRingDots circle.cough").count() >= 1 and page.locator("#bsRingDots circle.loud").count() >= 1, "기침 유사(노랑)·큰 소리(분홍) 점 클래스")
    pos = page.evaluate("""() => Array.from(document.querySelectorAll('#bsRingDots circle')).map(c => { const x = +c.getAttribute('cx'), y = +c.getAttribute('cy'); return Math.round(Math.hypot(x - 84, y - 84)); })""")
    check(len(pos) >= 2 and all(71 <= r <= 73 for r in pos), f"점들이 원형 링 둘레(반지름 72)에 위치: {pos}")
    page.screenshot(path=str(OUT / "local-ring-dots.png"))
    # 중단 시각 처리: 트랙 ended 이벤트 → 시각·사유 저장 + 화면 안 알림 카드 + 다시 시작 버튼
    page.evaluate("() => { (window.__bamTracks || []).forEach(t => t.dispatchEvent(new Event('ended'))); }")
    page.wait_for_timeout(400)
    check(page.locator("#bsAlert").is_visible() and in_vp(page.locator("#bsAlert").bounding_box(), vp), "트랙 끊김 → 화면 안 중단 알림 카드")
    alert_txt = page.inner_text("#bsAlertMsg")
    check(re.search(r"\d{2}:\d{2}:\d{2}에 측정이 멈췄어요 \(사유: 마이크 연결 끊김\)", alert_txt) is not None, f"중단 시각·사유 문구: {alert_txt!r}")
    check(page.locator("#bsRestartBtn").is_visible() and page.inner_text("#bsRestartBtn") == "다시 시작", "중단 카드 다시 시작 버튼")
    check(not page.evaluate("() => BamApp.isRecording()"), "트랙 끊김 후 측정 중지")
    st5 = page.evaluate("() => JSON.parse(localStorage.getItem('bamsum.web.v1'))")
    s5 = st5["night_sessions"][-1]
    check(s5["status"] == "INTERRUPTED" and s5["interruptReason"] == "MIC_ENDED" and isinstance(s5.get("interruptedAt"), (int, float)), "중단 상태·시각·사유 로컬 저장")
    beta = page.evaluate("() => BamApp.buildBetaText()")
    check("멈춤 시각:" in beta and "사유: 마이크 연결 끊김" in beta, f"베타 요약에 멈춤 시각·사유 포함: {beta[:220]!r}")
    # 종료 버튼 → 중단 세션 브리핑 (시각·사유 포함)
    page.click("#stopBtn"); page.wait_for_timeout(400)
    check(not rec_on(page), "중단 뒤 종료 버튼 → 야간 화면 닫힘")
    btxt2 = page.inner_text("#briefText")
    check("에 측정이 멈췄어요 (사유: 마이크 연결 끊김)" in btxt2 and "밤숨체크를 종료합니다" in btxt2, f"중단 세션 종료 브리핑에 시각·사유 포함: {btxt2!r}")
    page.click("#briefCloseBtn")
    check(not errs["console"] and not errs["pageerror"], f"중단 처리 콘솔 오류 0 {errs['console'][:2]} {errs['pageerror'][:2]}")
    ctx.close()

    # ---- H. 새로고침으로 끊긴 RECORDING 복구 → 첫 화면 알림 카드 + 다시 시작 ----------------
    ctx, page, errs = new_ctx(b2, perms=["microphone"])
    page.goto(base, wait_until="load"); page.wait_for_timeout(300)
    page.click("#startBtn"); page.wait_for_selector("body.is-recording", timeout=6000)
    page.wait_for_timeout(1200)
    page.reload(wait_until="load"); page.wait_for_timeout(500)
    check(page.locator("#recoverAlert").is_visible() and in_vp(page.locator("#recoverAlert").bounding_box(), vp), "재열기 복구 알림 카드 화면 안 표시")
    rtxt = page.inner_text("#recoverAlertMsg")
    check(re.search(r"\d{2}:\d{2}:\d{2}에 측정이 멈췄어요 \(사유: 화면 잠금·종료\)", rtxt) is not None, f"재열기 중단 시각·사유 문구: {rtxt!r}")
    check(page.locator("#recoverRestartBtn").is_visible() and page.inner_text("#recoverRestartBtn") == "다시 시작", "복구 알림 다시 시작 버튼")
    st6 = page.evaluate("() => JSON.parse(localStorage.getItem('bamsum.web.v1'))")
    s6 = [x for x in st6["night_sessions"] if x["status"] == "INTERRUPTED"][-1]
    check(s6["interruptReason"] == "PAGE_CLOSED" and isinstance(s6.get("interruptedAt"), (int, float)), "복구 세션 interruptedAt 저장")
    page.click("#recoverRestartBtn"); page.wait_for_timeout(1200)
    check(rec_on(page) and page.evaluate("() => BamApp.isRecording()") is True, "복구 알림 다시 시작 → 새 세션 시작")
    ctx.close()

    # ---- I. 왼쪽 배터리 바 · 초저조도 디밍 · 종료 요약 메일 ----
    bat_init = """
      Object.defineProperty(navigator, 'getBattery', { configurable: true, value: function () {
        return Promise.resolve({ level: 0.84, charging: false, addEventListener: function(){}, onlevelchange: null, onchargingchange: null });
      }});
    """
    ctx, page, errs = new_ctx(b2, init_script=bat_init)
    page.goto(base, wait_until="load"); page.wait_for_timeout(700)
    check(page.locator("#emailHintBtn").is_visible() and "아침 요약 메일" in page.inner_text("#emailHintBtn"), "홈 첫 화면 1줄 안내: 아침 요약 메일 받기(선택)")
    check(page.evaluate("() => localStorage.getItem('bamsum.summaryConsent')") is None, "동의 없이 자동 발송 없음")
    g = page.evaluate("""() => {
      const g = document.getElementById('batteryGauge'), r = g.getBoundingClientRect();
      const t = document.querySelector('.batt-track').getBoundingClientRect();
      const d = document.querySelector('#startBtn .sleep-disc').getBoundingClientRect();
      return { left: r.left, right: r.right, tw: t.width, th: t.height, text: g.innerText, fill: document.getElementById('battFill').style.height, discX: d.x };
    }""")
    report["battery_home"] = g
    check(g["th"] >= g["tw"] * 4 and g["left"] < 30, "배터리 바 왼쪽 세로형")
    check("잔량 84%" in g["text"] and "예상 -28%" in g["text"] and "추정치" in g["text"] and g["fill"] == "84%", f"배터리 잔량/예상/추정치: {g['text']!r}")
    check(g["right"] <= g["discX"], "홈 중앙 잠자기 아이콘과 겹침 없음")
    page.click("#dockSettings"); page.wait_for_timeout(800)
    check(page.get_attribute("#dimModeToggle", "aria-checked") == "true" and page.inner_text("#dimModeToggle").strip() == "켜짐", "설정: 야간 초저조도 기본 켜짐")
    check([p.strip() for p in page.locator(".dim-pill").all_inner_texts()] == ["최저", "어둡게", "보통"], "설정: 초저조도 최저/어둡게/보통")
    check(page.get_attribute('.dim-pill[data-dimlevel="최저"]', "aria-pressed") == "true", "설정: 초저조도 기본 최저")
    check(page.input_value("#summaryEmail") == "" and page.get_attribute("#summaryEmail", "type") == "email", "설정: 아침 요약 이메일 기본 비어 있음")
    wh0 = page.evaluate("() => ({ v: document.getElementById('summaryWebhook').value, t: document.getElementById('summaryWebhook').type, c: document.getElementById('summaryConsent').checked, ct: document.getElementById('summaryConsent').type })")
    check(wh0["v"] == "" and wh0["t"] == "url", "설정: 고급 웹훅 URL 기본 비어 있음")
    check(wh0["ct"] == "checkbox" and wh0["c"] is False, "설정: 명시 동의 체크박스 기본 꺼짐")
    page.fill("#summaryEmail", "night-test@example.org"); page.wait_for_timeout(150)
    check(page.evaluate("() => localStorage.getItem('bamsum.summaryEmail')") == "night-test@example.org", "이메일 localStorage 저장")
    check(page.evaluate("() => localStorage.getItem('bamsum.summaryConsent')") is None, "이메일만 입력: 동의 없음(자동 발송 안 함)")
    page.click('.dim-pill[data-dimlevel="어둡게"]'); page.wait_for_timeout(150)
    check(page.evaluate("() => localStorage.getItem('bamsum.dimLevel')") == "어둡게", "초저조도 강도 저장")
    page.click('.dim-pill[data-dimlevel="최저"]'); page.wait_for_timeout(150)
    page.click("#dockStart"); page.wait_for_timeout(800)
    page.click("#startBtn"); page.wait_for_selector("body.is-recording", timeout=6000)
    page.wait_for_timeout(1200)
    bd = page.evaluate("""() => {
      const bd = document.body;
      const ring = document.getElementById('ring').getBoundingClientRect();
      const g = document.getElementById('batteryGauge').getBoundingClientRect();
      return { cls: bd.className, bg: getComputedStyle(bd).backgroundColor, op: parseFloat(getComputedStyle(document.getElementById('dimOverlay')).opacity),
               ind: document.getElementById('dimIndicator').innerText, indHidden: document.getElementById('dimIndicator').hidden,
               overlap: !(g.right <= ring.x || ring.right <= g.left || g.bottom <= ring.y || ring.bottom <= g.top), ringX: ring.x, gRight: g.right };
    }""")
    report["bedside_dim"] = bd
    check("dim-active" in bd["cls"] and bd["bg"] == "rgb(0, 0, 0)", f"초저조도 시작 → OLED #000: {bd['bg']}")
    check(abs(bd["op"] - 0.65) < 0.03, f"최저 오버레이 0.65: {bd['op']}")
    check((not bd["indHidden"]) and "초저조도 켜짐" in bd["ind"], "초저조도 표시 문구")
    check(not bd["overlap"], f"배터리 바 ↔ 원형 링 겹침 0: right={bd['gRight']} ringX={bd['ringX']}")
    page.screenshot(path=str(OUT / "local-battery-dim-bedside.png"))
    page.mouse.click(195, 705); page.wait_for_timeout(1000)
    check(page.evaluate("() => document.body.classList.contains('dim-lifted') && parseFloat(getComputedStyle(document.getElementById('dimOverlay')).opacity) < 0.05"), "화면 탭 → 잠깐 밝게")
    page.click("#stopBtn"); page.wait_for_timeout(700)
    check(not rec_on(page) and page.locator("#briefBox").is_visible(), "딤 상태 종료 첫 탭으로 바로 종료 · 브리핑")
    bm = page.evaluate("""() => { const a = document.getElementById('briefMailBtn'); return { text: a.innerText.trim(), href: a.getAttribute('href') }; }""")
    report["brief_mail"] = {"text": bm["text"], "href_head": bm["href"][:60]}
    check("📧 요약 메일 보내기" in bm["text"], "종료 브리핑 요약 메일 버튼")
    check(bm["href"].startswith("mailto:night-test%40example.org?") and "body=" in bm["href"] and "subject=" in bm["href"], f"mailto href 인코딩: {bm['href'][:60]!r}")
    import urllib.parse as _up
    _body = _up.unquote(bm["href"].split("body=", 1)[1]) if "body=" in bm["href"] else ""
    report["brief_mail"]["body_head"] = _body[:120]
    check("밤숨체크 베타 테스트 요약" in _body and "원본 음성 저장 0 B · 음성 전송 없음 · 익명 수치만 기록" in _body, "mailto 본문에 요약 포함(디코딩 확인)")
    ext = [u for u in errs["requests"] if unexpected_external(u)]
    check(not ext, f"웹훅 비어 있으면 예상 밖 외부 요청 0: {ext[:2]}")
    check(any(json.loads(t["post"]).get("event_type") == "start" for t in errs["telemetry"] if t["post"]) and any(json.loads(t["post"]).get("event_type") == "stop" for t in errs["telemetry"] if t["post"]), "실제 마이크 측정 → 익명 start/stop 기록(stub)")
    check(not errs["console"] and not errs["pageerror"], f"배터리·딤·메일 콘솔 오류 0 {errs['console'][:2]} {errs['pageerror'][:2]}")
    ctx.close()
    b.close(); b2.close()

srv.shutdown()
report["ok"] = not report["errors"]
(OUT / "oneclick-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({"ok": report["ok"], "errors": report["errors"], "n": len(report["checks"])}, ensure_ascii=False))
sys.exit(0 if report["ok"] else 1)
