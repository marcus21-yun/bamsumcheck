#!/usr/bin/env python3
"""밤숨체크 원클릭 시작(?start=1) + PWA manifest + 중앙 잠자기 버튼 검증 (390x844 모바일)"""
import json
import os
import re
import sys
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
FILES = ["index.html", "css/app.css", "js/store.js", "js/detector.js", "js/app.js", "manifest.webmanifest"]

report = {"errors": [], "checks": {}}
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
    bucket = {"console": [], "pageerror": [], "requests": []}
    page.on("console", lambda m: bucket["console"].append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: bucket["pageerror"].append(str(e)))
    page.on("request", lambda r: bucket["requests"].append(r.url))
    return ctx, page, bucket

with sync_playwright() as p:
    # ---- A. 홈 화면 (권한 없음) ----
    b = p.chromium.launch(executable_path=EXE, args=["--no-sandbox"])
    b2 = p.chromium.launch(executable_path=EXE, args=["--no-sandbox", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
    ctx, page, errs = new_ctx(b)
    page.goto(base, wait_until="load"); page.wait_for_timeout(500)
    box = page.locator("#startBtn .sleep-disc").bounding_box()
    btn = page.locator("#startBtn").bounding_box()
    vp = page.viewport_size
    report["home"] = {"disc": box, "btn": btn, "vp": vp,
                      "label": page.inner_text("#startBtn"),
                      "cap": page.inner_text(".stage-cap")}
    check(box and 180 <= box["width"] <= 230 and abs(box["width"] - box["height"]) < 1, "홈 잠자기 원형 버튼 180~230px")
    check(btn and btn["y"] + btn["height"] <= vp["height"], "홈 중앙 버튼 스크롤 없이 첫 화면 안")
    cx = box["x"] + box["width"] / 2
    check(abs(cx - vp["width"] / 2) < 2, "홈 중앙 버튼 가로 중앙")
    check("오늘 밤 체크 시작" in report["home"]["label"], "홈 버튼 라벨(접근성 텍스트)")
    sb = page.locator(".hero.stage").bounding_box()
    check(abs((box["y"] + box["height"] / 2) - (sb["y"] + sb["height"] / 2)) < 2, "홈 버튼 세로 정중앙")
    check(200 <= box["width"] <= 220, f"홈 버튼 200~220px ({box['width']:.0f})")
    chip = page.locator(".session-chip")
    check(chip.is_visible() and "기기 전용" in chip.inner_text() and chip.get_attribute("href") == "#infoSec", "상단 계정 칩: 기기 전용 · 로그인 없음 → #infoSec")
    cb = chip.bounding_box(); bb = page.locator(".topbar .brand").bounding_box()
    check(cb["x"] > bb["x"] + bb["width"] and abs(cb["y"] + cb["height"]/2 - (bb["y"] + bb["height"]/2)) < 3, "상단 좌측 제목 · 우측 칩 한 줄")
    check(page.locator("#stageSub").bounding_box()["y"] > vp["height"], "캡션/안내는 첫 화면 아래(하단 정보 영역)")
    vis_in_stage = page.evaluate("() => Array.from(document.querySelectorAll('.hero.stage > *')).filter(e => e.offsetParent !== null && !e.classList.contains('sr-only') && !e.hidden).map(e => e.id || e.className)")
    check(vis_in_stage == ["startBtn"], f"중앙 영역 눈에 보이는 요소는 버튼 하나만: {vis_in_stage}")
    check(page.locator(".hero.stage .sleep-btn").count() == 1, "홈 첫 화면 버튼 하나만")
    sw = page.evaluate("() => ({dw: document.documentElement.scrollWidth, iw: window.innerWidth})")
    check(sw["dw"] <= sw["iw"], "홈 가로 넘침 0")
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
    txt = page.inner_text("body")
    check(not {w: txt.count(w) for w in FORBIDDEN if txt.count(w)}, "홈 렌더 텍스트 금지어 0")
    ext = [u for u in errs["requests"] if not u.startswith(base) and not u.startswith("data:")]
    check(not ext, f"홈 외부 요청 0 ({ext[:3]})")
    check(not errs["console"] and not errs["pageerror"], f"홈 콘솔 오류 0 {errs['console'][:2]} {errs['pageerror'][:2]}")
    # 있던 기능 회귀: 도와줘/도움말 열림
    page.click("#faqFab"); page.wait_for_timeout(200)
    check(page.evaluate("() => document.getElementById('faqDialog').open") is True, "도와줘 도움말 열림")
    ctx.close()

    # ---- B. /?start=1, 자동 시작이 막힌 경우 (첫 getUserMedia만 NotAllowedError) ----
    init = "(() => { const md = navigator.mediaDevices; if(!md) return; const orig = md.getUserMedia.bind(md); let n=0; md.getUserMedia = (c) => { n++; if(n===1) return Promise.reject(new DOMException('needs gesture','NotAllowedError')); return orig(c); }; })();"
    ctx, page, errs = new_ctx(b2, init_script=init)
    page.goto(base + "?start=1", wait_until="load"); page.wait_for_timeout(1500)
    check(page.locator("#launchPad").is_visible(), "?start=1 자동 시작 막히면 시작 화면 표시")
    check(page.locator("#bedside").is_hidden(), "?start=1 아직 야간 화면 아님")
    st = page.inner_text("#launchStatus")
    check("한 번 더" in st or "눌러" in st, f"시작 화면 상태 안내: {st!r}")
    lbox = page.locator("#launchPad .sleep-disc").bounding_box()
    check(lbox and 180 <= lbox["width"] <= 230, "시작 화면 잠자기 원형 버튼 180~230px")
    check(page.locator("#launchPad .sleep-btn").count() == 1, "시작 화면 버튼 하나만")
    page.screenshot(path=str(OUT / "local-oneclick-start-param.png"))
    # 큰 버튼 한 번 탭 → 야간 화면
    page.click("#launchBtn"); page.wait_for_timeout(900)
    check(page.locator("#bedside").is_visible(), "시작 화면 버튼 한 번으로 야간 측정 화면 진입")
    check(page.evaluate("() => window.BamApp.isRecording()") is True, "측정 시작됨(rec)")
    ctx.close()

    # ---- C. /?start=1, 권한 허용 + 가짜 마이크 → 누르지 않아도 자동 시작 ----
    ctx, page, errs = new_ctx(b2, perms=["microphone"])
    page.goto(base + "?start=1", wait_until="load"); page.wait_for_timeout(1800)
    check(page.locator("#bedside").is_visible(), "?start=1 자동 시작 → 야간 화면 바로")
    check(page.evaluate("() => window.BamApp.isRecording()") is True, "자동 시작 측정 중")
    check(page.locator("#launchPad").is_hidden(), "자동 시작 뒤 시작 화면 숨김")
    ctx.close()

    # ---- D. '나중에 / 일반 화면 보기' → 시작 화면 닫고 일반 홈 ----
    ctx, page, errs = new_ctx(b2, init_script=init)
    page.goto(base + "?start=1", wait_until="load"); page.wait_for_timeout(900)
    page.click("#launchLater"); page.wait_for_timeout(200)
    check(page.locator("#launchPad").is_hidden() and page.locator("#startBtn").is_visible(), "나중에 → 일반 홈")
    check("start=1" not in page.url, "나중에 → 주소에서 start=1 제거")
    ctx.close()

    # ---- E. manifest HTTP 200 + JSON ----
    ctx, page, errs = new_ctx(b)
    page.goto(base + "manifest.webmanifest", wait_until="load")
    body = page.inner_text("body")
    check("밤숨체크" in body and "start_url" in body, "manifest HTTP 200 + 내용")
    ctx.close()
    b.close(); b2.close()

srv.shutdown()
report["ok"] = not report["errors"]
(OUT / "oneclick-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({"ok": report["ok"], "errors": report["errors"], "n": len(report["checks"])}, ensure_ascii=False))
sys.exit(0 if report["ok"] else 1)
