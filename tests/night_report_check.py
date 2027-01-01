"""Run with BAM_URL pointing to the local static server. No real network or microphone."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

url = os.environ.get("BAM_URL", "http://127.0.0.1:48149/")
out = Path(__file__).resolve().parents[1] / "shots"
out.mkdir(exist_ok=True)

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("BAM_CHROME"), args=[
        "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
    for w, h in [(390, 844), (375, 667), (360, 744)]:
        page = browser.new_page(viewport={"width": w, "height": h})
        errors, mail, posts = [], [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

        def route(r):
            if r.request.url.startswith(url):
                return r.continue_()
            if r.request.method == "POST":
                (posts if "supabase" in r.request.url else mail).append(r.request.post_data_json)
            r.fulfill(status=200, json={"ok": True}, headers={"Access-Control-Allow-Origin": "*"})

        def fits():
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth && briefBox.scrollWidth <= briefBox.clientWidth")
            assert not errors, errors

        page.route("**/*", route)
        page.goto(url)
        for n in [0, 1, 2, 7]:
            page.evaluate("""n => {
              const st = BamStore.emptyState(), today = BamStore.currentNightDate();
              for (let i=1;i<=n;i++) {
                const startAt = Date.now()-i*86400000;
                st.night_sessions.push({id:i, mode:'MIC', status:'COMPLETED', nightDate:BamStore.addDays(today,-i),
                  startAt, endAt:startAt+25200000, pattern:{snoreCount:i*2, pauseCount:1, maxPauseSec:i*3,
                  totalFrames:100, quietFrames:80+i, interruptedCount:1}});
                st.event_buckets_10m.push({sessionId:i,bucketIndex:0,coughLikeCount:i,quietRatio:0.9,loudBurstCount:0});
              }
              BamStore.save(st);
              localStorage.setItem('bamsum.summaryEmail','fixture@example.org');
              localStorage.setItem('bamsum.summaryConsent','1');
            }""", n)
            page.reload()
            assert f"{min(n,3)}/3밤" in page.locator(".challenge").first.inner_text()
            assert page.evaluate("""() => {
              const gauge = batteryGauge.getBoundingClientRect();
              return [...document.querySelectorAll('.prep .challenge, #conditions button, #checkDots > span')]
                .every(el => el.getBoundingClientRect().left > gauge.right);
            }""")
            if n:
                page.get_by_role("button", name="피곤", exact=True).click()
                if n == 2:
                    page.screenshot(path=out / f"start-{w}.png")
            fits()
            page.click("#startBtn")
            page.wait_for_function("BamApp.isRecording()")
            page.wait_for_timeout(400)
            if n == 7:
                # Synthetic session for the report screenshot, no audio samples.
                page.evaluate('''() => {
                  const s = BamApp.getState().night_sessions.at(-1);
                  s.startAt -= 25200000;
                  BamApp.getState().event_buckets_10m.at(-1).coughLikeCount = 2;
                  BamAudio.getStats = () => ({snoreLike:5,pauseMeasurable:true,pauseCount:2,maxPauseSec:9});
                }''')
            page.click("#stopBtn")
            page.wait_for_selector("#nightReport")
            page.wait_for_timeout(650)
            page.wait_for_selector("#toast", state="hidden")
            assert page.evaluate("BamStore.load().night_sessions.at(-1).condition") == ("피곤" if n else None)
            assert posts[-1].get("condition_tag") == ("피곤" if n else None)
            assert page.locator("#feedbackCTA").is_visible() == (n == 2)
            if n < 2:
                assert f"아직 데이터 모으는 중 ({n+1}/7밤)" in page.inner_text("#nightReport")
            if n == 2:
                page.screenshot(path=out / f"challenge-{w}.png")
                page.click("#feedbackCTA")
                assert page.is_visible("#replyNote")
                page.reload()
                page.click("#startBtn")
                page.wait_for_function("BamApp.isRecording()")
                page.click("#stopBtn")
                page.wait_for_selector("#nightReport")
                assert not page.is_visible("#feedbackCTA")
            if n == 7:
                assert page.locator("#nightReport td:last-child").all_text_contents() == ["4회","8회","12초","84%","1회"]
                assert mail[-1]["summary"]["coughDelta"] == 1 and "피곤" not in str(mail)
                page.screenshot(path=out / f"report-{w}.png")
            fits()
        page.click("#briefCloseBtn")
        page.select_option("#floorTime", "5")
        page.click("#coughCalBtn")
        page.wait_for_timeout(3000)
        assert not page.is_visible("#floorBadge")
        page.wait_for_selector("#floorBadge", timeout=5000)
        assert "dBFS" in page.inner_text("#floorBadge")
        fits()
        page.close()
        print(w, "OK")
    browser.close()
