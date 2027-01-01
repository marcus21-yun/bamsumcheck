#!/usr/bin/env python3
"""배포된 라이브 페이지에서 왼쪽 배터리 바 · 초저조도 디밍 · 종료 요약 메일(설정/브리핑)을 확인하고 스크린샷을 남긴다."""
import json
import os
import sys
import urllib.parse
import urllib.request

os.environ["LD_LIBRARY_PATH"] = (
    "/workspace/tools/chs/libs/usr/lib/x86_64-linux-gnu:"
    "/workspace/tools/chs/libs/lib/x86_64-linux-gnu:"
    "/workspace/tools/sysroot/usr/lib/x86_64-linux-gnu:"
    "/workspace/tools/sysroot/lib/x86_64-linux-gnu:"
    + os.environ.get("LD_LIBRARY_PATH", "")
)
from playwright.sync_api import sync_playwright

EXE = "/workspace/tools/chs/chrome-headless-shell-linux64/chrome-headless-shell"
URL = os.environ.get("BAM_URL", "https://bamsumcheck.diariolabs.com/")
OUT = os.environ.get("BAM_OUT", "/workspace/work/bamsumcheck-web-v2/shots")
FORBIDDEN = ["진단", "처방", "치료", "확진", "판정", "완치", "의료기기", "수면무호흡", "질환", "환자", "스크리닝", "위험군 판별"]
VER = "20270101a"
TELEMETRY_BASE = "https://zynrvdbrcwybubgbihsd.supabase.co/rest/v1/bamsum_sessions"

res = {"url": URL, "errors": []}
def check(c, m):
    if not c:
        res["errors"].append(m)
    return bool(c)

# 1) 정적 배포 확인: HTML에 새 캐시 버전, CSS/JS 200
html = urllib.request.urlopen(URL, timeout=20).read().decode("utf-8", "replace")
res["html_version"] = html.count("?v=" + VER)
check("?v=" + VER in html, f"live html ?v={VER}")
for path in [f"css/app.css?v={VER}", f"js/telemetry.js?v={VER}", f"js/app.js?v={VER}", f"js/detector.js?v={VER}", f"js/store.js?v={VER}"]:
    try:
        r = urllib.request.urlopen(URL + path, timeout=20)
        check(r.status == 200, f"live 200 {path}")
    except Exception as e:
        check(False, f"live fetch fail {path}: {e}")

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=EXE, args=["--no-sandbox"])
    bm = p.chromium.launch(executable_path=EXE, args=["--no-sandbox", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])

    # 2) 설정 화면: 초저조도 토글·강도 · 요약 이메일 · 웹훅 입력칸 → live-dim-settings.png
    ctxS = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    pgS = ctxS.new_page()
    consS, perrS = [], []
    pgS.on("console", lambda m: consS.append(m.text) if m.type == "error" else None)
    pgS.on("pageerror", lambda e: perrS.append(str(e)))
    pgS.goto(URL, wait_until="load")
    pgS.wait_for_timeout(700)
    pgS.click("#dockSettings")
    pgS.wait_for_timeout(1000)
    res["settings"] = pgS.evaluate("""() => ({
      toggle: document.getElementById('dimModeToggle').getAttribute('aria-checked'),
      pills: Array.from(document.querySelectorAll('.dim-pill')).map(p => p.innerText.trim()),
      pressed: Array.from(document.querySelectorAll('.dim-pill')).filter(p => p.getAttribute('aria-pressed') === 'true').map(p => p.innerText.trim()),
      emailVal: document.getElementById('summaryEmail').value, emailType: document.getElementById('summaryEmail').type,
      whVal: document.getElementById('summaryWebhook').value, whType: document.getElementById('summaryWebhook').type
    })""")
    st = res["settings"]
    check(st["toggle"] == "true" and st["pills"] == ["최저", "어둡게", "보통"] and st["pressed"] == ["최저"], f"live 설정 초저조도 기본값: {st}")
    check(st["emailType"] == "email" and st["emailVal"] == "" and st["whType"] == "url" and st["whVal"] == "", f"live 이메일·웹훅 입력칸 기본 비어 있음: {st}")
    pgS.evaluate("() => document.getElementById('dimLevelRow').scrollIntoView({block: 'center'})")
    pgS.wait_for_timeout(500)
    pgS.screenshot(path=OUT + "/live-dim-settings.png")
    check(not consS and not perrS, f"live 설정 콘솔 오류 0 {consS[:2]} {perrS[:2]}")
    ctxS.close()

    # 3) 가짜 마이크 + 배터리 84% mock → 시작 → 초저조도 야간 화면 → live-battery-dim-bedside.png → 종료 → 요약 메일 버튼
    bat_init = """
      Object.defineProperty(navigator, 'getBattery', { configurable: true, value: function () {
        return Promise.resolve({ level: 0.84, charging: false, addEventListener: function(){}, onlevelchange: null, onchargingchange: null });
      }});
    """
    ctx = bm.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    ctx.add_init_script(bat_init)
    pg = ctx.new_page()
    cons, perr, reqs = [], [], []
    pg.on("console", lambda m: cons.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: perr.append(str(e)))
    pg.on("request", lambda r: reqs.append(r.url))
    pg.goto(URL, wait_until="load")
    pg.wait_for_timeout(700)
    res["home_gauge"] = pg.evaluate("""() => { const g = document.getElementById('batteryGauge'); const r = g.getBoundingClientRect(); const d = document.querySelector('#startBtn .sleep-disc').getBoundingClientRect(); return { left: r.left, right: r.right, text: g.innerText, fill: document.getElementById('battFill').style.height, discX: d.x }; }""")
    hg = res["home_gauge"]
    check(hg["left"] < 30 and "잔량 84%" in hg["text"] and "예상 -28%" in hg["text"] and "추정치" in hg["text"], f"live 홈 배터리 바: {hg}")
    check(hg["right"] <= hg["discX"], "live 홈 중앙 아이콘과 배터리 바 겹침 없음")

    # 설정에서 받을 이메일을 입력하고 시작 (mailto가 저장 이메일로 채워지는지 라이브에서 확인)
    pg.click("#dockSettings")
    pg.wait_for_timeout(900)
    pg.fill("#summaryEmail", "night-test@example.org")
    pg.wait_for_timeout(200)
    check(pg.evaluate("() => localStorage.getItem('bamsum.summaryEmail')") == "night-test@example.org", "live 이메일 localStorage 저장")
    pg.click("#dockStart")
    pg.wait_for_timeout(900)
    pg.click("#startBtn")
    pg.wait_for_selector("body.is-recording", timeout=8000)
    pg.wait_for_timeout(1300)
    res["bedside"] = pg.evaluate("""() => {
      const bd = document.body;
      const ring = document.getElementById('ring').getBoundingClientRect();
      const g = document.getElementById('batteryGauge').getBoundingClientRect();
      return { cls: bd.className, bg: getComputedStyle(bd).backgroundColor, op: parseFloat(getComputedStyle(document.getElementById('dimOverlay')).opacity),
               gaugeText: document.getElementById('batteryGauge').innerText, ind: document.getElementById('dimIndicator').innerText,
               overlap: !(g.right <= ring.x || ring.right <= g.left || g.bottom <= ring.y || ring.bottom <= g.top),
               elapsedColor: getComputedStyle(document.getElementById('bsElapsed')).color };
    }""")
    bs = res["bedside"]
    check("dim-active" in bs["cls"] and bs["bg"] == "rgb(0, 0, 0)", f"live 초저조도 배경 #000: {bs}")
    check(abs(bs["op"] - 0.65) < 0.03, f"live 최저 오버레이 0.65: {bs['op']}")
    check("잔량 84%" in bs["gaugeText"] and "예상 -28%" in bs["gaugeText"], f"live 야간 화면 배터리 바: {bs['gaugeText']!r}")
    check("초저조도 켜짐" in bs["ind"], f"live 초저조도 표시 문구: {bs['ind']!r}")
    check(not bs["overlap"], "live 390x844 배터리 바 ↔ 원형 링 겹침 0")
    pg.screenshot(path=OUT + "/live-battery-dim-bedside.png")

    # 화면 탭 → 4초 밝게
    pg.mouse.click(195, 705)
    pg.wait_for_timeout(1000)
    check(pg.evaluate("() => document.body.classList.contains('dim-lifted') && parseFloat(getComputedStyle(document.getElementById('dimOverlay')).opacity) < 0.05"), "live 화면 탭 → 잠깐 밝게")

    # 딤 상태에서 종료 첫 탭 → 바로 종료 + 요약 메일 버튼
    pg.click("#stopBtn")
    pg.wait_for_timeout(800)
    res["brief"] = pg.evaluate("""() => { const a = document.getElementById('briefMailBtn'); return { hidden: !document.body.classList.contains('is-recording'), text: a.innerText.trim(), href: a.getAttribute('href'), status: document.getElementById('briefMailStatus').innerText, briefText: document.getElementById('briefText').innerText }; }""")
    br = res["brief"]
    check(br["hidden"], "live 딤 상태 종료 첫 탭으로 바로 종료")
    check("📧 요약 메일 보내기" in br["text"], f"live 요약 메일 버튼 문구: {br['text']!r}")
    check(br["href"].startswith("mailto:night-test%40example.org?subject=") and "body=" in br["href"], f"live 저장 이메일 mailto href: {br['href'][:60]!r}")
    body_dec = urllib.parse.unquote(br["href"].split("body=", 1)[1]) if "body=" in br["href"] else ""
    check("밤숨체크 베타 테스트 요약" in body_dec and "원본 음성 저장 0 B · 음성 전송 없음 · 익명 수치만 기록" in body_dec, "live mailto 본문에 종료 요약 포함")
    check("밤숨체크를 종료합니다" in br["briefText"], "live 종료 브리핑 문구")
    pg.screenshot(path=OUT + "/live-brief-mail.png")

    all_txt = pg.inner_text("body") + " " + pg.evaluate("() => document.getElementById('reportSheet').textContent")
    res["forbidden"] = {w: all_txt.count(w) for w in FORBIDDEN if all_txt.count(w)}
    check(not res["forbidden"], f"live 금지어 0: {res['forbidden']}")
    res["external"] = [u for u in reqs if not (u.startswith(URL) or u.startswith("data:") or u.startswith(TELEMETRY_BASE))]
    check(not res["external"], f"live 웹훅 비어 있으면 예상 밖 외부 요청 0: {res['external'][:3]}")
    res["console"] = cons
    res["pageerror"] = perr
    check(not cons and not perr, f"live 콘솔 오류 0 {cons[:2]} {perr[:2]}")
    ctx.close()
    b.close()
    bm.close()

res["ok"] = len(res["errors"]) == 0
open(OUT + "/live-dim-report.json", "w", encoding="utf-8").write(json.dumps(res, ensure_ascii=False, indent=1))
print(json.dumps({k: res[k] for k in ("ok", "errors")}, ensure_ascii=False, indent=1))
sys.exit(0 if res["ok"] else 1)
