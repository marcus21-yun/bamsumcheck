#!/usr/bin/env python3
"""배포된 라이브 페이지에서 즉시 동작·복구 시트·원형 링·하단 메뉴를 확인하고 스크린샷을 남긴다."""
import json
import os
import re
import sys
import urllib.request

os.environ["LD_LIBRARY_PATH"] = (
    "/workspace/tools/chs/libs/usr/lib/x86_64-linux-gnu:"
    "/workspace/tools/chs/libs/lib/x86_64-linux-gnu:"
    "/workspace/tools/sysroot/usr/lib/x86_64-linux-gnu:"
    "/workspace/tools/sysroot/lib/x86_64-linux-gnu:"
    + os.environ.get("LD_LIBRARY_PATH", "")
)
from playwright.sync_api import sync_playwright

EXE = os.environ.get("BAM_CHROME")
URL = os.environ.get("BAM_URL", "https://bamsumcheck.diariolabs.com/")
TELEMETRY_BASE = "https://zynrvdbrcwybubgbihsd.supabase.co/rest/v1/bamsum_sessions"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "shots")
FORBIDDEN = ["진단", "처방", "치료", "확진", "판정", "완치", "의료기기", "수면무호흡", "질환", "환자", "스크리닝", "위험군 판별"]

res = {"url": URL, "errors": []}
def check(c, m):
    if not c:
        res["errors"].append(m)
    return bool(c)

# 1) 정적 배포 확인: HTML 에 새 캐시 버전, CSS/JS 200
html = urllib.request.urlopen(URL, timeout=20).read().decode("utf-8", "replace")
res["html_version_b"] = html.count("?v=20270101f")
check("?v=20270101f" in html, "live html ?v=20270101f")
for path in ["css/app.css?v=20270101f", "js/telemetry.js?v=20270101f", "js/app.js?v=20270101f", "js/detector.js?v=20270101f"]:
    try:
        r = urllib.request.urlopen(URL + path, timeout=20)
        check(r.status == 200, f"live 200 {path}")
    except Exception as e:
        check(False, f"live fetch fail {path}: {e}")

with sync_playwright() as p:
    # 2) 홈: 하단 메뉴 3개 + 원형 링 + 시작 라벨
    b = p.chromium.launch(executable_path=EXE, args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    cons, perr, reqs = [], [], []
    pg.on("console", lambda m: cons.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: perr.append(str(e)))
    pg.on("request", lambda r: reqs.append(r.url))
    resp = pg.goto(URL, wait_until="load"); pg.wait_for_timeout(700)
    res["status"] = resp.status if resp else None
    check(res["status"] == 200, "live home 200")
    dock_txt = [pg.inner_text(s).strip() for s in ["#dockStart", "#dockInfo", "#dockSettings"]]
    res["dock"] = dock_txt
    check(dock_txt == ["시작", "정보", "설정"], f"live dock labels: {dock_txt}")
    db = pg.locator("#quickDock").bounding_box()
    check(db and db["y"] + db["height"] <= 845, "live dock in first viewport")
    check(pg.inner_text("#startBtnText") == "시작", "live start label")
    check(pg.locator("#homeRing").is_visible(), "live home ring")
    pg.screenshot(path=OUT + "/live-oneclick-home.png")

    # 3) 시작 탭 → 야간 화면 (fake mic)
    ctx.close()
    b2 = p.chromium.launch(executable_path=EXE, args=["--no-sandbox", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
    ctx2 = b2.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    ctx2.grant_permissions(["microphone"], origin=URL)
    pg2 = ctx2.new_page()
    cons2, perr2, reqs2 = [], [], []
    pg2.on("console", lambda m: cons2.append(m.text) if m.type == "error" else None)
    pg2.on("pageerror", lambda e: perr2.append(str(e)))
    pg2.on("request", lambda r: reqs2.append(r.url))
    pg2.goto(URL, wait_until="load"); pg2.wait_for_timeout(500)
    pg2.click("#startBtn")
    pg2.wait_for_selector("body.is-recording", timeout=6000)
    pg2.wait_for_timeout(700)
    res["bedside"] = {
        "rec": pg2.evaluate("() => BamApp.isRecording()"),
        "stopLabel": pg2.inner_text("#stopBtnLabel"),
        "remain": pg2.inner_text("#bsRemain"),
        "banner": pg2.inner_text("#bsStartBanner") if pg2.is_visible("#bsStartBanner") else "",
    }
    check(res["bedside"]["rec"] is True, "live bedside recording")
    check(res["bedside"]["stopLabel"] == "종료", "live stop label 종료")
    check(res["bedside"]["remain"].startswith("07:5"), f"live countdown remain: {res['bedside']['remain']!r}")
    pg2.screenshot(path=OUT + "/live-click-bedside.png")
    pg2.click("#stopBtn"); pg2.wait_for_timeout(500)
    res["brief"] = pg2.inner_text("#briefText") if pg2.is_visible("#briefBox") else ""
    check("밤숨체크를 종료합니다" in res["brief"] and "원본 음성은 저장하지 않았어요" in res["brief"], "live briefing text")
    res["forbidden"] = {w: (pg2.inner_text("body") + res["brief"]).count(w) for w in FORBIDDEN if (pg2.inner_text("body") + res["brief"]).count(w)}
    check(not res["forbidden"], "live forbidden 0")
    res["external"] = [u for u in reqs2 if not (u.startswith(URL) or u.startswith("data:") or u.startswith(TELEMETRY_BASE))]
    check(not res["external"], "live external requests 0")
    res["console2"] = cons2; res["pageerror2"] = perr2
    check(not cons2 and not perr2, "live mic ctx console 0")
    ctx2.close(); b2.close()

    # 4) 마이크 거부 → 화면 안쪽 복구 시트
    ctx3 = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    pg3 = ctx3.new_page()
    cons3, perr3 = [], []
    pg3.on("console", lambda m: cons3.append(m.text) if m.type == "error" else None)
    pg3.on("pageerror", lambda e: perr3.append(str(e)))
    pg3.goto(URL, wait_until="load"); pg3.wait_for_timeout(500)
    pg3.click("#startBtn"); pg3.wait_for_timeout(900)
    res["sheet"] = {
        "visible": pg3.is_visible("#micSheet"),
        "reason": pg3.get_attribute("#micSheet", "data-reason") if pg3.is_visible("#micSheet") else None,
        "msg": pg3.inner_text("#micMsg") if pg3.is_visible("#micSheet") else "",
        "buttons": [pg3.is_visible(s) for s in ["#micCopyBtn", "#micTestBtn", "#micRetryBtn", "#micCloseBtn"]],
    }
    check(res["sheet"]["visible"], "live mic sheet visible")
    check(all(res["sheet"]["buttons"]), "live mic sheet all 4 buttons")
    box = pg3.locator("#micSheet .mic-sheet-card").bounding_box()
    check(box and box["y"] >= 0 and box["y"] + box["height"] <= 845, "live mic sheet in viewport")
    pg3.screenshot(path=OUT + "/live-click-mic-sheet.png")
    res["console3"] = cons3; res["pageerror3"] = perr3
    check(not cons3 and not perr3, "live sheet ctx console 0")
    ctx3.close(); b.close()

res["ok"] = len(res["errors"]) == 0
open(OUT + "/live-click-report.json", "w", encoding="utf-8").write(json.dumps(res, ensure_ascii=False, indent=1))
print(json.dumps(res, ensure_ascii=False, indent=1))
sys.exit(0 if res["ok"] else 1)
