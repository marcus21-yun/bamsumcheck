#!/usr/bin/env python3
"""밤숨체크 PR #9 검증 — 선택 이메일 + 명시 동의 + 종료 시 아침 요약 메일 자동 발송
- 정적: 기본 발송 주소(앱스 스크립트 /exec) · 고정 제목/템플릿 Code.gs · 개인 이메일 0 · 프라이버시 문구
- Code.gs 단위( GAS 서비스 mock ): 동의·이메일 검증·2KB 상한·5분 rate limit·하루 상한·숫자만 고정 템플릿
- UI/E2E (Playwright):
  ① 이메일 없음 → 메일 요청 0   ② 이메일만(동의 없음) → 요청 0   ③ 이메일+동의 → 종료 시 1회 POST(숫자만)
  ④ 삭제 버튼 → 이메일·동의 즉시 제거, 이후 요청 0   ⑤ 잘못된 이메일·빈 이메일 동의 거부   ⑥ 주소 변경 시 동의 초기화
  ⑦ 375×667 / 390×844 가로 넘침 0 · 콘솔 오류 0 · 홈 1줄 안내 → 설정 이동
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

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "shots"
OUT.mkdir(parents=True, exist_ok=True)
EXE = os.environ.get("BAM_CHROME")
FORBIDDEN = ["진단", "처방", "치료", "확진", "판정", "완치", "의료기기", "수면무호흡", "질환", "환자", "스크리닝", "위험군 판별"]
FILES = ["index.html", "css/app.css", "js/store.js", "js/telemetry.js", "js/detector.js", "js/app.js"]
TELEMETRY_BASE = "https://zynrvdbrcwybubgbihsd.supabase.co/rest/v1/bamsum_sessions"
CODEGS = ROOT / "apps-script/bamsumcheck-summary-mailer/Code.gs"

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
    check(not hits, f"금지어 0: {rel}")
    mails = [m for m in re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", t) if m != "example@gmail.com"]
    check(not mails, f"개인 이메일 하드코딩 0: {rel}")

html = (ROOT / "index.html").read_text(encoding="utf-8")
appjs = (ROOT / "js/app.js").read_text(encoding="utf-8")
m = re.search(r"var SUMMARY_MAIL_ENDPOINT = '([^']+)'", appjs)
endpoint = m.group(1) if m else ""
check(bool(re.match(r"^https://script\.google\.com/macros/s/[A-Za-z0-9_-]+/exec$", endpoint)), f"기본 발송 주소 /exec 상수: {endpoint[:52]}…")
check("아침 요약 받을 이메일(선택)" in html and 'id="summaryEmail"' in html, "설정: 아침 요약 받을 이메일(선택) 입력칸")
check('id="summaryConsent"' in html and "종료 시 위 이메일로 요약 메일 발송에 동의해요" in html, "설정: 명시 동의 체크박스 문구")
check('id="summaryEmailClear"' in html and "삭제" in html.split('id="summaryEmailClear"')[1][:60], "설정: 이메일 삭제 버튼")
check('id="emailHintBtn"' in html and "아침 요약 메일 받기 (선택)" in html, "홈 첫 화면 1줄 안내 링크")
check("음성 녹음·전송 없음 · 익명 수치만 기록 · 이메일 입력 시에만 종료 요약 발송" in html, "프라이버시 문구 정직 업데이트")
check("이메일 입력 시에만 종료 요약 발송" in html.split('class="foot-meta"')[1][:260], "푸터 프라이버시 문구 반영")
check("validSummaryEmail(email)" in appjs and "savedSummaryConsent()" in appjs and "SUMMARY_MAIL_ENDPOINT" in appjs, "클라이언트: 이메일·동의·기본 주소 확인")
check("maxlength=\"120\"" in html and "autocomplete=\"off\"" in html, "이메일 입력 길이·자동완성 제한")

code = CODEGS.read_text(encoding="utf-8")
check("var SUBJECT = '[밤숨체크] 오늘 아침 수면 소리 요약';" in code, "Code.gs: 고정 제목")
check("d.consent !== true" in code and "EMAIL_RE.test(to)" in code and "MAX_PAYLOAD_BYTES = 2048" in code, "Code.gs: 서버측 동의·이메일·크기 검증")
check("PER_ADDRESS_COOLDOWN_SEC = 300" in code and "CacheService.getScriptCache()" in code and "DAILY_CAP = 90" in code, "Code.gs: 주소별 5분·하루 상한")
check("[참고용 소리 패턴 · 의료 진단 아님]" in code and "코골이 유사" in code and "정적 간격" in code, "Code.gs: 고정 템플릿 + 라벨")
check("body" not in re.findall(r"d\.body|\.body\b", code) and "d.subject" not in code and "d.body" not in code, "Code.gs: 요청의 임의 제목·본문 사용 안 함")
bad_mails = [m for m in re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", code + html + appjs) if m != "example@gmail.com"]
check(not bad_mails, f"공개 저장소에 개인 이메일 0 (Code.gs 포함): {bad_mails[:2]}")

# ---------------- 2) Code.gs 단위 검증 (GAS mock) ----------------
CODEGS_HARNESS = r"""
(code) => {
  const sent = [], cache = {}, props = {};
  const ContentService = { MimeType: { JSON: 'JSON' }, createTextOutput: (s) => ({ s, mime: null, setMimeType(m) { this.mime = m; return this; } }) };
  const CacheService = { getScriptCache: () => ({ get: k => cache[k] || null, put: (k, v, ttl) => { cache[k] = v; } }) };
  const PropertiesService = { getScriptProperties: () => ({ getProperty: k => (k in props ? props[k] : null), setProperty: (k, v) => { props[k] = v; } }) };
  const Utilities = {
    base64EncodeWebSafe: (s) => btoa(unescape(encodeURIComponent(s))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,''),
    formatDate: () => '2027-01-01',
    newBlob: (s) => ({ getBytes: () => Array.from(new TextEncoder().encode(s)) })
  };
  const MailApp = { sendEmail: (o) => sent.push(o) };
  eval(code);
  const call = (obj) => JSON.parse(doPost({ postData: { contents: typeof obj === 'string' ? obj : JSON.stringify(obj) } }).s);
  const good = { v: 1, to: 'night-test@example.org', consent: true, summary: { date: '2027-01-01', measured: true, startMin: 1380, endMin: 375, durationMin: 426, cough: 3, coughDelta: -2, loud: 1, bgDb: -58.2, sensitivity: 'normal', sessions: 2, snore: 42, snoreMin: 18, pause: 2, maxPauseSec: 14, quietPct: 87, interrupted: 1 } };
  const out = {};
  out.ok = call(good); out.first = sent[0];
  out.rate = call(good);
  out.noConsent = call(Object.assign({}, good, { to: 'a@example.org', consent: false }));
  out.badEmail = call(Object.assign({}, good, { to: 'not-an-email' }));
  out.badVer = call(Object.assign({}, good, { to: 'd@example.org', v: 2 }));
  out.big = call(JSON.stringify(Object.assign({}, good, { to: 'c@example.org', pad: 'x'.repeat(3000) })));
  out.inject = call(Object.assign({}, good, { to: 'b@example.org', subject: 'HACKED', body: '<script>alert(1)</script>', summary: Object.assign({}, good.summary, { memo: '<b>SECRET_MEMO</b>', html: '<img src=x>' }) }));
  out.injectedMail = sent[sent.length - 1];
  out.pauseNull = call(Object.assign({}, good, { to: 'e@example.org', summary: Object.assign({}, good.summary, { pause: null, maxPauseSec: null, snore: null, snoreMin: null }) }));
  out.pauseNullMail = sent[sent.length - 1];
  // 하루 상한까지 서로 다른 주소로 채운다
  let okCount = sent.length, capHit = null;
  for (let i = 0; i < 200 && okCount < 200; i++) {
    const r = call(Object.assign({}, good, { to: 'user' + i + '@example.org' }));
    if (r.ok) okCount++; else { capHit = r; break; }
  }
  out.totalSent = sent.length; out.capHit = capHit; out.cacheTtlKeyCount = Object.keys(cache).length;
  return out;
}
"""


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


def new_ctx(b, width=390, height=844, mobile=True, perms=False):
    ctx = b.new_context(viewport={"width": width, "height": height}, device_scale_factor=2 if mobile else 1, is_mobile=mobile, has_touch=mobile)
    if perms:
        ctx.grant_permissions(["microphone"], origin=base)
    page = ctx.new_page()
    bucket = {"console": [], "pageerror": [], "requests": [], "telemetry": [], "mail": []}
    page.on("console", lambda m: bucket["console"].append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: bucket["pageerror"].append(str(e)))
    page.on("request", lambda r: bucket["requests"].append(r.url))

    def _tele(route):
        req = route.request
        bucket["telemetry"].append({"url": req.url, "method": req.method, "post": req.post_data})
        route.fulfill(status=201, content_type="application/json", body="")

    def _mail(route):
        req = route.request
        bucket["mail"].append({"url": req.url, "method": req.method, "post": req.post_data, "ct": req.headers.get("content-type", "")})
        route.fulfill(status=200, content_type="text/plain", body='{"ok":true}')

    ctx.route("https://zynrvdbrcwybubgbihsd.supabase.co/**", _tele)
    ctx.route("https://script.google.com/**", _mail)
    return ctx, page, bucket


def unexpected(bucket):
    return [u for u in bucket["requests"] if not (u.startswith(base) or u.startswith("data:") or u.startswith(TELEMETRY_BASE) or u.startswith("https://script.google.com/macros/s/"))]


def start_stop(page, wait_ms=700):
    page.click("#startBtn")
    page.wait_for_selector("body.is-recording", timeout=6000)
    page.wait_for_timeout(wait_ms)
    page.click("#stopBtn")
    page.wait_for_timeout(900)


with sync_playwright() as p:
    b = p.chromium.launch(executable_path=EXE, args=["--no-sandbox"])
    bm = p.chromium.launch(executable_path=EXE, args=["--no-sandbox", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"])

    # ---- Code.gs 단위 검증 ----
    pg0 = b.new_page()
    pg0.goto("about:blank")
    cg = pg0.evaluate(CODEGS_HARNESS, code)
    report["codegs"] = {"ok": cg.get("ok"), "rate": cg.get("rate"), "noConsent": cg.get("noConsent"), "badEmail": cg.get("badEmail"), "big": cg.get("big"), "totalSent": cg.get("totalSent"), "capHit": cg.get("capHit")}
    check(cg["ok"].get("ok") is True, f"Code.gs 정상 요청 ok: {cg['ok']}")
    first = cg["first"]
    check(first["to"] == "night-test@example.org" and first["subject"] == "[밤숨체크] 오늘 아침 수면 소리 요약", f"Code.gs 고정 제목·받는 주소: {first['subject']!r}")
    check("[참고용 소리 패턴 · 의료 진단 아님]" in first["body"] and "코골이 유사" in first["body"] and "42회" in first["body"] and "정적 간격: 2회 · 최대 14초" in first["body"] and "조용한 시간 비율" in first["body"] and "87%" in first["body"] and "화면 숨김·마이크 중단: 1회" in first["body"], "Code.gs 고정 템플릿에 숫자 지표 포함")
    check("<" not in first["body"] and "SECRET_MEMO" not in first["body"], "Code.gs 메일 본문에 HTML·임의 텍스트 없음")
    check(cg["rate"].get("error") == "rate_limited", f"Code.gs 같은 주소 5분 내 재요청 차단: {cg['rate']}")
    check(cg["noConsent"].get("error") == "consent_required", f"Code.gs 동의 없음 거부: {cg['noConsent']}")
    check(cg["badEmail"].get("error") == "invalid_email", f"Code.gs 잘못된 이메일 거부: {cg['badEmail']}")
    check(cg["badVer"].get("error") == "bad_version", f"Code.gs 버전 불일치 거부: {cg['badVer']}")
    check(cg["big"].get("error") == "payload_size", f"Code.gs 2KB 초과 거부: {cg['big']}")
    inj = cg["injectedMail"]
    check(inj["subject"] == "[밤숨체크] 오늘 아침 수면 소리 요약" and "HACKED" not in inj["subject"] and "<script>" not in inj["body"] and "SECRET_MEMO" not in inj["body"] and "<img" not in inj["body"], "Code.gs 요청의 제목·본문·메모 주입 무시")
    check("직전 밤 대비 기침 유사: -2회" in inj["body"], "직전 밤 차이 1줄")
    pn = cg["pauseNullMail"]
    check("측정 안 됨(코골이 유사 감지 부족)" in pn["body"] and "코골이 유사(저주파 지속 소리 추정): —" in pn["body"], "Code.gs pause 측정 불가 → '측정 안 됨'으로 정직 표기")
    check(cg["totalSent"] == 90 and cg["capHit"] and cg["capHit"].get("error") == "daily_cap", f"Code.gs 하루 상한 90통 후 daily_cap: sent={cg['totalSent']} cap={cg['capHit']}")
    pg0.close()

    # ---- ① 이메일 없음 + 동의 시도 거부 → 요청 0 ----
    ctx, page, errs = new_ctx(bm, perms=True)
    page.goto(base, wait_until="load")
    page.wait_for_timeout(500)
    page.click("#dockSettings")
    page.wait_for_timeout(800)
    page.click("#summaryConsent")
    page.wait_for_timeout(200)
    check(not page.is_checked("#summaryConsent") and page.evaluate("() => localStorage.getItem('bamsum.summaryConsent')") is None, "① 이메일 없이 동의 체크 → 거부(체크 해제)")
    check("이메일 주소를 정확히" in page.inner_text("#toast"), f"① 안내 토스트: {page.inner_text('#toast')!r}")
    page.click("#dockStart")
    page.wait_for_timeout(700)
    start_stop(page)
    check(len(errs["mail"]) == 0, f"① 이메일 없음 → 메일 요청 0: {len(errs['mail'])}")
    check(not errs["console"] and not errs["pageerror"], f"① 콘솔 오류 0: {errs['console'][:2]} {errs['pageerror'][:2]}")
    ctx.close()

    # ---- ② 이메일만 입력(동의 없음) → 요청 0 + mailto 채움 ----
    ctx, page, errs = new_ctx(bm, perms=True)
    page.goto(base, wait_until="load")
    page.wait_for_timeout(500)
    page.click("#dockSettings")
    page.wait_for_timeout(800)
    page.fill("#summaryEmail", "night-test@example.org")
    page.wait_for_timeout(200)
    check(page.evaluate("() => localStorage.getItem('bamsum.summaryEmail')") == "night-test@example.org", "② 이메일 localStorage 저장")
    check(not page.is_checked("#summaryConsent") and page.evaluate("() => localStorage.getItem('bamsum.summaryConsent')") is None, "② 동의는 자동 체크되지 않음")
    check("동의를 체크해야" in page.inner_text("#summaryEmailNote"), f"② 동의 전 안내 문구: {page.inner_text('#summaryEmailNote')!r}")
    page.click("#dockStart")
    page.wait_for_timeout(700)
    start_stop(page)
    check(len(errs["mail"]) == 0, f"② 이메일만(동의 없음) → 메일 요청 0: {len(errs['mail'])}")
    href = page.get_attribute("#briefMailBtn", "href") or ""
    check(href.startswith("mailto:night-test%40example.org?") or href.startswith("mailto:night-test@example.org?"), f"② mailto 버튼은 저장 이메일로 채움: {href[:48]!r}")
    check("자동 발송 요청됨" not in page.inner_text("#briefMailStatus"), f"② 자동 발송 상태 아님: {page.inner_text('#briefMailStatus')!r}")
    ctx.close()

    # ---- ③ 이메일 + 동의 → 종료 시 기본 주소로 1회 POST (숫자만) ----
    ctx, page, errs = new_ctx(bm, perms=True)
    page.goto(base, wait_until="load")
    page.wait_for_timeout(500)
    page.click("#dockSettings")
    page.wait_for_timeout(800)
    page.fill("#summaryEmail", "night-test@example.org")
    page.wait_for_timeout(150)
    page.check("#summaryConsent")
    page.wait_for_timeout(200)
    check(page.is_checked("#summaryConsent") and page.evaluate("() => localStorage.getItem('bamsum.summaryConsent')") == "1", "③ 동의 체크 → localStorage 저장")
    check("자동 발송해요" in page.inner_text("#summaryEmailNote"), f"③ 동의 후 안내 문구: {page.inner_text('#summaryEmailNote')!r}")
    page.fill("#betaNote", "SECRET_MEMO_<script>alert(1)</script>")
    page.click("#dockStart")
    page.wait_for_timeout(700)
    page.click("#startBtn")
    page.wait_for_selector("body.is-recording", timeout=6000)
    page.wait_for_timeout(800)
    check(not page.locator("#emailHintBtn").is_visible(), "③ 측정 중에는 홈 메일 안내 숨김")
    page.click("#stopBtn")
    page.wait_for_timeout(900)
    check(len(errs["mail"]) == 1, f"③ 이메일+동의 → 종료 시 자동 POST 1회: {len(errs['mail'])}")
    if errs["mail"]:
        req = errs["mail"][0]
        check(req["method"] == "POST" and req["url"] == endpoint, f"③ 기본 요약 메일러 주소로 POST: {req['url'][:60]}…")
        check("text/plain" in req["ct"].lower(), f"③ Content-Type text/plain: {req['ct']!r}")
        try:
            pj = json.loads(req["post"] or "{}")
        except Exception:
            pj = {}
        sm = pj.get("summary") if isinstance(pj.get("summary"), dict) else {}
        report["auto_payload"] = {"keys": sorted(pj.keys()), "summary_keys": sorted(sm.keys())}
        check(pj.get("v") == 1 and pj.get("to") == "night-test@example.org" and pj.get("consent") is True, "③ payload {v,to,consent}")
        check(all(k in sm for k in ("date", "measured", "startMin", "endMin", "durationMin", "cough", "loud", "sensitivity", "sessions", "snore", "snoreMin", "interrupted")), f"③ 숫자 요약 필드: {sorted(sm.keys())}")
        check(all(isinstance(sm.get(k), int) for k in ("durationMin", "cough", "loud", "snore", "snoreMin", "interrupted", "sessions")), "③ 요약 수치 필드는 정수")
        check(not any(k in pj for k in ("subject", "body", "html", "summaryText")) and "SECRET_MEMO" not in (req["post"] or "") and "script" not in (req["post"] or "").lower(), "③ 임의 본문·메모·HTML 없음")
        check(isinstance(sm.get("measured"), bool) and re.match(r"^\d{4}-\d{2}-\d{2}$", str(sm.get("date", ""))) is not None, "③ measured bool · date 형식")
    check("요약 메일 자동 발송 요청됨" in page.inner_text("#briefMailStatus"), f"③ 발송 상태 문구: {page.inner_text('#briefMailStatus')!r}")
    page.screenshot(path=str(OUT / "email-brief-390x844.png"))
    check(not errs["console"] and not errs["pageerror"], f"③ 콘솔 오류 0: {errs['console'][:2]} {errs['pageerror'][:2]}")
    check(not unexpected(errs), f"③ 예상 밖 외부 요청 0: {unexpected(errs)[:2]}")
    ctx.close()

    # ---- ④ 삭제 버튼 → 이메일·동의 즉시 제거 + 이후 요청 0 ----
    ctx, page, errs = new_ctx(bm, perms=True)
    page.goto(base, wait_until="load")
    page.wait_for_timeout(500)
    page.click("#dockSettings")
    page.wait_for_timeout(800)
    page.fill("#summaryEmail", "night-test@example.org")
    page.wait_for_timeout(150)
    page.check("#summaryConsent")
    page.wait_for_timeout(150)
    page.click("#summaryEmailClear")
    page.wait_for_timeout(200)
    cl = page.evaluate("() => ({ e: document.getElementById('summaryEmail').value, c: document.getElementById('summaryConsent').checked, le: localStorage.getItem('bamsum.summaryEmail'), lc: localStorage.getItem('bamsum.summaryConsent') })")
    check(cl["e"] == "" and cl["c"] is False and cl["le"] is None and cl["lc"] is None, f"④ 삭제 → 입력·체크·저장값 모두 제거: {cl}")
    check("지웠어요" in page.inner_text("#toast"), f"④ 삭제 토스트: {page.inner_text('#toast')!r}")
    check("비어 있어요" in page.inner_text("#summaryEmailNote"), "④ 삭제 후 안내 문구 초기화")
    page.click("#dockStart")
    page.wait_for_timeout(700)
    start_stop(page)
    check(len(errs["mail"]) == 0, f"④ 삭제 후 종료 → 메일 요청 0: {len(errs['mail'])}")
    ctx.close()

    # ---- ⑤ 잘못된 이메일 + 동의 거부 · 주소 변경 시 동의 초기화 ----
    ctx, page, errs = new_ctx(b, mobile=False)
    page.goto(base, wait_until="load")
    page.wait_for_timeout(500)
    page.click("#dockSettings")
    page.wait_for_timeout(800)
    page.fill("#summaryEmail", "not-an-email")
    page.wait_for_timeout(150)
    page.click("#summaryConsent")
    page.wait_for_timeout(150)
    check(not page.is_checked("#summaryConsent") and page.evaluate("() => localStorage.getItem('bamsum.summaryConsent')") is None, "⑤ 잘못된 이메일 + 동의 → 거부")
    check("형식이 올바르지 않아요" in page.inner_text("#summaryEmailNote"), f"⑤ 형식 경고: {page.inner_text('#summaryEmailNote')!r}")
    page.fill("#summaryEmail", "night-test@example.org")
    page.wait_for_timeout(150)
    page.check("#summaryConsent")
    page.wait_for_timeout(150)
    check(page.is_checked("#summaryConsent"), "⑤ 올바른 이메일 + 동의 → 체크 유지")
    page.fill("#summaryEmail", "other-test@example.org")
    page.wait_for_timeout(200)
    check(not page.is_checked("#summaryConsent") and page.evaluate("() => localStorage.getItem('bamsum.summaryConsent')") is None, "⑤ 다른 주소로 변경 → 이전 동의 자동 초기화")
    check(page.evaluate("() => localStorage.getItem('bamsum.summaryEmail')") == "other-test@example.org", "⑤ 새 주소는 저장")
    ctx.close()

    # ---- ⑥ 홈 1줄 안내 → 설정 이동 · 375×667 / 390×844 넘침 0 · 스크린샷 ----
    for (w, h) in [(375, 667), (390, 844)]:
        ctx, page, errs = new_ctx(b, width=w, height=h)
        page.goto(base, wait_until="load")
        page.wait_for_timeout(600)
        hint = page.evaluate("""() => { const r = document.getElementById('emailHintBtn').getBoundingClientRect(); const st = getComputedStyle(document.getElementById('emailHintBtn')); return { x: r.x, y: r.y, w: r.width, h: r.height, vis: st.display !== 'none' && st.visibility !== 'hidden', text: document.getElementById('emailHintBtn').innerText, sw: document.documentElement.scrollWidth, iw: innerWidth }; }""")
        check(hint["vis"] and "아침 요약 메일 받기 (선택)" in hint["text"], f"{w}x{h}: 홈 1줄 안내 보임: {hint['text']!r}")
        check(hint["x"] >= 0 and hint["x"] + hint["w"] <= hint["iw"] and hint["sw"] <= hint["iw"], f"{w}x{h}: 홈 안내·가로 넘침 0 (x={hint['x']:.1f}, w={hint['w']:.1f}, sw={hint['sw']})")
        page.screenshot(path=str(OUT / f"email-hint-{w}x{h}.png"))
        page.click("#emailHintBtn")
        try:
            page.wait_for_function("() => { const r = document.getElementById('summaryEmail').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; }", timeout=4000)
        except Exception:
            pass
        page.wait_for_timeout(200)
        inview = page.evaluate("""() => { const r = document.getElementById('summaryEmail').getBoundingClientRect(); return { top: r.top, bottom: r.bottom, ih: innerHeight, sw: document.documentElement.scrollWidth, iw: innerWidth }; }""")
        check(inview["bottom"] > 0 and inview["top"] < inview["ih"] and inview["sw"] <= inview["iw"], f"{w}x{h}: 안내 클릭 → 설정 이메일 칸으로 이동·넘침 0: {inview}")
        page.fill("#summaryEmail", "night-test@example.org")
        page.wait_for_timeout(150)
        page.check("#summaryConsent")
        page.wait_for_timeout(250)
        lay = page.evaluate("""() => {
          const ids = ['summaryEmail','summaryEmailClear','summaryConsent','summaryEmailNote','mailAdvanced'];
          const out = {};
          for (const id of ids) { const el = document.getElementById(id); const r = el.getBoundingClientRect(); out[id] = { x: r.x, w: r.width, right: r.right, vis: r.width > 0 && r.height > 0 }; }
          out.sw = document.documentElement.scrollWidth; out.iw = innerWidth;
          return out;
        }""")
        over = [k for k in ("summaryEmail", "summaryEmailClear", "summaryConsent", "summaryEmailNote", "mailAdvanced") if lay[k]["right"] > lay["iw"] + 0.5 or lay[k]["x"] < -0.5]
        check(lay["sw"] <= lay["iw"] and not over and lay["summaryEmailClear"]["vis"] and lay["summaryConsent"]["vis"], f"{w}x{h}: 설정 이메일·동의·삭제 칸 넘침 0: over={over} sw={lay['sw']}")
        page.screenshot(path=str(OUT / f"email-settings-{w}x{h}.png"))
        check(not errs["console"] and not errs["pageerror"], f"{w}x{h}: 콘솔 오류 0: {errs['console'][:2]} {errs['pageerror'][:2]}")
        ctx.close()

    b.close()
    bm.close()

srv.shutdown()
report["ok"] = not report["errors"]
(OUT / "email-auto-summary-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({"ok": report["ok"], "errors": report["errors"], "n": len(report["checks"])}, ensure_ascii=False))
sys.exit(0 if report["ok"] else 1)
