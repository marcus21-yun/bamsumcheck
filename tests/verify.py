#!/usr/bin/env python3
"""밤숨체크 웹 v2 검증 스크립트
- 정적 스캔: 금지어 0, MediaRecorder 0, 외부 요청 패턴 0
- 모바일 390x844 / 데스크톱 1280x800: 콘솔 오류 0, 가로 넘침 0px
- 예시 3일 채우기 → 아침 체크 저장 → 새로고침 유지
- [? 도와줘] FAQ · 응급 키워드 → tel:119 카드
- 마이크 모드(가짜 캡처 장치) · 권한 거부 대체 경로 · 중단(INTERRUPTED) 복구
- A4 PDF 1장 · 금지어 0(렌더 텍스트/PDF 텍스트)
"""
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import functools
import http.server
from pathlib import Path

os.environ["LD_LIBRARY_PATH"] = (
    "/workspace/tools/chs/libs/usr/lib/x86_64-linux-gnu:"
    "/workspace/tools/chs/libs/lib/x86_64-linux-gnu:"
    "/workspace/tools/sysroot/usr/lib/x86_64-linux-gnu:"
    "/workspace/tools/sysroot/lib/x86_64-linux-gnu:"
    + os.environ.get("LD_LIBRARY_PATH", "")
)

from playwright.sync_api import sync_playwright
from pypdf import PdfReader

ROOT = Path("/workspace/work/bamsumcheck-web-v2")
OUT = ROOT / "shots"
OUT.mkdir(parents=True, exist_ok=True)
EXE = "/workspace/tools/chs/chrome-headless-shell-linux64/chrome-headless-shell"

FORBIDDEN = ["진단", "처방", "치료", "확진", "판정", "완치", "의료기기", "수면무호흡", "질환", "환자", "스크리닝", "위험군 판별"]
SERVED = ["index.html", "css/app.css", "js/store.js", "js/detector.js", "js/app.js"]
NOTICE = "웹 테스트 모드: 화면을 켜 둔 상태에서만 측정됩니다(충전기 연결 권장). 잠금화면 백그라운드 측정은 추후 안드로이드 앱에서 지원 예정입니다."
DISCLAIMER = "본 자료는 가정용 참고 생활 기록이며, 의학적 판단과 진료는 반드시 의사에게 받으세요. 원본 음성은 저장하지 않습니다."

report = {"static": {}, "mobile": {}, "mic": {}, "denied": {}, "desktop": {}, "errors": []}


def check(cond, msg):
    if not cond:
        report["errors"].append(msg)
        print("FAIL:", msg)
    return bool(cond)


def count_forbidden(text):
    return {w: text.count(w) for w in FORBIDDEN if text.count(w) > 0}


def static_scan():
    s = {"forbidden": {}, "media_recorder": 0, "external_patterns": {}, "files": {}}
    for rel in SERVED:
        txt = (ROOT / rel).read_text(encoding="utf-8")
        hits = count_forbidden(txt)
        if hits:
            s["forbidden"][rel] = hits
        s["media_recorder"] += len(re.findall(r"MediaRecorder", txt))
        pats = {
            "fetch(": len(re.findall(r"\bfetch\s*\(", txt)),
            "XMLHttpRequest": len(re.findall(r"XMLHttpRequest", txt)),
            "sendBeacon": len(re.findall(r"sendBeacon", txt)),
            "WebSocket": len(re.findall(r"WebSocket", txt)),
            "external_src_href": len(re.findall(r"(?:src|href)\s*=\s*[\"']https?://", txt)),
            "createObjectURL": len(re.findall(r"createObjectURL", txt)),
            "Blob(": len(re.findall(r"\bnew\s+Blob\b", txt)),
        }
        for k, v in pats.items():
            if v:
                s["external_patterns"].setdefault(rel, {})[k] = v
        s["files"][rel] = len(txt)
    report["static"] = s
    check(not s["forbidden"], "정적 파일 금지어 0")
    check(s["media_recorder"] == 0, "MediaRecorder 0")
    check(not s["external_patterns"], "외부 요청/Blob 패턴 0")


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
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, port


def new_page(browser, width, height, mobile=False, init_script=None, perms=None, origin=None):
    ctx = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=2 if mobile else 1,
                              is_mobile=mobile, has_touch=mobile)
    if perms and origin:
        ctx.grant_permissions(perms, origin=origin)
    if init_script:
        ctx.add_init_script(init_script)
    page = ctx.new_page()
    bucket = {"console": [], "pageerror": [], "requests": []}
    page.on("console", lambda m: bucket["console"].append(m.type + ":" + m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: bucket["pageerror"].append(str(e)))
    page.on("request", lambda r: bucket["requests"].append(r.url))
    return ctx, page, bucket


def read_store(page):
    return page.evaluate("() => { try { return JSON.parse(localStorage.getItem('bamsum.web.v1')); } catch(e) { return null; } }")


def overflow(page):
    return page.evaluate("() => ({dw: document.documentElement.scrollWidth, bw: document.body.scrollWidth, iw: window.innerWidth})")


def pdf_pages(path):
    r = PdfReader(str(path))
    text = "\n".join((p.extract_text() or "") for p in r.pages)
    # pypdf 가 한글 음절 사이에 공백을 넣는 경우가 있어 공백을 제거한 사본도 돌려준다
    return len(r.pages), text, re.sub(r"\s+", "", text)


def run():
    static_scan()
    srv, port = start_server()
    base = f"http://127.0.0.1:{port}/"
    print("serving", base)

    with sync_playwright() as p:
        # ================= A. MOBILE (권한 거부 없는 일반 컨텍스트) =================
        b = p.chromium.launch(executable_path=EXE, args=["--no-sandbox"])
        ctx, page, errs = new_page(b, 390, 844, mobile=True,
                                   perms=["clipboard-read", "clipboard-write"], origin=base)
        page.goto(base, wait_until="load")
        page.wait_for_timeout(400)
        m = report["mobile"]

        m["title"] = page.title()
        m["h1"] = page.inner_text("#heroTitle")
        m["start_btn"] = page.inner_text("#startBtn")
        m["notice_ok"] = page.inner_text("#webNotice") == NOTICE
        m["footer_disc_ok"] = page.inner_text(".foot-disc") == DISCLAIMER
        m["overflow_home"] = overflow(page)
        check("밤숨체크" in m["title"], "제목에 밤숨체크")
        check("오늘 밤 체크 시작" in m["start_btn"], "주요 버튼 문구")
        check(m["notice_ok"], "웹 테스트 모드 고지 문구 일치")
        check(m["footer_disc_ok"], "하단 고지 문구 일치")
        check(m["overflow_home"]["dw"] <= m["overflow_home"]["iw"], "모바일 홈 가로 넘침 0px")
        m["empty_state"] = page.inner_text("#result")
        check("기록이 아직 없어요" in m["empty_state"], "빈 상태 안내")
        page.screenshot(path=str(OUT / "mobile-home.png"))
        page.screenshot(path=str(OUT / "mobile-home-full.png"), full_page=True)

        # --- 예시 3일 데이터 ---
        dialogs = []
        page.on("dialog", lambda d: (dialogs.append(d.message), d.accept()))
        page.click("#demoBtn")
        page.wait_for_timeout(500)
        st = read_store(page)
        m["demo_dialogs"] = list(dialogs)
        m["demo_sessions"] = [(s["nightDate"], s["mode"], s["status"], s["durationMin"]) for s in st["night_sessions"]]
        m["demo_buckets"] = len(st["event_buckets_10m"])
        m["demo_checks"] = len(st["morning_checks"])
        check(len(st["night_sessions"]) == 3 and all(s["mode"] == "DEMO" for s in st["night_sessions"]), "예시 세션 3일 채움")
        check(len(dialogs) == 0, "기록 없을 때 예시 채우기는 확인 없이 진행")
        m["result_text"] = page.inner_text("#result")
        check("기침 유사" in m["result_text"] and "큰 소리 구간" in m["result_text"], "결과 카드 라벨")
        check(page.locator("#result svg.chart rect").count() > 0, "10분 막대 그래프 렌더")
        m["chart_rects"] = page.locator("#result svg.chart rect").count()
        m["day_dots"] = page.locator("#dayStrip .day-dot").count()
        check(m["day_dots"] == 3, "D-2/D-1/오늘 도트 3개")
        page.screenshot(path=str(OUT / "mobile-demo.png"))
        page.locator("#result").screenshot(path=str(OUT / "mobile-result-card.png"))

        # --- 아침 자가 체크 저장 + 새로고침 유지 ---
        page.locator("#morning").scroll_into_view_if_needed()
        page.click('#morningBody .toggle[data-key="dryMouth"]')
        page.click('#morningBody .toggle[data-key="daytimeFatigue"]')
        page.fill("#memoInput", "새벽에 물을 마심")
        page.click("#morningSaveBtn")
        page.wait_for_timeout(300)
        st = read_store(page)
        today = st["night_sessions"][-1]["id"]
        chk = next(c for c in st["morning_checks"] if c["sessionId"] == today)
        m["saved_check"] = chk
        check(chk["dryMouth"] is True and chk["daytimeFatigue"] is True and chk["memo"] == "새벽에 물을 마심", "아침 체크 저장")
        page.screenshot(path=str(OUT / "mobile-morning.png"))
        page.locator("#morning").screenshot(path=str(OUT / "mobile-morning-card.png"))

        page.reload(wait_until="load")
        page.wait_for_timeout(400)
        m["after_reload"] = {
            "dry": page.get_attribute('#morningBody .toggle[data-key="dryMouth"]', "aria-pressed"),
            "fatigue": page.get_attribute('#morningBody .toggle[data-key="daytimeFatigue"]', "aria-pressed"),
            "chest": page.get_attribute('#morningBody .toggle[data-key="chestDiscomfort"]', "aria-pressed"),
            "memo": page.input_value("#memoInput"),
            "saved": page.inner_text("#mornSaved"),
        }
        check(m["after_reload"]["dry"] == "true" and m["after_reload"]["fatigue"] == "true" and m["after_reload"]["chest"] == "false", "새로고침 후 토글 유지")
        check(m["after_reload"]["memo"] == "새벽에 물을 마심", "새로고침 후 메모 유지")
        check("저장됨" in m["after_reload"]["saved"], "저장됨 표시 유지")

        # --- 1장 요약 시트 ---
        sheet_text = page.inner_text("#reportSheet")
        m["sheet_has_title"] = "진료 상담 참고용 1장 요약" in sheet_text
        m["sheet_has_disc"] = DISCLAIMER in sheet_text
        m["sheet_rows"] = page.locator("#reportSheet .r-table tbody tr").count()
        m["sheet_charts"] = page.locator("#reportSheet svg.chart").count()
        check(m["sheet_has_title"], "요약 시트 제목")
        check(m["sheet_has_disc"], "요약 시트 필수 고지")
        check(m["sheet_rows"] == 3 and m["sheet_charts"] == 3, "3일 표 3행 + 그래프 3개")
        m["overflow_after_demo"] = overflow(page)
        check(m["overflow_after_demo"]["dw"] <= m["overflow_after_demo"]["iw"], "예시 채운 뒤 가로 넘침 0px")

        # --- [? 도와줘] FAQ + 응급 카드 ---
        page.click("#faqFab")
        page.wait_for_timeout(250)
        m["faq_open"] = page.evaluate("() => document.getElementById('faqDialog').open")
        m["faq_chips"] = page.locator("#faqChips .faq-chip").count()
        check(m["faq_open"] is True and m["faq_chips"] == 6, "FAQ 열림 + 칩 6개")
        page.screenshot(path=str(OUT / "mobile-faq.png"))
        page.click('#faqChips .faq-chip[data-faq="wake"]')
        m["faq_wake_answer"] = page.inner_text("#faqAnswer")
        check("화면 켜짐 유지" in m["faq_wake_answer"], "FAQ 칩 답변 표시")
        page.fill("#faqSearch", "가슴 통증")
        page.wait_for_timeout(150)
        m["emergency_visible"] = page.is_visible("#faqEmergency")
        m["emergency_text"] = page.inner_text("#faqEmergency")
        m["emergency_tel"] = page.get_attribute("#faqEmergency a.btn-119", "href")
        check(m["emergency_visible"], "응급 키워드 → 빨간 카드")
        check("지금 즉시 119에 연락하거나 가까운 응급실로 가세요" in m["emergency_text"], "응급 카드 문구")
        check(m["emergency_tel"] == "tel:119", "tel:119 버튼")
        page.screenshot(path=str(OUT / "mobile-faq-emergency.png"))
        # 응급 키워드 우선순위: '숨 안 쉬어짐' 도 응급
        page.fill("#faqSearch", "숨 안 쉬어짐")
        page.wait_for_timeout(100)
        check(page.is_visible("#faqEmergency"), "응급 키워드 '숨 안 쉬어짐'")
        page.fill("#faqSearch", "선풍기")
        page.wait_for_timeout(100)
        m["false_positive_answer"] = page.inner_text("#faqAnswer")
        check((not page.is_visible("#faqEmergency")) and "오탐" in m["false_positive_answer"], "일반 검색은 응급 카드 숨김 + FAQ 답변")
        page.keyboard.press("Escape")
        page.wait_for_timeout(200)
        m["faq_closed_by_esc"] = not page.evaluate("() => document.getElementById('faqDialog').open")
        check(m["faq_closed_by_esc"], "Escape 로 FAQ 닫힘")

        # --- 베타 테스트 요약 복사 ---
        page.fill("#betaNote", "02시쯤 선풍기 소리가 잡힌 것 같아요")
        page.click("#copyBtn")
        page.wait_for_timeout(400)
        m["copy_toast"] = page.inner_text("#toast") if page.is_visible("#toast") else ""
        try:
            m["clipboard"] = page.evaluate("() => navigator.clipboard.readText()")
        except Exception as e:
            m["clipboard"] = "ERR:" + str(e)[:80]
        cb = m["clipboard"] if isinstance(m["clipboard"], str) else ""
        m["clipboard_ok"] = ("[밤숨체크 베타 테스트 요약]" in cb and "기침 유사 총계" in cb and "오탐 체감 자리: 02시쯤" in cb and "원본 음성 저장 0 B" in cb)
        check(m["clipboard_ok"], "베타 요약 클립보드 복사 내용")

        # --- A4 PDF 1장 ---
        page.emulate_media(media="print")
        page.wait_for_timeout(200)
        page.screenshot(path=str(OUT / "mobile-print-preview.png"), full_page=True)
        pdf_path = OUT / "report-a4.pdf"
        page.pdf(path=str(pdf_path), format="A4", print_background=True, prefer_css_page_size=True)
        pages, pdf_text, pdf_flat = pdf_pages(pdf_path)
        m["pdf_pages"] = pages
        m["pdf_forbidden"] = count_forbidden(pdf_flat)
        m["pdf_has_disc"] = DISCLAIMER.replace(" ", "") in pdf_flat
        m["pdf_has_charts"] = pdf_flat.count("예시데이터") >= 3
        check(pages == 1, "A4 PDF 1장")
        check(not m["pdf_forbidden"], "PDF 텍스트 금지어 0")
        check(m["pdf_has_disc"], "PDF 에 필수 고지 포함")
        check(m["pdf_has_charts"], "PDF 에 그래프 3개 설명 문구 포함")
        page.emulate_media(media="screen")

        # --- 렌더 텍스트 금지어 0 (화면 + 시트) ---
        body_text = page.inner_text("body")
        rendered_hits = count_forbidden(body_text + "\n" + page.evaluate("() => document.getElementById('reportSheet').textContent"))
        m["rendered_forbidden"] = rendered_hits
        check(not rendered_hits, "화면 렌더 텍스트 금지어 0")

        # --- 기록 전체 초기화 ---
        page.click("#resetBtn")
        page.wait_for_timeout(300)
        m["reset_dialogs"] = list(dialogs[-1:])
        m["reset_store"] = read_store(page)
        m["after_reset_result"] = page.inner_text("#result")
        check(m["reset_store"] is None and "기록이 아직 없어요" in m["after_reset_result"], "기록 전체 초기화")

        m["console_errors"] = errs["console"]
        m["page_errors"] = errs["pageerror"]
        ext = [u for u in errs["requests"] if not (u.startswith(base) or u.startswith("data:"))]
        m["external_requests"] = ext
        check(not m["console_errors"] and not m["page_errors"], "모바일 콘솔/페이지 오류 0")
        check(not ext, "모바일 외부 요청 0")
        ctx.close()

        # ================= B. MOBILE MIC (가짜 캡처 장치) =================
        b2 = p.chromium.launch(executable_path=EXE, args=[
            "--no-sandbox", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
            "--autoplay-policy=no-user-gesture-required"])
        ctx2, page2, errs2 = new_page(b2, 390, 844, mobile=True)
        page2.goto(base, wait_until="load")
        page2.wait_for_timeout(300)
        mm = report["mic"]
        mm["secure"] = page2.evaluate("() => window.isSecureContext")
        mm["wake_supported"] = page2.evaluate("() => 'wakeLock' in navigator")

        # 순수 규칙 엔진(합성 프레임) 검증
        heur = page2.evaluate("""() => {
          const C = BamAudio.CFG;
          const h = BamAudio.createHeuristic(0, C);
          const out = [];
          let t = 0;
          for (let i = 0; i < 100; i++) { t = i * 50; const r = h.feed(-50, 100, t); r.events.forEach(e => out.push(e)); }
          const cal = h.feed(-50, 100, 5000);  // 5초 경계 → 보정 완료
          const afterCal = { phase: cal.phase, floor: cal.floor };
          // 기침 유사: +20dB, 200ms, zcr 1500
          let base = 5000;
          for (let i = 1; i <= 4; i++) h.feed(-30, 1500, base + i * 50);
          for (let i = 5; i <= 10; i++) { const r = h.feed(-50, 100, base + i * 50); r.events.forEach(e => out.push(e)); }
          // 1초 쿨다운 안의 같은 기침 → 무시
          base = 5800;
          for (let i = 1; i <= 4; i++) h.feed(-30, 1500, base + i * 50);
          for (let i = 5; i <= 10; i++) { const r = h.feed(-50, 100, base + i * 50); r.events.forEach(e => out.push(e)); }
          // 큰 소리: +14dB, 1000ms, zcr 300
          base = 9000;
          for (let i = 1; i <= 20; i++) h.feed(-36, 300, base + i * 50);
          for (let i = 21; i <= 26; i++) { const r = h.feed(-50, 100, base + i * 50); r.events.forEach(e => out.push(e)); }
          // 낮은 영교차율의 짧은 소리 → 기침 유사 아님
          base = 13000;
          for (let i = 1; i <= 4; i++) h.feed(-30, 120, base + i * 50);
          for (let i = 5; i <= 10; i++) { const r = h.feed(-50, 100, base + i * 50); r.events.forEach(e => out.push(e)); }
          return { afterCal, events: out };
        }""")
        mm["heuristic"] = heur
        types = [e["type"] for e in heur["events"]]
        check(heur["afterCal"]["phase"] == "refining" and abs(heur["afterCal"]["floor"] + 50) < 0.01, "5초 보정 후 배경 소음 -50dB")
        check(types.count("coughLike") == 1, "기침 유사 1회 (200ms/+20dB/zcr1500) · 쿨다운 1회 무시")
        check(types.count("loudBurst") == 1, "큰 소리 1회 (+14dB/1000ms)")
        check(not any(e["type"] == "coughLike" and e["durationMs"] == 200 and abs(e["zcr"] - 120) < 60 for e in heur["events"]), "낮은 영교차율은 기침 유사 제외")

        # 실제 마이크 모드 시작
        page2.click("#startBtn")
        page2.wait_for_selector("#bedside:not([hidden])", timeout=6000)
        page2.wait_for_timeout(1200)
        mm["bedside_visible"] = page2.is_visible("#bedside")
        mm["bedside_zero"] = page2.inner_text(".bs-zero")
        mm["bedside_wake"] = page2.inner_text("#bsWake")
        mm["bedside_cal_start"] = page2.inner_text("#bsCal")
        mm["bedside_overlay_covers"] = page2.evaluate("() => { const r = document.getElementById('bedside').getBoundingClientRect(); return {w: r.width, h: r.height, iw: innerWidth, ih: innerHeight}; }")
        check(mm["bedside_visible"], "야간 측정 화면 표시")
        check("원본 음성 0 B" in mm["bedside_zero"], "야간 화면 원본 음성 0 B 배지")
        check(any(k in mm["bedside_wake"] for k in ["화면 켜짐 유지 중", "미지원 시 화면 유지 필요", "화면 유지 요청 거부됨", "화면 켜짐 유지 요청 중"]), "Wake Lock 상태 문구")
        page2.screenshot(path=str(OUT / "mobile-bedside.png"))

        page2.wait_for_function("() => document.getElementById('bsCal').textContent.includes('dB')", timeout=12000)
        page2.wait_for_timeout(800)
        mm["bedside_cal_after"] = page2.inner_text("#bsCal")
        mm["bedside_delta"] = page2.inner_text("#bsDelta")
        mm["bedside_elapsed"] = page2.inner_text("#bsElapsed")
        mm["bedside_cough"] = page2.inner_text("#bsCough")
        mm["bedside_loud"] = page2.inner_text("#bsLoud")
        mm["bedside_wake_after"] = page2.inner_text("#bsWake")
        check(mm["bedside_elapsed"] != "00:00:00", "경과 시간 증가")
        check("dB" in mm["bedside_delta"], "실시간 배경 대비 dB")
        check("배경 소음" in mm["bedside_cal_after"], "배경 소음 보정 완료 표시")
        page2.screenshot(path=str(OUT / "mobile-bedside-calibrated.png"))
        st2 = read_store(page2)
        mm["recording_session"] = [s for s in st2["night_sessions"] if s["status"] == "RECORDING"]
        check(len(mm["recording_session"]) == 1 and mm["recording_session"][0]["mode"] == "MIC", "RECORDING 세션 저장(MIC)")

        # 아침 종료
        page2.click("#stopBtn")
        page2.wait_for_timeout(600)
        mm["bedside_hidden_after_stop"] = not page2.is_visible("#bedside")
        st2 = read_store(page2)
        done = [s for s in st2["night_sessions"] if s["status"] == "COMPLETED"]
        mm["stopped_session"] = done[-1] if done else None
        check(mm["bedside_hidden_after_stop"], "아침 종료 후 야간 화면 닫힘")
        check(len(done) == 1 and done[-1]["interruptReason"] == "USER_STOP" and done[-1]["endAt"] is not None, "세션 COMPLETED/USER_STOP")
        b_sess = [b for b in st2["event_buckets_10m"] if b["sessionId"] == done[-1]["id"]]
        mm["mic_buckets"] = len(b_sess)
        check(len(b_sess) >= 1 and b_sess[0]["bucketIndex"] == 0, "0번 10분 버킷 즉시 생성")
        mm["after_stop_result"] = page2.inner_text("#result")[:200]
        page2.screenshot(path=str(OUT / "mobile-after-mic.png"))

        # 중단(INTERRUPTED) 복구: 시작 → 새로고침
        page2.click("#startBtn")
        page2.wait_for_selector("#bedside:not([hidden])", timeout=6000)
        page2.wait_for_timeout(1600)
        page2.reload(wait_until="load")
        page2.wait_for_timeout(500)
        st2 = read_store(page2)
        inter = [s for s in st2["night_sessions"] if s["status"] == "INTERRUPTED"]
        mm["interrupted_sessions"] = inter
        mm["interrupted_ui"] = page2.inner_text("#result")
        mm["interrupted_toast"] = page2.inner_text("#toast") if page2.is_visible("#toast") else ""
        check(len(inter) == 1 and inter[0]["interruptReason"] == "PAGE_CLOSED", "새로고침 시 INTERRUPTED 복구")
        check("측정 중단됨 (화면 잠금/종료 가능)" in mm["interrupted_ui"], "중단 배지 표시")
        page2.screenshot(path=str(OUT / "mobile-interrupted.png"))

        # 실제 기록이 있을 때 예시 버튼 → 확인 대화상자 (취소하면 유지, 수락하면 교체)
        dlg_msgs = []
        page2.once("dialog", lambda d: (dlg_msgs.append(d.message), d.dismiss()))
        page2.click("#demoBtn")
        page2.wait_for_timeout(300)
        st2b = read_store(page2)
        mm["demo_confirm_msg"] = dlg_msgs[0] if dlg_msgs else ""
        mm["demo_confirm_kept_real"] = any(s["status"] == "INTERRUPTED" for s in st2b["night_sessions"])
        check(bool(dlg_msgs) and "실제 측정 기록" in dlg_msgs[0], "실제 기록 있으면 예시 채우기 확인")
        check(mm["demo_confirm_kept_real"], "확인 취소 시 실제 기록 유지 (덮어쓰지 않음)")
        page2.once("dialog", lambda d: d.accept())
        page2.click("#demoBtn")
        page2.wait_for_timeout(400)
        st2c = read_store(page2)
        mm["demo_confirm_accepted"] = all(s["mode"] == "DEMO" for s in st2c["night_sessions"]) and len(st2c["night_sessions"]) == 3
        check(mm["demo_confirm_accepted"], "확인 수락 시 예시로 교체")

        mm["console_errors"] = errs2["console"]
        mm["page_errors"] = errs2["pageerror"]
        ext2 = [u for u in errs2["requests"] if not (u.startswith(base) or u.startswith("data:"))]
        mm["external_requests"] = ext2
        check(not mm["console_errors"] and not mm["page_errors"], "마이크 모드 콘솔/페이지 오류 0")
        check(not ext2, "마이크 모드 외부 요청 0")
        ctx2.close()
        b2.close()

        # ================= C. 권한 거부 대체 경로 =================
        ctx3, page3, errs3 = new_page(b, 390, 844, mobile=True, init_script="""
          Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: {
            getUserMedia: function () { var e = new Error('denied'); e.name = 'NotAllowedError'; return Promise.reject(e); }
          }});
        """)
        page3.goto(base, wait_until="load")
        page3.wait_for_timeout(300)
        d = report["denied"]
        page3.click("#startBtn")
        page3.wait_for_timeout(500)
        d["mic_msg"] = page3.inner_text("#micMsg") if page3.is_visible("#micMsg") else ""
        d["fallback_visible"] = page3.is_visible("#micFallbackRow")
        check("마이크 권한이 거부됐어요" in d["mic_msg"] and "아침 자가 체크" in d["mic_msg"], "권한 거부 1줄 안내")
        check(d["fallback_visible"], "권한 거부 대체 버튼 표시")
        page3.screenshot(path=str(OUT / "mobile-mic-denied.png"))
        page3.click("#manualBtn")
        page3.wait_for_timeout(400)
        st3 = read_store(page3)
        d["manual_session"] = st3["night_sessions"][0] if st3 and st3["night_sessions"] else None
        d["morning_active"] = page3.locator("#morningBody .toggle").count()
        check(d["manual_session"] and d["manual_session"]["interruptReason"] == "MIC_DENIED", "대체 경로: 측정 없이 수동 세션")
        check(d["morning_active"] == 4, "대체 경로: 아침 자가 체크 4개 활성")
        page3.click('#morningBody .toggle[data-key="dryMouth"]')
        page3.wait_for_timeout(200)
        st3 = read_store(page3)
        d["manual_check"] = st3["morning_checks"][0] if st3["morning_checks"] else None
        check(d["manual_check"] and d["manual_check"]["dryMouth"] is True, "대체 경로: 아침 체크 저장")
        d["console_errors"] = errs3["console"]
        d["page_errors"] = errs3["pageerror"]
        ctx3.close()

        # ================= D. DESKTOP 1280x800 =================
        ctx4, page4, errs4 = new_page(b, 1280, 800, mobile=False)
        page4.goto(base, wait_until="load")
        page4.wait_for_timeout(400)
        dd = report["desktop"]
        dd["overflow_home"] = overflow(page4)
        check(dd["overflow_home"]["dw"] <= dd["overflow_home"]["iw"], "데스크톱 홈 가로 넘침 0px")
        page4.screenshot(path=str(OUT / "desktop-home.png"))
        page4.on("dialog", lambda x: x.accept())
        page4.click("#demoBtn")
        page4.wait_for_timeout(400)
        dd["overflow_demo"] = overflow(page4)
        check(dd["overflow_demo"]["dw"] <= dd["overflow_demo"]["iw"], "데스크톱 예시 후 가로 넘침 0px")
        page4.screenshot(path=str(OUT / "desktop-demo.png"))
        page4.screenshot(path=str(OUT / "desktop-demo-full.png"), full_page=True)
        # 데스크톱에서도 도와줘 + 응급 카드
        page4.click("#faqFab")
        page4.wait_for_timeout(200)
        page4.fill("#faqSearch", "119")
        page4.wait_for_timeout(150)
        dd["emergency_visible"] = page4.is_visible("#faqEmergency")
        page4.screenshot(path=str(OUT / "desktop-faq-emergency.png"))
        check(dd["emergency_visible"], "데스크톱 응급 카드")
        page4.keyboard.press("Escape")
        # 데스크톱 PDF
        page4.emulate_media(media="print")
        page4.wait_for_timeout(150)
        pdf2 = OUT / "report-a4-desktop.pdf"
        page4.pdf(path=str(pdf2), format="A4", print_background=True, prefer_css_page_size=True)
        pages4, text4, flat4 = pdf_pages(pdf2)
        dd["pdf_pages"] = pages4
        dd["pdf_forbidden"] = count_forbidden(flat4)
        check(pages4 == 1, "데스크톱 A4 PDF 1장")
        check(not dd["pdf_forbidden"], "데스크톱 PDF 금지어 0")
        page4.emulate_media(media="screen")
        dd["console_errors"] = errs4["console"]
        dd["page_errors"] = errs4["pageerror"]
        ext4 = [u for u in errs4["requests"] if not (u.startswith(base) or u.startswith("data:"))]
        dd["external_requests"] = ext4
        check(not dd["console_errors"] and not dd["page_errors"], "데스크톱 콘솔/페이지 오류 0")
        check(not ext4, "데스크톱 외부 요청 0")
        ctx4.close()
        b.close()

    srv.shutdown()
    report["ok"] = len(report["errors"]) == 0
    (OUT / "verify-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("ok", "errors")}, ensure_ascii=False, indent=1))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(run())
