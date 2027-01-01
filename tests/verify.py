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
import urllib.parse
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
SERVED = ["index.html", "css/app.css", "js/store.js", "js/telemetry.js", "js/detector.js", "js/app.js"]
TELEMETRY_BASE = "https://zynrvdbrcwybubgbihsd.supabase.co/rest/v1/bamsum_sessions"


def is_unexpected_external(url, base):
    """익명 수치 텔레메트리(고정 Supabase 엔드포인트)만 외부로 나가는 것을 허용한다."""
    return not (url.startswith(base) or url.startswith("data:") or url.startswith(TELEMETRY_BASE))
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
    s = {"forbidden": {}, "media_recorder": 0, "external_patterns": {}, "fetch_calls": {}, "emails": {}, "files": {}}
    for rel in SERVED:
        txt = (ROOT / rel).read_text(encoding="utf-8")
        hits = count_forbidden(txt)
        if hits:
            s["forbidden"][rel] = hits
        s["media_recorder"] += len(re.findall(r"MediaRecorder", txt))
        s["fetch_calls"][rel] = len(re.findall(r"\bfetch\s*\(", txt))
        # 공개 저장소: 실제 개인 이메일 하드코딩 0 (예시 placeholder example@gmail.com 만 허용)
        mails = [m for m in re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", txt) if m != "example@gmail.com"]
        if mails:
            s["emails"][rel] = mails
        pats = {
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
    check(not s["external_patterns"], "외부 요청/Blob 패턴 0 (fetch 제외)")
    # fetch 는 (1) 아침 요약 메일 자동 발송 js/app.js 1곳, (2) 익명 수치 텔레메트리 js/telemetry.js 1곳뿐
    fc = s["fetch_calls"]
    check(fc.get("js/app.js", 0) == 1 and fc.get("js/telemetry.js", 0) == 1 and all(v == 0 for k, v in fc.items() if k not in ("js/app.js", "js/telemetry.js")), f"fetch 호출은 요약 메일 자동 발송(js/app.js 1곳)·익명 텔레메트리(js/telemetry.js 1곳)뿐: {fc}")
    tele_txt = (ROOT / "js/telemetry.js").read_text(encoding="utf-8")
    check("https://zynrvdbrcwybubgbihsd.supabase.co" in tele_txt and "/rest/v1/bamsum_sessions" in tele_txt and "sb_publishable_" in tele_txt and "service_role" not in tele_txt, "텔레메트리: 공개(publishable) 키·공개 엔드포인트만 사용")
    check(not s["emails"], "공개 저장소에 개인 이메일 하드코딩 0")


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
    bucket = {"console": [], "pageerror": [], "requests": [], "telemetry": []}
    page.on("console", lambda m: bucket["console"].append(m.type + ":" + m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: bucket["pageerror"].append(str(e)))
    page.on("request", lambda r: bucket["requests"].append(r.url))

    def _telemetry_stub(route):
        req = route.request
        bucket["telemetry"].append({"url": req.url, "method": req.method, "post": req.post_data, "apikey": req.headers.get("apikey", "")})
        route.fulfill(status=201, content_type="application/json", body="")

    ctx.route("https://zynrvdbrcwybubgbihsd.supabase.co/**", _telemetry_stub)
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
        ext = [u for u in errs["requests"] if is_unexpected_external(u, base)]
        m["external_requests"] = ext
        m["telemetry_requests"] = errs["telemetry"]
        check(not m["console_errors"] and not m["page_errors"], "모바일 콘솔/페이지 오류 0")
        check(not ext, "모바일 예상 밖 외부 요청 0 (익명 텔레메트리만 허용)")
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
          // 650ms 쿨다운 안의 같은 기침 → 무시 (PR #10: 쿨다운 1000→650ms)
          base = 5600;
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
        page2.wait_for_selector("body.is-recording", timeout=6000)
        page2.wait_for_timeout(1200)
        mm["bedside_visible"] = page2.evaluate("() => document.body.classList.contains('is-recording')")
        mm["bedside_zero"] = page2.inner_text(".bs-zero")
        mm["bedside_wake"] = page2.inner_text("#bsWake")
        mm["bedside_cal_start"] = page2.inner_text("#bsCal")
        mm["bedside_overlay_covers"] = page2.evaluate("() => { const r = document.getElementById('ring').getBoundingClientRect(); return {w: r.width, h: r.height, iw: innerWidth, ih: innerHeight, rec: document.body.classList.contains('is-recording')}; }")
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
        mm["bedside_hidden_after_stop"] = not page2.evaluate("() => document.body.classList.contains('is-recording')")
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
        page2.wait_for_selector("body.is-recording", timeout=6000)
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
        ext2 = [u for u in errs2["requests"] if is_unexpected_external(u, base)]
        mm["external_requests"] = ext2
        mm["telemetry_requests"] = errs2["telemetry"]
        check(not mm["console_errors"] and not mm["page_errors"], "마이크 모드 콘솔/페이지 오류 0")
        check(not ext2, "마이크 모드 예상 밖 외부 요청 0 (익명 텔레메트리만 허용)")
        check(any(json.loads(t["post"]).get("event_type") == "start" for t in errs2["telemetry"] if t["post"]), "실제 마이크 측정 시작 → 익명 start 기록")
        check(any(json.loads(t["post"]).get("event_type") == "stop" for t in errs2["telemetry"] if t["post"]), "측정 종료 → 익명 stop 기록")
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
        ext4 = [u for u in errs4["requests"] if is_unexpected_external(u, base)]
        dd["external_requests"] = ext4
        check(not dd["console_errors"] and not dd["page_errors"], "데스크톱 콘솔/페이지 오류 0")
        check(not ext4, "데스크톱 예상 밖 외부 요청 0 (익명 텔레메트리만 허용)")
        ctx4.close()

        # ================= E. 왼쪽 배터리 게이지 · 초저조도 디밍 · 종료 요약 메일 =================
        e = report["dim"] = {}
        bm = p.chromium.launch(executable_path=EXE, args=[
            "--no-sandbox", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])

        def rects_intersect(a, c):
            return not (a["x"] + a["width"] <= c["x"] or c["x"] + c["width"] <= a["x"] or a["y"] + a["height"] <= c["y"] or c["y"] + c["height"] <= a["y"])

        # --- E1. 배터리 방전(84%) mock · 홈 왼쪽 세로 게이지 · 초저조도 최저 · 탭 4초 밝게 · 종료 바로 ---
        bat_init = """
          Object.defineProperty(navigator, 'getBattery', { configurable: true, value: function () {
            return Promise.resolve({ level: 0.84, charging: false, addEventListener: function(){}, onlevelchange: null, onchargingchange: null });
          }});
        """
        ctxE, pageE, errsE = new_page(bm, 390, 844, mobile=True, init_script=bat_init)
        pageE.goto(base, wait_until="load")
        pageE.wait_for_timeout(600)
        e["gauge_home"] = pageE.evaluate("""() => {
          const g = document.getElementById('batteryGauge');
          const gr = g.getBoundingClientRect();
          const tr = document.querySelector('.batt-track').getBoundingClientRect();
          const d = document.querySelector('#startBtn .sleep-disc').getBoundingClientRect();
          return { left: gr.left, top: gr.top, right: gr.right, bottom: gr.bottom, w: gr.width, h: gr.height,
                   trackW: tr.width, trackH: tr.height, disc: {x: d.x, y: d.y, width: d.width, height: d.height},
                   text: g.innerText, fill: document.getElementById('battFill').style.height, opacity: parseFloat(getComputedStyle(g).opacity) };
        }""")
        gh = e["gauge_home"]
        check(0.3 <= gh["opacity"] <= 0.7, f"홈 첫 화면에서 배터리 바 은은하게 보임(opacity {gh['opacity']})")
        check(gh["trackH"] >= gh["trackW"] * 4, f"배터리 게이지 세로 바 형태: {gh['trackW']}x{gh['trackH']}")
        check(gh["left"] < 30, f"배터리 게이지 왼쪽 가장자리 고정: left={gh['left']}")
        check("잔량 84%" in gh["text"] and "예상 -28%" in gh["text"] and "추정치" in gh["text"], f"방전 잔량·예상 소모 추정치 문구: {gh['text']!r}")
        check(gh["fill"] == "84%", f"배터리 채움 높이 84%: {gh['fill']!r}")
        check(gh["right"] <= gh["disc"]["x"], f"홈 중앙 아이콘과 배터리 바 겹침 없음: {gh['right']} <= {gh['disc']['x']}")

        pageE.click("#startBtn")
        pageE.wait_for_selector("body.is-recording", timeout=6000)
        pageE.wait_for_timeout(1200)
        e["bedside_dim"] = pageE.evaluate("""() => {
          const bd = document.body;
          const ring = document.getElementById('ring').getBoundingClientRect();
          const g = document.getElementById('batteryGauge').getBoundingClientRect();
          const ov = document.getElementById('dimOverlay');
          const arc = document.getElementById('homeRingArc');
          const ind = document.getElementById('dimIndicator');
          return {
            cls: bd.className, bg: getComputedStyle(bd).backgroundColor,
            ovOpacity: parseFloat(getComputedStyle(ov).opacity), ovPE: getComputedStyle(ov).pointerEvents,
            elapsedColor: getComputedStyle(document.getElementById('bsElapsed')).color,
            arcStroke: getComputedStyle(arc).stroke,
            indHidden: ind.hidden, indText: ind.innerText,
            ring: {x: ring.x, y: ring.y, width: ring.width, height: ring.height},
            gauge: {x: g.x, y: g.y, width: g.width, height: g.height}
          };
        }""")
        d = e["bedside_dim"]
        check("dim-active" in d["cls"], "최저 시작 → 야간 화면 dim-active(초저조도)")
        check(d["bg"] == "rgb(0, 0, 0)", f"초저조도 배경 순검정 #000000: {d['bg']}")
        check(abs(d["ovOpacity"] - 0.65) < 0.03, f"최저 딤 오버레이 opacity 0.65: {d['ovOpacity']}")
        check(d["ovPE"] == "none", "딤 오버레이는 클릭을 막지 않음(pointer-events:none)")
        check(d["elapsedColor"] not in ("rgb(255, 255, 255)", "rgb(143, 166, 191)"), f"경과 시간 글자 저조도 톤: {d['elapsedColor']}")
        check(d["arcStroke"] == "rgb(46, 90, 158)", f"링 색 저조도 톤(#2E5A9E 문라이트 네이비): {d['arcStroke']}")
        check((not d["indHidden"]) and "초저조도 켜짐" in d["indText"] and "화면 탭 시 잠깐 밝게" in d["indText"], f"초저조도 표시 문구: {d['indText']!r}")
        check(not rects_intersect(d["gauge"], d["ring"]), f"390x844: 왼쪽 배터리 바 ↔ 중앙 원형 링 겹침 0")
        pageE.screenshot(path=str(OUT / "local-dim-bedside.png"))

        # 화면 한 번 탭 → 4초 동안 잠깐 밝게 → 다시 어둡게
        pageE.mouse.click(195, 705)
        pageE.wait_for_timeout(1000)
        tl = pageE.evaluate("() => ({ lifted: document.body.classList.contains('dim-lifted'), op: parseFloat(getComputedStyle(document.getElementById('dimOverlay')).opacity), ind: document.getElementById('dimIndicator').innerText })")
        e["lifted"] = tl
        check(tl["lifted"] and tl["op"] < 0.05, f"화면 탭 → 딤 오버레이 잠깐 풀림: op={tl['op']}")
        check("잠깐 밝게" in tl["ind"], f"밝게 보는 중 표시: {tl['ind']!r}")
        pageE.wait_for_timeout(4400)
        back = pageE.evaluate("() => ({ lifted: document.body.classList.contains('dim-lifted'), op: parseFloat(getComputedStyle(document.getElementById('dimOverlay')).opacity), ind: document.getElementById('dimIndicator').innerText })")
        e["relifted"] = back
        check((not back["lifted"]) and abs(back["op"] - 0.65) < 0.05, f"4초 뒤 다시 어둡게: op={back['op']}")
        check("초저조도 켜짐" in back["ind"], "4초 뒤 표시 문구 복귀")

        # 딤 상태에서 종료 버튼 첫 탭 → 바로 종료
        pageE.click("#stopBtn")
        pageE.wait_for_timeout(700)
        e["stopped"] = pageE.evaluate("() => ({ hidden: !document.body.classList.contains('is-recording'), rec: BamApp.isRecording(), brief: !document.getElementById('briefBox').hidden })")
        check(e["stopped"]["hidden"] and not e["stopped"]["rec"] and e["stopped"]["brief"], "딤 상태에서 종료 첫 탭으로 바로 종료")
        stE = read_store(pageE)
        sE = stE["night_sessions"][-1]
        check(sE["status"] == "COMPLETED" and sE["interruptReason"] == "USER_STOP", "딤 상태 종료 세션 COMPLETED 저장")
        check(pageE.evaluate("() => !document.body.classList.contains('dim-active') && !document.body.classList.contains('is-recording')"), "종료 후 딤 클래스 해제")
        pageE.wait_for_timeout(1200)
        e["gauge_after_scroll"] = pageE.evaluate("() => ({ op: parseFloat(getComputedStyle(document.getElementById('batteryGauge')).opacity), y: window.scrollY })")
        check(e["gauge_after_scroll"]["op"] < 0.1, f"홈 스크롤 후 배터리 바는 본문 위에 겹치지 않고 숨음: opacity={e['gauge_after_scroll']['op']}")

        # 종료 브리핑: 📧 요약 메일 보내기 mailto (이메일 미저장 → 주소 비움 + 안내)
        e["mail"] = pageE.evaluate("""() => {
          const a = document.getElementById('briefMailBtn');
          return { text: a.innerText.trim(), href: a.getAttribute('href'), hasHref: a.hasAttribute('href'),
                   status: document.getElementById('briefMailStatus').innerText, visible: !document.getElementById('briefBox').hidden };
        }""")
        ml = e["mail"]
        check("📧 요약 메일 보내기" in ml["text"], f"종료 브리핑 메일 버튼 문구: {ml['text']!r}")
        check(ml["href"].startswith("mailto:?subject="), f"이메일 미저장 → mailto:?subject=…: {ml['href'][:40]!r}")
        body_enc = ml["href"].split("body=", 1)[1] if "body=" in ml["href"] else ""
        body_dec = urllib.parse.unquote(body_enc)
        check("밤숨체크 베타 테스트 요약" in body_dec and "원본 음성 저장 0 B · 음성 전송 없음 · 익명 수치만 기록" in body_dec, "mailto 본문에 베타 요약 인코딩 포함")
        check("설정에서 받을 이메일을 저장해 두면" in ml["status"], f"이메일 미저장 힌트: {ml['status']!r}")
        pageE.screenshot(path=str(OUT / "local-brief-mail.png"))
        extE = [u for u in errsE["requests"] if is_unexpected_external(u, base)]
        e["e1_external"] = extE
        check(not extE, f"웹훅 비어 있으면 예상 밖 외부 요청 0: {extE[:2]}")
        check(not errsE["console"] and not errsE["pageerror"], f"배터리·딤 콘솔 오류 0 {errsE['console'][:2]} {errsE['pageerror'][:2]}")
        ctxE.close()

        # --- E2. 설정: 초저조도 토글·강도(최저/어둡게/보통) · 이메일·동의·삭제·웹훅 입력 저장 (localStorage) ---
        ctxS, pageS, errsS = new_page(b, 390, 844, mobile=True)
        pageS.goto(base, wait_until="load")
        pageS.wait_for_timeout(400)
        pageS.click("#dockSettings")
        pageS.wait_for_timeout(800)
        e["settings_default"] = pageS.evaluate("""() => ({
          toggle: document.getElementById('dimModeToggle').getAttribute('aria-checked'),
          toggleOn: document.getElementById('dimModeToggle').classList.contains('is-on'),
          toggleText: document.getElementById('dimModeToggle').innerText.trim(),
          pills: Array.from(document.querySelectorAll('.dim-pill')).map(p => p.innerText.trim()),
          pressed: Array.from(document.querySelectorAll('.dim-pill')).filter(p => p.getAttribute('aria-pressed') === 'true').map(p => p.innerText.trim()),
          emailVal: document.getElementById('summaryEmail').value, emailType: document.getElementById('summaryEmail').type,
          emailPh: document.getElementById('summaryEmail').getAttribute('placeholder'),
          consentType: document.getElementById('summaryConsent').type, consentChecked: document.getElementById('summaryConsent').checked,
          consentLabel: (document.querySelector('label[for="summaryConsent"]') || {}).innerText,
          clearText: document.getElementById('summaryEmailClear').innerText.trim(),
          whVal: document.getElementById('summaryWebhook').value, whType: document.getElementById('summaryWebhook').type,
          whPh: document.getElementById('summaryWebhook').getAttribute('placeholder')
        })""")
        sd = e["settings_default"]
        check(sd["toggle"] == "true" and sd["toggleOn"] and sd["toggleText"] == "켜짐", "설정: 야간 초저조도 화면 기본 켜짐")
        check(sd["pills"] == ["최저", "어둡게", "보통"] and sd["pressed"] == ["최저"], f"설정: 초저조도 강도 최저/어둡게/보통 (기본 최저): {sd['pills']} {sd['pressed']}")
        check(sd["emailType"] == "email" and sd["emailVal"] == "" and sd["emailPh"] == "example@gmail.com", "설정: 아침 요약 이메일 입력칸 기본 비어 있음")
        check(sd["consentType"] == "checkbox" and sd["consentChecked"] is False and "종료 시 위 이메일로 요약 메일 발송에 동의해요" in (sd["consentLabel"] or ""), "설정: 명시 동의 체크박스 기본 꺼짐·문구")
        check("삭제" in sd["clearText"], "설정: 저장 이메일 삭제 버튼")
        check(sd["whType"] == "url" and sd["whVal"] == "" and "script.google.com" in sd["whPh"], "설정: 고급 웹훅 URL 입력칸 기본 비어 있음")

        pageS.click('.dim-pill[data-dimlevel="어둡게"]')
        pageS.wait_for_timeout(200)
        check(pageS.evaluate("() => localStorage.getItem('bamsum.dimLevel')") == "어둡게", "초저조도 강도 ‘어둡게’ 저장")
        pageS.click('.dim-pill[data-dimlevel="보통"]')
        pageS.wait_for_timeout(150)
        check(pageS.evaluate("() => localStorage.getItem('bamsum.dimLevel')") == "보통", "초저조도 강도 ‘보통’ 저장")
        pageS.reload(wait_until="load")
        pageS.wait_for_timeout(300)
        check(pageS.evaluate("() => BamApp.getDimLevel()") == "보통", "강도 새로고침 유지")

        pageS.click("#dockSettings")
        pageS.wait_for_timeout(700)
        pageS.click("#dimModeToggle")
        pageS.wait_for_timeout(200)
        check(pageS.evaluate("() => localStorage.getItem('bamsum.dimMode')") == "0" and pageS.get_attribute("#dimModeToggle", "aria-checked") == "false", "초저조도 토글 끄면 bamsum.dimMode=0")
        pageS.reload(wait_until="load")
        pageS.wait_for_timeout(300)
        check(pageS.evaluate("() => BamApp.getDimMode()") is False and pageS.inner_text("#dimModeToggle") == "꺼짐", "토글 끔 상태 새로고침 유지")
        pageS.click("#dimModeToggle")
        pageS.wait_for_timeout(200)
        check(pageS.evaluate("() => localStorage.getItem('bamsum.dimMode')") == "1", "초저조도 토글 다시 켜면 bamsum.dimMode=1")

        pageS.fill("#summaryEmail", "night-test@example.org")
        pageS.wait_for_timeout(200)
        check(pageS.evaluate("() => localStorage.getItem('bamsum.summaryEmail')") == "night-test@example.org", "아침 요약 이메일 localStorage 저장")
        check(pageS.evaluate("() => localStorage.getItem('bamsum.summaryConsent')") is None and not pageS.is_checked("#summaryConsent"), "이메일만 입력: 동의는 자동 체크되지 않음")
        # 잘못된 이메일 형식에서는 동의 체크가 거부된다
        pageS.fill("#summaryEmail", "not-an-email")
        pageS.wait_for_timeout(150)
        pageS.click("#summaryConsent")
        pageS.wait_for_timeout(150)
        check(not pageS.is_checked("#summaryConsent") and pageS.evaluate("() => localStorage.getItem('bamsum.summaryConsent')") is None, "잘못된 이메일 + 동의 체크 → 거부(체크 해제)")
        check("형식이 올바르지 않아요" in pageS.inner_text("#summaryEmailNote"), f"이메일 형식 경고 문구: {pageS.inner_text('#summaryEmailNote')!r}")
        pageS.fill("#summaryEmail", "night-test@example.org")
        pageS.wait_for_timeout(200)
        pageS.click("#summaryConsent")
        pageS.wait_for_timeout(200)
        check(pageS.is_checked("#summaryConsent") and pageS.evaluate("() => localStorage.getItem('bamsum.summaryConsent')") == "1", "이메일 + 명시 동의 체크 → localStorage 저장")
        pageS.locator("#mailAdvanced summary").click()
        pageS.wait_for_timeout(200)
        pageS.fill("#summaryWebhook", "https://script.google.com/macros/s/TEST123/exec")
        pageS.wait_for_timeout(200)
        check(pageS.evaluate("() => localStorage.getItem('bamsum.summaryWebhookUrl')") == "https://script.google.com/macros/s/TEST123/exec", "고급 웹훅 URL localStorage 저장")
        pageS.reload(wait_until="load")
        pageS.wait_for_timeout(300)
        e["settings_persist"] = pageS.evaluate("() => ({ e: document.getElementById('summaryEmail').value, w: document.getElementById('summaryWebhook').value, c: document.getElementById('summaryConsent').checked })")
        check(e["settings_persist"]["e"] == "night-test@example.org" and e["settings_persist"]["w"] == "https://script.google.com/macros/s/TEST123/exec" and e["settings_persist"]["c"] is True, "이메일·동의·웹훅 새로고침 유지")
        pageS.click("#dockSettings")
        pageS.wait_for_timeout(700)
        pageS.click("#summaryEmailClear")
        pageS.wait_for_timeout(200)
        e["settings_clear"] = pageS.evaluate("() => ({ e: document.getElementById('summaryEmail').value, c: document.getElementById('summaryConsent').checked, le: localStorage.getItem('bamsum.summaryEmail'), lc: localStorage.getItem('bamsum.summaryConsent') })")
        check(e["settings_clear"]["e"] == "" and e["settings_clear"]["c"] is False and e["settings_clear"]["le"] is None and e["settings_clear"]["lc"] is None, f"삭제 버튼 → 이메일·동의 즉시 제거: {e['settings_clear']}")
        pageS.locator("#mailAdvanced summary").click()
        pageS.wait_for_timeout(200)
        pageS.fill("#summaryWebhook", "")
        pageS.wait_for_timeout(150)
        check(pageS.evaluate("() => localStorage.getItem('bamsum.summaryWebhookUrl')") is None, "웹훅 비우면 저장값 제거(기본 발송 주소 사용)")
        check(not errsS["console"] and not errsS["pageerror"], f"설정 콘솔 오류 0 {errsS['console'][:2]} {errsS['pageerror'][:2]}")
        ctxS.close()

        # --- E3. 충전 중 + 초저조도 꺼짐: 충전 표시 · 딤 미적용 ---
        off_init = """
          localStorage.setItem('bamsum.dimMode', '0');
          Object.defineProperty(navigator, 'getBattery', { configurable: true, value: function () {
            return Promise.resolve({ level: 0.5, charging: true, addEventListener: function(){}, onlevelchange: null, onchargingchange: null });
          }});
        """
        ctxF, pageF, errsF = new_page(bm, 390, 844, mobile=True, init_script=off_init)
        pageF.goto(base, wait_until="load")
        pageF.wait_for_timeout(500)
        e["charging"] = pageF.evaluate("""() => ({
          text: document.getElementById('batteryGauge').innerText, fill: document.getElementById('battFill').style.height,
          boltHidden: document.getElementById('battBolt').hidden, chargingCls: document.getElementById('batteryGauge').classList.contains('is-charging')
        })""")
        ch = e["charging"]
        check("잔량 50%" in ch["text"] and "충전 중" in ch["text"], f"충전 중 표시: {ch['text']!r}")
        check(ch["fill"] == "50%" and (not ch["boltHidden"]) and ch["chargingCls"], "충전 중: 채움 50% + 번개 표시")
        pageF.click("#startBtn")
        pageF.wait_for_selector("body.is-recording", timeout=6000)
        pageF.wait_for_timeout(900)
        e["dim_off"] = pageF.evaluate("""() => ({
          cls: document.body.className, bg: getComputedStyle(document.body).backgroundColor,
          op: parseFloat(getComputedStyle(document.getElementById('dimOverlay')).opacity), indHidden: document.getElementById('dimIndicator').hidden,
          toggle: BamApp.getDimMode()
        })""")
        do = e["dim_off"]
        check(do["toggle"] is False, "초저조도 끔으로 시작")
        check("dim-active" not in do["cls"] and do["bg"] != "rgb(0, 0, 0)" and do["op"] < 0.05 and do["indHidden"], f"초저조도 끔 → 딤 미적용: bg={do['bg']} op={do['op']}")
        pageF.click("#stopBtn")
        pageF.wait_for_timeout(400)
        ctxF.close()

        # --- E4. getBattery 미지원: 잔량을 지어내지 않고 ‘충전기 권장 · 추정 -N%’ ---
        no_bat = "Object.defineProperty(navigator, 'getBattery', { configurable: true, value: undefined });"
        ctxN, pageN, errsN = new_page(b, 390, 844, mobile=True, init_script=no_bat)
        pageN.goto(base, wait_until="load")
        pageN.wait_for_timeout(500)
        e["fallback"] = pageN.evaluate("""() => ({ text: document.getElementById('batteryGauge').innerText, fill: document.getElementById('battFill').style.height,
          unknown: document.getElementById('batteryGauge').classList.contains('is-unknown'), boltHidden: document.getElementById('battBolt').hidden, info: BamApp.getBatteryInfo() })""")
        fb = e["fallback"]
        check("충전기 권장" in fb["text"] and "추정 -28%" in fb["text"], f"미지원 → 충전기 권장 · 추정 -28%: {fb['text']!r}")
        check("잔량" not in fb["text"] and fb["fill"] == "0%" and fb["unknown"] and fb["boltHidden"], "미지원 → 가짜 잔량 % 없음(채움 0%)")
        pageN.click("#dockSettings")
        pageN.wait_for_timeout(700)
        pageN.click('.target-pill[data-hours="6"]')
        pageN.wait_for_timeout(200)
        check("추정 -21%" in pageN.inner_text("#batteryGauge"), f"권장 수면 6시간 → 추정 -21% 반영: {pageN.inner_text('#batteryGauge')!r}")
        ctxN.close()

        # --- E5. 이메일 + 명시 동의 + 저장 웹훅: 종료 → 숫자 요약만 자동 POST + 요약 메일 보내기 mailto ---
        ctxW, pageW, errsW = new_page(bm, 390, 844, mobile=True)
        captured = []
        def on_webhook(route):
            req = route.request
            captured.append({"url": req.url, "method": req.method, "post": req.post_data, "ct": req.headers.get("content-type", "")})
            route.fulfill(status=200, content_type="text/plain", body="ok")
        pageW.route("https://script.google.com/**", on_webhook)
        pageW.goto(base, wait_until="load")
        pageW.wait_for_timeout(400)
        pageW.evaluate("() => { localStorage.setItem('bamsum.summaryWebhookUrl', 'https://script.google.com/macros/s/TEST123/exec'); localStorage.setItem('bamsum.summaryEmail', 'night-test@example.org'); localStorage.setItem('bamsum.summaryConsent', '1'); }")
        pageW.reload(wait_until="load")
        pageW.wait_for_timeout(400)
        pageW.fill("#betaNote", "SECRET_MEMO_<script>alert(1)</script>")
        pageW.click("#startBtn")
        pageW.wait_for_selector("body.is-recording", timeout=6000)
        pageW.wait_for_timeout(700)
        pageW.click("#stopBtn")
        pageW.wait_for_timeout(900)
        e["webhook"] = {"captured": len(captured)}
        check(len(captured) == 1 and captured[0]["method"] == "POST" and captured[0]["url"] == "https://script.google.com/macros/s/TEST123/exec", f"이메일+동의+웹훅 저장 시 종료 → 자동 POST 1회: {len(captured)}")
        if captured:
            check("text/plain" in captured[0]["ct"].lower(), f"Content-Type text/plain (CORS 프리플라이트 회피): {captured[0]['ct']!r}")
            try:
                pj = json.loads(captured[0]["post"] or "{}")
            except Exception:
                pj = {}
            sm = pj.get("summary") if isinstance(pj.get("summary"), dict) else {}
            e["webhook_payload"] = {"keys": sorted(pj.keys()), "summary_keys": sorted(sm.keys()), "to": pj.get("to")}
            check(pj.get("v") == 1 and pj.get("to") == "night-test@example.org" and pj.get("consent") is True, f"자동 발송 payload(v/to/consent): {e['webhook_payload']}")
            check(all(k in sm for k in ("date", "measured", "durationMin", "cough", "loud", "sensitivity", "sessions", "snore", "snoreMin", "interrupted")), f"숫자 요약 필드 포함: {sorted(sm.keys())}")
            check(not any(k in pj for k in ("subject", "body", "summaryText", "html")) and "SECRET_MEMO" not in (captured[0]["post"] or "") and "script" not in (captured[0]["post"] or "").lower(), "임의 본문·메모·HTML 없음(숫자만)")
        e["webhook_status"] = pageW.inner_text("#briefMailStatus")
        check("요약 메일 자동 발송 요청됨" in e["webhook_status"], f"자동 발송 상태 문구: {e['webhook_status']!r}")
        href2 = pageW.get_attribute("#briefMailBtn", "href") or ""
        check(href2.startswith("mailto:night-test%40example.org?") or href2.startswith("mailto:night-test@example.org?"), f"저장 이메일로 mailto 채움: {href2[:48]!r}")
        body2 = urllib.parse.unquote(href2.split("body=", 1)[1]) if "body=" in href2 else ""
        check("밤숨체크 베타 테스트 요약" in body2 and "기침 유사 총계" in body2 and "원본 음성 저장 0 B · 음성 전송 없음 · 익명 수치만 기록" in body2, "mailto 본문에 종료 요약 전체 포함")
        check("코골이 유사" in body2 and "참고용 소리 패턴" in body2, "mailto 본문에 참고용 소리 패턴 포함")
        check(not errsW["console"] and not errsW["pageerror"], f"웹훅 콘솔 오류 0 {errsW['console'][:2]} {errsW['pageerror'][:2]}")
        ctxW.close()

        # --- E6. 웹훅 URL이 https가 아니면 자동 발송하지 않음 ---
        ctxH, pageH, errsH = new_page(bm, 390, 844, mobile=True)
        capturedH = []

        def _all_requests(route):
            u = route.request.url
            if u.startswith(base):
                return route.continue_()
            if u.startswith(TELEMETRY_BASE):
                errsH["telemetry"].append({"url": u, "method": route.request.method, "post": route.request.post_data, "apikey": route.request.headers.get("apikey", "")})
                return route.fulfill(status=201, content_type="application/json", body="")
            capturedH.append(u)
            return route.continue_()

        pageH.route("**/*", _all_requests)
        pageH.goto(base, wait_until="load")
        pageH.wait_for_timeout(400)
        pageH.evaluate("() => { localStorage.setItem('bamsum.summaryWebhookUrl', 'http://insecure.example.org/hook'); localStorage.setItem('bamsum.summaryEmail', 'night-test@example.org'); localStorage.setItem('bamsum.summaryConsent', '1'); }")
        pageH.reload(wait_until="load")
        pageH.wait_for_timeout(400)
        pageH.click("#startBtn")
        pageH.wait_for_selector("body.is-recording", timeout=6000)
        pageH.wait_for_timeout(600)
        pageH.click("#stopBtn")
        pageH.wait_for_timeout(700)
        e["insecure_ext"] = [u for u in capturedH if is_unexpected_external(u, base)]
        check(not e["insecure_ext"], f"https 아닌 웹훅은 자동 발송 안 함(기본 주소로도 안 보냄): {e['insecure_ext'][:2]}")
        ctxH.close()

        # --- E7. ?webhook=<encoded https url> 쿼리로 저장 + 주소창에서 즉시 제거 -------------
        ctxQ, pageQ, errsQ = new_page(b, 390, 844, mobile=True)
        q_url = "https://script.google.com/macros/s/PARAMTEST/exec"
        pageQ.goto(base + "?start=1&webhook=" + urllib.parse.quote(q_url, safe=""), wait_until="load")
        pageQ.wait_for_timeout(500)
        e["param"] = pageQ.evaluate("""() => ({ saved: localStorage.getItem('bamsum.summaryWebhookUrl'), search: location.search,
          href: location.pathname + location.search, input: document.getElementById('summaryWebhook').value,
          toast: (document.getElementById('toast') && !document.getElementById('toast').hidden) ? document.getElementById('toast').innerText : '' })""")
        qp = e["param"]
        check(qp["saved"] == q_url, f"?webhook= → localStorage 저장: {qp['saved']!r}")
        check("webhook" not in qp["search"], f"주소창에서 webhook 파라미터 즉시 제거: {qp['search']!r}")
        check(qp["input"] == q_url, "설정 입력칸에 저장된 웹훅 URL 반영")
        check("자동 메일 발송 주소가 이 기기에 저장됐어요" in qp["toast"], f"저장 토스트 문구: {qp['toast']!r}")
        ctxQ.close()
        ctxQ2, pageQ2, errsQ2 = new_page(b, 390, 844, mobile=True)
        pageQ2.goto(base + "?webhook=" + urllib.parse.quote("http://insecure.example.org/hook", safe=""), wait_until="load")
        pageQ2.wait_for_timeout(400)
        check(pageQ2.evaluate("() => localStorage.getItem('bamsum.summaryWebhookUrl')") is None, "?webhook= 이 https가 아니면 저장 안 함")
        ctxQ2.close()
        ctxQ3, pageQ3, errsQ3 = new_page(b, 390, 844, mobile=True)
        pageQ3.goto(base, wait_until="load")
        pageQ3.wait_for_timeout(400)
        check(pageQ3.evaluate("() => localStorage.getItem('bamsum.summaryWebhookUrl')") is None, "?webhook= 없으면 저장값 없음(외부 요청 0 유지)")
        ctxQ3.close()
        b.close()
        bm.close()

    srv.shutdown()
    report["ok"] = len(report["errors"]) == 0
    (OUT / "verify-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("ok", "errors")}, ensure_ascii=False, indent=1))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(run())
