#!/usr/bin/env python3
"""단일 고정 뼈대(Single Fixed Scaffold) 정합성 체크 — 390x844 모바일.

- 대기 vs 측정 중: 헤더 · 왼쪽 배터리 바 · 중앙 원형(#ring/#startBtn) · 카운터 고정 영역(#scopeBar) · 하단 3칸 바(#quickDock)
  의 getBoundingClientRect() (x, y, width, height) 차이 <= 1px
- 초저조도 디밍 ON 상태에서도 같은 좌표(<= 1px)
- 하단에 분리된 종료 버튼 없음 — 종료는 중앙 원형 안 #stopBtn 하나뿐
- 측정 중 [정보]/[설정] 은 드로어로 열리고 측정(rec)이 끊기지 않음
- 충전 중 문구: "충전 중 (방전 시 추정 -28%)"
- 스크린샷 3장: shots/unified-idle.png · unified-measuring.png · unified-measuring-dim.png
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

report = {"errors": [], "checks": {}, "rects": {}}


def check(cond, msg):
    report["checks"][msg] = bool(cond)
    if not cond:
        report["errors"].append(msg)
        print("FAIL:", msg)
    return bool(cond)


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


RECT_JS = """() => {
  const r = (el) => { if (!el) return null; const b = el.getBoundingClientRect(); return {x: +b.x.toFixed(2), y: +b.y.toFixed(2), width: +b.width.toFixed(2), height: +b.height.toFixed(2)}; };
  const q = (s) => document.querySelector(s);
  return {
    header: r(q('.topbar')),
    headerInner: r(q('.topbar-inner')),
    battery: r(q('#batteryGauge')),
    battTrack: r(q('.batt-track')),
    ring: r(q('#ring')),
    startBtn: r(q('#startBtn')),
    disc: r(q('#startBtn .sleep-disc')),
    scopeBar: r(q('#scopeBar')),
    counters: r(q('.scope-counters')),
    dock: r(q('#quickDock')),
    dockStart: r(q('#dockStart')),
    dockInfo: r(q('#dockInfo')),
    dockSettings: r(q('#dockSettings')),
    stopBtn: r(q('#stopBtn')),
    scrollY: window.scrollY,
    bodyH: document.body.scrollHeight
  };
}"""


def delta_px(a, b):
    out = {}
    for k in a:
        if k in ("scrollY", "bodyH"):
            continue
        if a[k] is None or b.get(k) is None:
            out[k] = None
            continue
        d = max(abs(a[k][m] - b[k][m]) for m in ("x", "y", "width", "height"))
        out[k] = round(d, 2)
    return out


def inside(inner, outer, tol=0.5):
    return (inner["x"] >= outer["x"] - tol and inner["y"] >= outer["y"] - tol and
            inner["x"] + inner["width"] <= outer["x"] + outer["width"] + tol and
            inner["y"] + inner["height"] <= outer["y"] + outer["height"] + tol)


def new_ctx(b, init_script=None, perms=None, origin=None):
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    if perms and origin:
        ctx.grant_permissions(perms, origin=origin)
    if init_script:
        ctx.add_init_script(init_script)
    page = ctx.new_page()
    bucket = {"console": [], "pageerror": [], "telemetry": []}
    page.on("console", lambda m: bucket["console"].append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: bucket["pageerror"].append(str(e)))

    def _telemetry_stub(route):
        bucket["telemetry"].append({"url": route.request.url, "post": route.request.post_data})
        route.fulfill(status=201, content_type="application/json", body="")

    ctx.route("https://zynrvdbrcwybubgbihsd.supabase.co/**", _telemetry_stub)
    return ctx, page, bucket


DIM_OFF = "try { localStorage.setItem('bamsum.dimMode', '0'); } catch (e) {}"
SYNTH = """
(() => {
  const orig = AnalyserNode.prototype.getFloatTimeDomainData;
  let t0 = null;
  AnalyserNode.prototype.getFloatTimeDomainData = function (buf) {
    if (t0 === null) t0 = performance.now();
    const t = performance.now() - t0;
    for (let i = 0; i < buf.length; i++) {
      let v = ((i % 2) ? 1 : -1) * 0.0006;            /* 조용한 배경 (보정) */
      if (t >= 6400 && t < 7700) v = 0.4;              /* 큰 소리 1.3초 */
      else if (t >= 8200 && t < 8500) v = ((i % 2) ? 1 : -1) * 0.5; /* 기침 유사 0.3초 */
      else if (t >= 9100 && t < 9400) v = ((i % 2) ? 1 : -1) * 0.5; /* 기침 유사 한 번 더 */
      buf[i] = v;
    }
  };
})();
"""

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=EXE, args=[
        "--no-sandbox", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
        "--autoplay-policy=no-user-gesture-required"])
    bplain = p.chromium.launch(executable_path=EXE, args=["--no-sandbox"])
    srv, port = start_server()
    base = f"http://127.0.0.1:{port}/"

    # ================= A. 보통 톤(디밍 OFF) · 합성 파형 → 실시간 점 =================
    ctxA, pgA, errA = new_ctx(b, init_script=DIM_OFF + "\n" + SYNTH, perms=["microphone"], origin=base)
    pgA.goto(base, wait_until="load")
    pgA.wait_for_timeout(500)
    idle = pgA.evaluate(RECT_JS)
    report["rects"]["idle"] = idle
    report["idle_text"] = pgA.evaluate("""() => ({
      start: document.getElementById('startBtnText').innerText.trim(),
      cough: document.getElementById('bsCough').innerText.trim(),
      loud: document.getElementById('bsLoud').innerText.trim(),
      cal: document.getElementById('bsCal').innerText.trim(),
      delta: document.getElementById('bsDelta').innerText.trim(),
      ringClass: document.getElementById('ring').className,
      rec: document.body.classList.contains('is-recording'),
      discLiveDisplay: getComputedStyle(document.querySelector('.disc-live')).display,
      dockLabels: ['dockStart','dockInfo','dockSettings'].map(id => document.getElementById(id).innerText.trim())
    })""")
    check(report["idle_text"]["start"] == "시작", f"대기: 중앙 버튼 라벨 '시작': {report['idle_text']['start']!r}")
    check(report["idle_text"]["rec"] is False, "대기: body.is-recording 없음")
    check(report["idle_text"]["discLiveDisplay"] == "none", "대기: 측정용 내용 숨김")
    check(150 <= idle["ring"]["width"] <= 230 and abs(idle["ring"]["width"] - idle["ring"]["height"]) < 0.5,
          f"대기: 중앙 원형 216 권장(실측 {idle['ring']['width']}x{idle['ring']['height']})")
    check(idle["ring"]["width"] == idle["startBtn"]["width"] and idle["ring"]["height"] == idle["startBtn"]["height"],
          "대기: #ring 과 #startBtn 크기 일치")
    check(idle["scopeBar"]["height"] >= 90, f"대기: 카운터 고정 영역 높이 예약 {idle['scopeBar']['height']}")
    check(report["idle_text"]["dockLabels"] == ["시작", "정보", "설정"], f"대기: 하단 3칸 라벨 {report['idle_text']['dockLabels']}")
    check(idle["dock"]["y"] + idle["dock"]["height"] <= 845, "대기: 하단 바 화면 맨 아래")
    check(idle["scopeBar"]["y"] > idle["ring"]["y"] + idle["ring"]["height"], "대기: 카운터 영역이 원 바로 아래")
    check(idle["scopeBar"]["y"] + idle["scopeBar"]["height"] < idle["dock"]["y"], "대기: 카운터 영역이 하단 바와 겹치지 않음")
    # 왼쪽 배터리 바 ↔ 중앙 원형 겹침 0
    bt, rg = idle["battery"], idle["ring"]
    overlap = not (bt["x"] + bt["width"] <= rg["x"] or rg["x"] + rg["width"] <= bt["x"] or bt["y"] + bt["height"] <= rg["y"] or rg["y"] + rg["height"] <= bt["y"])
    check(not overlap, "대기: 배터리 바 ↔ 중앙 원형 겹침 0")
    pgA.screenshot(path=str(OUT / "unified-idle.png"))

    # 시작 → 측정 중
    pgA.click("#startBtn")
    pgA.wait_for_function("() => document.body.classList.contains('is-recording')", timeout=6000)
    pgA.wait_for_timeout(1300)
    try:
        pgA.wait_for_function("() => BamApp.getRingMarkers().length >= 2", timeout=14000)
    except Exception:
        pass
    pgA.wait_for_timeout(300)
    meas = pgA.evaluate(RECT_JS)
    report["rects"]["measuring"] = meas
    report["measuring_text"] = pgA.evaluate("""() => ({
      rec: BamApp.isRecording(),
      start: document.getElementById('startBtnText').textContent,
      stopLabel: document.getElementById('stopBtnLabel').innerText.trim(),
      remain: document.getElementById('bsRemain').innerText.trim(),
      k: document.getElementById('bsRingK').innerText.trim(),
      target: document.getElementById('bsTargetLabel').innerText.trim(),
      cough: document.getElementById('bsCough').innerText.trim(),
      loud: document.getElementById('bsLoud').innerText.trim(),
      cal: document.getElementById('bsCal').innerText.trim(),
      delta: document.getElementById('bsDelta').innerText.trim(),
      elapsed: document.getElementById('bsElapsed').innerText.trim(),
      wake: document.getElementById('bsWake').innerText.trim(),
      header: document.getElementById('bsBrandText').innerText.trim(),
      zero: document.getElementById('bsZero').innerText.trim(),
      dockLabels: ['dockStart','dockInfo','dockSettings'].map(id => document.getElementById(id).innerText.trim()),
      dots: document.querySelectorAll('#bsRingDots circle').length,
      arcOffset: document.getElementById('homeRingArc').style.strokeDashoffset,
      dim: document.body.classList.contains('dim-active'),
      stopBtnVisible: !!(document.getElementById('stopBtn').offsetParent),
      discLiveDisplay: getComputedStyle(document.querySelector('.disc-live')).display,
      discIdleDisplay: getComputedStyle(document.querySelector('.disc-idle')).display,
      visibleStops: Array.from(document.querySelectorAll('button, [role=button], a')).filter(e => e.offsetParent !== null && /종료/.test(e.innerText || '')).map(e => e.id || e.className)
    })""")
    mt = report["measuring_text"]
    check(mt["rec"] is True, "측정 중: BamApp.isRecording() true")
    check(mt["stopLabel"] == "종료" and mt["stopBtnVisible"], "측정 중: 중앙 원 안 ■ 종료 라벨")
    check(re.fullmatch(r"\d{2}:\d{2}:\d{2}", mt["remain"]) is not None and mt["remain"].startswith("07:5"),
          f"측정 중: 남은 시간 HH:MM:SS {mt['remain']!r}")
    check(mt["k"] == "남은 권장 수면" and mt["target"] == "권장 수면 8시간", f"측정 중: 링 라벨 {mt['k']!r} {mt['target']!r}")
    check(mt["header"].startswith("밤숨체크 · 측정 중") and "원본 음성 0 B" in mt["zero"], f"측정 중: 헤더 상태 칩 {mt['header']!r} {mt['zero']!r}")
    check(mt["dockLabels"] == ["측정", "정보", "설정"], f"측정 중: 하단 3칸 라벨 {mt['dockLabels']}")
    check(mt["dots"] >= 2, f"측정 중: 실시간 이벤트 점 {mt['dots']}개")
    check(float(mt["arcOffset"]) > 0, f"측정 중: 링 카운트다운 감소 {mt['arcOffset']}")
    check("dB" in mt["delta"], f"측정 중: 배경 대비 dB {mt['delta']!r}")
    check("배경 소음" in mt["cal"] and "민감도" in mt["cal"], f"측정 중: 배경 소음·민감도 줄 {mt['cal']!r}")
    check(mt["elapsed"] != "00:00:00", f"측정 중: 경과 시간 {mt['elapsed']!r}")
    check(mt["discLiveDisplay"] == "flex" and mt["discIdleDisplay"] == "none", "측정 중: 원 안 내용 교체(달→남은시간·종료)")
    check(mt["visibleStops"] == ["startBtn"] or mt["visibleStops"] == [], f"측정 중: '종료'는 중앙 원형 버튼 하나뿐: {mt['visibleStops']}")
    check(inside(meas["stopBtn"], meas["ring"]), f"측정 중: 종료 라벨이 중앙 원 안: {meas['stopBtn']} in {meas['ring']}")
    pgA.screenshot(path=str(OUT / "unified-measuring.png"))

    d = delta_px(idle, meas)
    report["rects"]["delta_idle_vs_measuring"] = d
    for k in ("header", "headerInner", "battery", "battTrack", "ring", "startBtn", "disc", "scopeBar", "counters", "dock", "dockStart", "dockInfo", "dockSettings"):
        check(d.get(k) is not None and d[k] <= 1.0, f"고정 뼈대 delta<=1px: {k} = {d.get(k)}")
    check(abs(meas["ring"]["y"] - idle["ring"]["y"]) <= 1 and abs(meas["ring"]["x"] - idle["ring"]["x"]) <= 1,
          f"중앙 원형 좌표 고정: {idle['ring']} → {meas['ring']}")
    # 하단 분리 종료 버튼 미노출: #stopBtn 은 중앙 원 안, 화면 아래쪽에 별도 종료 버튼 없음
    check(meas["stopBtn"]["y"] >= meas["ring"]["y"] and meas["stopBtn"]["y"] + meas["stopBtn"]["height"] <= meas["ring"]["y"] + meas["ring"]["height"],
          "하단 분리 종료 버튼 없음(종료 라벨은 원 안)")
    check(not (meas["scrollY"] > 1), f"측정 중 스크롤 0 (고정): scrollY={meas['scrollY']}")

    # 측정 중 [정보]/[설정] → 드로어, 측정 유지
    pgA.click("#dockInfo")
    pgA.wait_for_timeout(450)
    dr = pgA.evaluate("""() => { const d = document.getElementById('drawer').getBoundingClientRect(); const i = document.getElementById('infoSec').getBoundingClientRect(); const dock = document.getElementById('quickDock').getBoundingClientRect(); const bar = document.querySelector('.drawer-bar').getBoundingClientRect();
      return {open: document.body.classList.contains('drawer-open'), rec: BamApp.isRecording(), drawer: {x:d.x,y:d.y,width:d.width,height:d.height}, infoTop: i.top, dockTop: dock.y, barBottom: bar.bottom,
              vis: getComputedStyle(document.getElementById('drawer')).visibility}; }""")
    report["drawer_info"] = dr
    check(dr["open"] and dr["vis"] == "visible", "측정 중 [정보] → 드로어 열림")
    check(dr["rec"] is True, "측정 중 [정보] → 측정 유지")
    check(dr["barBottom"] - 1 <= dr["infoTop"] <= dr["dockTop"] and dr["drawer"]["y"] >= 55, f"드로어 안 #infoSec 위치(안내 바에 가리지 않음): top={dr['infoTop']} barBottom={dr['barBottom']}")
    pgA.click("#dockSettings")
    pgA.wait_for_timeout(450)
    dr2 = pgA.evaluate("""() => { const s = document.getElementById('settingsSec').getBoundingClientRect(); const dock = document.getElementById('quickDock').getBoundingClientRect(); const bar = document.querySelector('.drawer-bar').getBoundingClientRect();
      return {open: document.body.classList.contains('drawer-open'), rec: BamApp.isRecording(), top: s.top, dockTop: dock.y, barBottom: bar.bottom, active: document.getElementById('dockSettings').className}; }""")
    report["drawer_settings"] = dr2
    check(dr2["open"] and dr2["rec"] is True and dr2["barBottom"] - 1 <= dr2["top"] <= dr2["dockTop"], f"측정 중 [설정] → 드로어·측정 유지: top={dr2['top']} barBottom={dr2['barBottom']} dockTop={dr2['dockTop']}")
    check("is-active" in dr2["active"], "측정 중 [설정] 활성 표시")
    pgA.screenshot(path=str(OUT / "unified-measuring-drawer-settings.png"))
    pgA.click("#dockStart")
    pgA.wait_for_timeout(400)
    dr3 = pgA.evaluate("() => ({open: document.body.classList.contains('drawer-open'), rec: BamApp.isRecording(), vis: getComputedStyle(document.getElementById('drawer')).visibility})")
    check((not dr3["open"]) and dr3["rec"] is True, "드로어 닫기([측정]) → 측정 화면 복귀·측정 유지")
    # 원래 뼈대 좌표 그대로인지
    meas2 = pgA.evaluate(RECT_JS)
    d2 = delta_px(idle, meas2)
    report["rects"]["delta_after_drawer"] = d2
    check(all(d2[k] <= 1.0 for k in ("header", "battery", "ring", "startBtn", "scopeBar", "dock")), f"드로어 닫은 뒤에도 좌표 고정: {d2}")

    # 종료 → 대기 복귀
    pgA.click("#stopBtn")
    pgA.wait_for_timeout(700)
    pgA.evaluate("() => window.scrollTo({ top: 0, behavior: 'instant' })")
    pgA.wait_for_timeout(600)
    after = pgA.evaluate(RECT_JS)
    report["rects"]["after_stop"] = after
    report["after_stop_text"] = pgA.evaluate("""() => ({rec: BamApp.isRecording(), recCls: document.body.classList.contains('is-recording'),
      start: document.getElementById('startBtnText').innerText.trim(), dock: ['dockStart','dockInfo','dockSettings'].map(id => document.getElementById(id).innerText.trim()),
      brief: !document.getElementById('briefBox').hidden, color: getComputedStyle(document.getElementById('bsDelta')).color,
      cough: document.getElementById('bsCough').innerText.trim()})""")
    at = report["after_stop_text"]
    check(at["rec"] is False and at["recCls"] is False and at["start"] == "시작" and at["dock"] == ["시작", "정보", "설정"],
          f"종료 후 대기 화면 복귀: {at}")
    check(at["brief"] is True, "종료 후 브리핑 표시")
    check(at["cough"] == "—", "종료 후 카운터 자리표시 복귀")
    d3 = delta_px(idle, after)
    report["rects"]["delta_idle_vs_after_stop"] = d3
    for k in ("header", "battery", "battTrack", "ring", "startBtn", "scopeBar", "dock"):
        check(d3[k] is not None and d3[k] <= 1.0, f"종료 후 대기 좌표 복원 delta<=1px: {k} = {d3[k]}")
    check(not errA["console"] and not errA["pageerror"], f"A 콘솔 오류 0: {errA['console'][:2]} {errA['pageerror'][:2]}")
    ctxA.close()

    # ================= B. 초저조도 ON(기본 최저) → 측정 중 딤 상태에서도 좌표 <= 1px =================
    ctxB, pgB, errB = new_ctx(b, perms=["microphone"], origin=base)
    pgB.goto(base, wait_until="load")
    pgB.wait_for_timeout(500)
    idleB = pgB.evaluate(RECT_JS)
    report["rects"]["idle_B"] = idleB
    dB0 = delta_px(idle, idleB)
    report["rects"]["delta_idleA_vs_idleB"] = dB0
    check(all(dB0[k] <= 1.0 for k in ("header", "battery", "ring", "startBtn", "scopeBar", "dock")), f"같은 대기 화면 좌표 재현성: {dB0}")
    pgB.click("#startBtn")
    pgB.wait_for_function("() => document.body.classList.contains('is-recording')", timeout=6000)
    try:
        pgB.wait_for_function("() => document.getElementById('bsCal').textContent.includes('dB')", timeout=9000)
    except Exception:
        pass
    pgB.wait_for_timeout(3600)   # 토스트·시작 배너가 사라진 뒤 
    dimB = pgB.evaluate(RECT_JS)
    report["rects"]["measuring_dim"] = dimB
    report["dim_state"] = pgB.evaluate("""() => { const ov = document.getElementById('dimOverlay'); const cs = getComputedStyle(ov); const ind = document.getElementById('dimIndicator');
      return {dimActive: document.body.classList.contains('dim-active'), lifted: document.body.classList.contains('dim-lifted'),
              ovOpacity: parseFloat(cs.opacity), ovPE: cs.pointerEvents, bodyBg: getComputedStyle(document.body).backgroundColor,
              indHidden: ind.hidden, indText: ind.innerText, remain: document.getElementById('bsRemain').innerText, ws: document.getElementById('bsWake').innerText.trim()}; }""")
    ds = report["dim_state"]
    check(ds["dimActive"] and not ds["lifted"], "딤: body.dim-active")
    check(abs(ds["ovOpacity"] - 0.65) < 0.03, f"딤: 오버레이 opacity 0.65 (실측 {ds['ovOpacity']})")
    check(ds["ovPE"] == "none", "딤: 오버레이는 클릭 통과")
    check(ds["bodyBg"] == "rgb(0, 0, 0)", f"딤: 배경 순검정 #000 ({ds['bodyBg']})")
    check((not ds["indHidden"]) and "초저조도 켜짐" in ds["indText"], f"딤: 표시 문구 {ds['indText']!r}")
    ddB = delta_px(idleB, dimB)
    report["rects"]["delta_idle_vs_measuring_dim"] = ddB
    for k in ("header", "headerInner", "battery", "battTrack", "ring", "startBtn", "disc", "scopeBar", "counters", "dock", "dockStart", "dockInfo", "dockSettings"):
        check(ddB.get(k) is not None and ddB[k] <= 1.0, f"초저조도 ON 좌표 delta<=1px: {k} = {ddB.get(k)}")
    pgB.screenshot(path=str(OUT / "unified-measuring-dim.png"))

    # 딤에서 화면(원 바깥) 탭 → 4초 밝게 → 다시 어둡게
    pgB.mouse.click(195, 700)
    pgB.wait_for_timeout(1000)
    lifted = pgB.evaluate("() => ({lifted: document.body.classList.contains('dim-lifted'), op: parseFloat(getComputedStyle(document.getElementById('dimOverlay')).opacity), ind: document.getElementById('dimIndicator').innerText, rec: BamApp.isRecording()})")
    report["dim_lift"] = lifted
    check(lifted["lifted"] and lifted["op"] < 0.05 and lifted["rec"], f"딤: 화면 탭 → 잠깐 밝게(측정 유지) {lifted}")
    pgB.wait_for_timeout(4200)
    back = pgB.evaluate("() => ({lifted: document.body.classList.contains('dim-lifted'), op: parseFloat(getComputedStyle(document.getElementById('dimOverlay')).opacity), ind: document.getElementById('dimIndicator').innerText})")
    check((not back["lifted"]) and abs(back["op"] - 0.65) < 0.05 and "초저조도 켜짐" in back["ind"], f"딤: 4초 뒤 다시 어둡게 {back}")
    # 딤 상태에서 종료 첫 탭 → 즉시 종료
    pgB.click("#stopBtn")
    pgB.wait_for_timeout(600)
    stp = pgB.evaluate("() => ({rec: BamApp.isRecording(), recCls: document.body.classList.contains('is-recording'), dim: document.body.classList.contains('dim-active'), brief: !document.getElementById('briefBox').hidden, ind: document.getElementById('dimIndicator').hidden})")
    report["dim_stop"] = stp
    check((not stp["rec"]) and (not stp["recCls"]) and (not stp["dim"]) and stp["brief"] and stp["ind"], f"딤: 종료 첫 탭 즉시 종료·브리핑 {stp}")
    check(not errB["console"] and not errB["pageerror"], f"B 콘솔 오류 0: {errB['console'][:2]} {errB['pageerror'][:2]}")
    ctxB.close()

    # ================= C. 충전 중 문구 명확화 =================
    charge_init = """
      Object.defineProperty(navigator, 'getBattery', { configurable: true, value: function () {
        return Promise.resolve({ level: 1.0, charging: true, addEventListener: function(){}, onlevelchange: null, onchargingchange: null });
      }});
    """
    ctxC, pgC, errC = new_ctx(bplain, init_script=charge_init)
    pgC.goto(base, wait_until="load")
    pgC.wait_for_timeout(600)
    ct = pgC.evaluate("""() => { const g = document.getElementById('batteryGauge'); const cs = getComputedStyle(g); const r = g.getBoundingClientRect();
      return {text: g.innerText, opacity: parseFloat(cs.opacity), rect: {x:r.x,y:r.y,width:r.width,height:r.height}, boltHidden: document.getElementById('battBolt').hidden}; }""")
    report["charging_text"] = ct
    check("충전 중 (방전 시 추정 -28%)" in ct["text"] and "잔량 100%" in ct["text"], f"충전 중 문구: {ct['text']!r}")
    check("100% 유지" in ct["text"] or "충전기 연결됨" in ct["text"], f"충전 중 유지 안내 포함: {ct['text']!r}")
    check(not ct["boltHidden"], "충전 중 번개 표시")
    # 배터리 바 좌표는 대기 화면과 동일
    dBat = max(abs(ct["rect"][k] - idle["battery"][k]) for k in ("x", "y", "width", "height"))
    check(dBat <= 1.0, f"충전 중에도 배터리 바 좌표 동일: delta={dBat}")
    check(not errC["console"] and not errC["pageerror"], f"C 콘솔 오류 0: {errC['console'][:2]} {errC['pageerror'][:2]}")
    ctxC.close()

    b.close()
    bplain.close()
    srv.shutdown()

report["ok"] = not report["errors"]
(OUT / "scaffold-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({"ok": report["ok"], "errors": report["errors"], "n": len(report["checks"]),
                  "delta_idle_vs_measuring": report["rects"].get("delta_idle_vs_measuring"),
                  "delta_idle_vs_measuring_dim": report["rects"].get("delta_idle_vs_measuring_dim")}, ensure_ascii=False))
sys.exit(0 if report["ok"] else 1)
