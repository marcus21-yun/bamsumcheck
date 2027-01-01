#!/usr/bin/env node
/* 같은 밤 합산 E2E: 모바일 390px, 결과·3일 기록·A4 PDF·요약 메일.
   모든 외부 요청은 차단/가로채며 실제 메일은 보내지 않는다.
   BAM_URL=https://bamsumcheck.diariolabs.com/ 로 배포본 확인 가능. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const http = require('node:http');

const ROOT = path.resolve(__dirname, '..');
const OUT = process.env.BAM_OUT || fs.mkdtempSync(path.join(os.tmpdir(), 'bam-night-'));
fs.mkdirSync(OUT, { recursive: true });

function loadPlaywright() {
  const candidates = [process.env.BAM_PLAYWRIGHT, 'playwright', 'playwright-core', '/workspace/river-walk/node_modules/playwright-core'].filter(Boolean);
  for (const c of candidates) { try { return require(c); } catch (e) { /* next */ } }
  throw new Error('playwright 또는 playwright-core가 필요합니다 (BAM_PLAYWRIGHT로 경로 지정 가능).');
}
const { chromium } = loadPlaywright();

const at = s => new Date(s + '+09:00').getTime();
const NOW = at('2026-12-31T08:00:00');
function fixture() {
  const st = { version: 1, seq: 0, night_sessions: [], event_buckets_10m: [], morning_checks: [] };
  function add(start, seconds, cough, loud, mode = 'MIC', extra = {}) {
    const id = ++st.seq, startAt = at(start);
    const d = new Date(startAt);
    const kst = new Date(startAt + 9 * 3600000);
    if (kst.getUTCHours() < 12) kst.setUTCDate(kst.getUTCDate() - 1);
    st.night_sessions.push(Object.assign({
      id, nightDate: kst.toISOString().slice(0, 10), startAt, endAt: d.getTime() + seconds * 1000,
      durationMin: Math.round(seconds / 60), status: 'COMPLETED', noiseFloorDb: 31,
      interruptReason: 'USER_STOP', mode, sensitivity: 'normal'
    }, extra));
    if (mode !== 'MANUAL') {
      const n = Math.max(1, Math.ceil(seconds / 600));
      for (let i = 0; i < n; i++) st.event_buckets_10m.push({
        sessionId: id, bucketIndex: i, coughLikeCount: i === 0 ? cough : 0,
        loudBurstCount: i === 0 ? loud : 0, quietRatio: 0.85
      });
    }
  }
  return { st, add };
}
function baseFixture() {
  const f = fixture();
  f.add('2026-12-29T23:00:00', 3600, 7, 1);
  f.add('2026-12-30T01:00:00', 1800, 3, 0);
  f.add('2026-12-31T04:16:00', 7200, 209, 3, 'MIC', { status: 'INTERRUPTED', interruptReason: 'SCREEN_OFF' });
  f.add('2026-12-31T07:15:00', 17, 2, 1);
  f.st.morning_checks.push({ sessionId: 3, dryMouth: true, chestDiscomfort: false, daytimeFatigue: false, partnerNoticed: false, memo: '이전 측정 뒤 남긴 메모' });
  return f;
}

const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css', '.png': 'image/png', '.webmanifest': 'application/manifest+json' };
const server = http.createServer((req, res) => {
  const p = decodeURIComponent(new URL(req.url, 'http://x').pathname);
  const file = path.join(ROOT, p === '/' ? 'index.html' : p);
  if (!file.startsWith(ROOT) || !fs.existsSync(file) || !fs.statSync(file).isFile()) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { 'Content-Type': MIME[path.extname(file)] || 'application/octet-stream' });
  fs.createReadStream(file).pipe(res);
});

(async () => {
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const url = process.env.BAM_URL || 'http://127.0.0.1:' + server.address().port + '/';
  const origin = new URL(url).origin;
  const executablePath = process.env.BAM_CHROME ||
    ['/workspace/tools/chs/chrome-headless-shell-linux64/chrome-headless-shell', '/usr/bin/google-chrome'].find(p => fs.existsSync(p));
  const browser = await chromium.launch({ executablePath, args: ['--no-sandbox'] });
  const errors = [], unexpected = [], webhooks = [];
  let passed = 0;
  function ok(cond, msg) { assert.ok(cond, msg); passed++; console.log('PASS:', msg); }

  async function open(st, viewport = { width: 390, height: 844 }) {
    const context = await browser.newContext({ viewport, timezoneId: 'Asia/Seoul', locale: 'ko-KR', serviceWorkers: 'block', reducedMotion: 'reduce' });
    await context.route('**/*', async route => {
      const req = route.request();
      if (req.url().startsWith('https://webhook.example.test/')) {
        webhooks.push(JSON.parse(req.postData()));
        return route.fulfill({ status: 200, headers: { 'Access-Control-Allow-Origin': '*' }, body: 'ok' });
      }
      if (req.url() === 'https://zynrvdbrcwybubgbihsd.supabase.co/rest/v1/bamsum_sessions' && req.method() === 'POST') {
        const body = req.postDataJSON();
        assert.ok(['start', 'stop'].includes(body.event_type));
        assert.ok(!/email|memo|audio|condition_tag/i.test(req.postData()));
        return route.fulfill({ status: 201, headers: { 'Access-Control-Allow-Origin': '*' } });
      }
      if (new URL(req.url()).origin === origin && req.method() === 'GET') return route.continue();
      unexpected.push(req.method() + ' ' + req.url());
      return route.abort();
    });
    await context.addInitScript(({ st, now }) => {
      const RealDate = Date;
      window.__offset = now - RealDate.now();
      class FakeDate extends RealDate {
        constructor(...args) { if (args.length) super(...args); else super(RealDate.now() + window.__offset); }
        static now() { return RealDate.now() + window.__offset; }
      }
      window.Date = FakeDate;
      if (!sessionStorage.getItem('__seeded')) {
        localStorage.clear();
        localStorage.setItem('bamsum.web.v1', JSON.stringify(st));
        localStorage.setItem('bamsum.voiceBriefing', '0');
        sessionStorage.setItem('__seeded', '1');
      }
      Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: { getUserMedia: async () => { throw new Error('mock only'); } } });
      let audio;
      Object.defineProperty(window, 'BamAudio', {
        configurable: true,
        get() { return audio; },
        set(v) {
          audio = Object.assign({}, v, {
            start: async opts => { window.__audio = opts; return { ok: true }; },
            stop: () => {}, resume: async () => true, isRunning: () => !!window.__audio
          });
        }
      });
    }, { st, now: NOW });
    const page = await context.newPage();
    page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
    page.on('pageerror', e => errors.push(String(e)));
    page.on('dialog', d => d.accept());
    await page.goto(url, { waitUntil: 'load' });
    await page.waitForFunction(() => window.BamApp && document.querySelector('#dayStrip .day-dot'));
    return { context, page };
  }

  async function recordAndStop(page) {
    await page.evaluate(() => {
      localStorage.setItem('bamsum.summaryWebhookUrl', 'https://webhook.example.test/summary');
      localStorage.setItem('bamsum.summaryEmail', 'night-test@example.org');
      localStorage.setItem('bamsum.summaryConsent', '1');
    });
    await page.evaluate(() => document.getElementById('startBtn').click());
    await page.waitForFunction(() => BamApp.isRecording());
    await page.evaluate(() => {
      window.__offset += 5000;
      window.__audio.onEvent([{ type: 'coughLike' }], { coughLike: 1, loudBurst: 0 });
      document.getElementById('startBtn').click();
    });
    await page.waitForFunction(() => !BamApp.isRecording() && !document.getElementById('briefBox').hidden);
    await page.waitForTimeout(200);
    return page.evaluate(() => {
      const href = document.getElementById('briefMailBtn').getAttribute('href');
      return { mail: decodeURIComponent(href.split('&body=')[1] || ''), brief: document.getElementById('briefText').textContent };
    });
  }

  try {
    const { st } = baseFixture();
    const { context, page } = await open(st);
    const tiles = () => page.locator('#result .tile b').allTextContents();
    let t = await tiles();
    ok(t[0] === '211회' && t[1] === '4회', '결과: 209 + 2 = 211회, 큰 소리 4회');
    const result = await page.locator('#result').innerText();
    ok(result.includes('2시간 0분') && result.includes('마이크 측정 2회 합산'), '결과: 총 측정 시간과 측정 횟수');
    ok(await page.evaluate(() => BamApp.getState().night_sessions.reduce((n, s) => n + (s.nightDate === '2026-12-30' ? s.endAt - s.startAt : 0), 0)) === 7217000, '원본 세션 보존');
    const measured = await page.evaluate(() => {
      const v = BamStore.nightViewFor(BamApp.getState(), '2026-12-30');
      return v.measuredMs;
    });
    ok(measured === 7217000, '측정 사이 공백 제외: 7217초');
    await page.locator('#nightAggregate summary').click();
    const details = await page.locator('#nightAggregate li').allTextContents();
    ok(details.length === 2 && details[0].includes('209회') && details[1].includes('17초'), '측정별 상세 내역');

    const days = await page.locator('#dayStrip .day-dot').allTextContents();
    ok(days[1].includes('기침 10') && days[2].includes('기침 211'), '3일 기록: 다른 밤은 10회와 211회로 분리');
    const rows = await page.locator('#reportSheet .r-table tbody tr').allTextContents();
    ok(rows[1].includes('10회') && rows[2].includes('211회') && rows[2].includes('2회 측정'), '3일 요약 표: 밤별 합산');
    const labels = await page.locator('#result svg.chart text').allTextContents();
    ok(labels.includes('04:16') && labels.includes('05:16') && labels.includes('07:15'), '그래프: 실제 측정 시각 표시');
    ok(await page.locator('#memoInput').inputValue() === '이전 측정 뒤 남긴 메모', '이전 측정의 아침 체크 유지');

    const summary = await page.evaluate(() => BamApp.buildBetaText());
    ok(summary.includes('기침 유사 총계: 211회') && summary.includes('12/29 기침 유사 10') && summary.includes('12/30 기침 유사 211'), '복사 요약: 밤별 합산');
    ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), '390px 가로 넘침 없음');
    await page.locator('#nights').screenshot({ path: path.join(OUT, 'mobile-aggregate.png') });

    await page.click('[data-night="2026-12-29"]');
    t = await tiles();
    ok(t[0] === '10회', '이전 밤 선택: 7 + 3 = 10회');

    // 3일 모두 합산·메모가 있는 상태에서도 A4 한 장
    const full = baseFixture();
    full.add('2026-12-28T23:00:00', 3600, 4, 0);
    full.add('2026-12-29T23:00:00', 10, 1, 0);
    for (const id of [1, full.st.night_sessions.find(s => s.nightDate === '2026-12-28').id]) {
      full.st.morning_checks.push({ sessionId: id, dryMouth: true, chestDiscomfort: false, daytimeFatigue: true, partnerNoticed: false, memo: '가'.repeat(100) });
    }
    {
      const f = await open(full.st);
      const pdf = path.join(OUT, 'aggregate.pdf');
      await f.page.pdf({ path: pdf, format: 'A4', printBackground: true, preferCSSPageSize: true });
      const text = fs.readFileSync(pdf, 'latin1');
      const pages = (text.match(/\/Type\s*\/Page\b/g) || []).length;
      ok(pages === 1, 'A4 PDF 1장 (실제 ' + pages + '장)');
      await f.context.close();
    }

    await page.reload({ waitUntil: 'load' });
    const beforeCount = webhooks.length;
    const ended = await recordAndStop(page);
    ok(ended.mail.includes('기침 유사 총계: 212회') && ended.mail.includes('마이크 측정 3회 합산'), '종료 요약 mailto: 새 측정까지 합산');
    const autoPayload = webhooks[webhooks.length - 1] || {};
    ok(webhooks.length === beforeCount + 1 && autoPayload.to === 'night-test@example.org' && autoPayload.consent === true && autoPayload.summary && autoPayload.summary.cough === 212 && autoPayload.summary.sessions === 3, '종료 요약 자동 발송(가로챈 요청): 숫자 요약 합산 212회·3회·임의 본문 없음');
    ok(ended.brief.includes('같은 밤 마이크 측정 3회 합산') && ended.brief.includes('기침 유사 212회'), '종료 브리핑: 합산');
    await context.close();

    const mixed = baseFixture();
    mixed.add('2026-12-31T07:20:00', 600, 500, 90, 'DEMO');
    mixed.add('2026-12-31T07:30:00', 600, 0, 0, 'MANUAL');
    mixed.add('2026-12-31T07:40:00', 0, 0, 0, 'MIC', { interruptReason: 'MIC_DENIED' });
    mixed.st.event_buckets_10m = mixed.st.event_buckets_10m.filter(b => b.sessionId !== mixed.st.seq);
    {
      const m = await open(mixed.st);
      const r = await m.page.locator('#result').innerText();
      const report = await m.page.locator('#reportSheet .r-table tbody tr').allTextContents();
      const mail = await m.page.evaluate(() => BamApp.buildBetaText());
      ok(r.includes('211') && !r.includes('711') && r.includes('마이크 측정 2회 합산'), '혼합 기록 결과: 예시·화면 테스트 제외');
      ok(report[2].includes('211회') && report[2].includes('마이크'), '혼합 기록 PDF 표: 실제 측정만');
      ok(mail.includes('기침 유사 총계: 211회') && mail.includes('12/30 기침 유사 211·큰 소리 4'), '혼합 기록 요약: 실제 측정만');
      await m.context.close();
    }
    {
      const d = fixture();
      d.add('2026-12-30T23:00:00', 3600, 11, 2, 'DEMO');
      const m = await open(d.st);
      ok((await m.page.locator('#result').innerText()).includes('예시 데이터'), '예시만 있는 날: 기존 예시 표시 유지');
      await m.context.close();
    }
    {
      const m = await open(st, { width: 1280, height: 800 });
      ok((await m.page.locator('#result .tile b').first().textContent()) === '211회', '데스크톱 결과도 동일');
      await m.context.close();
    }

    ok(unexpected.length === 0, '예상 밖 외부 요청 0건 ' + JSON.stringify(unexpected));
    ok(errors.length === 0, '브라우저 콘솔 오류 0건 ' + JSON.stringify(errors));
    console.log(passed + ' checks passed. Output: ' + OUT);
  } finally {
    await browser.close();
    server.close();
  }
})().catch(e => { console.error(e); process.exit(1); });
