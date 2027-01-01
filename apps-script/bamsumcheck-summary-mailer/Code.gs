/**
 * 밤숨체크 — 아침 요약 메일러 (Google Apps Script 웹앱 · 무료)
 * ------------------------------------------------------------------
 * - 프로젝트: bamsumcheck-summary-mailer (스크립트 소유자 계정으로 배포)
 * - 웹앱 배포: Execute as Me / Who has access: Anyone → /exec 주소를 js/app.js 의 기본 발송 주소로 사용
 * - 안전장치(스팸 릴레이 금지):
 *   ① 동의(consent === true) 없으면 거부   ② 이메일 형식·길이 검증
 *   ③ 요청 본문 2 KB 상한 · 버전 고정    ④ 같은 주소로 5분에 1통 (CacheService)
 *   ⑤ 하루 전체 90통 상한 (Gmail 무료 하루 한도 이내, ScriptProperties 카운터)
 *   ⑥ 제목 고정, 본문은 서버가 숫자 필드만으로 만든 고정 템플릿 (임의 HTML/자유 텍스트 없음)
 * - 개인정보: 받는 주소는 메일 발송에만 쓰고 어디에도 저장하지 않는다.
 *   요약 필드는 날짜(YYYY-MM-DD)·시각(분)·횟수·비율 같은 숫자와 짧은 enum 뿐이다.
 */

var SUBJECT = '[밤숨체크] 오늘 아침 수면 소리 요약';
var MAX_PAYLOAD_BYTES = 2048;
var EMAIL_RE = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}$/;
var PER_ADDRESS_COOLDOWN_SEC = 300; /* 같은 주소로 5분에 1통 */
var DAILY_CAP = 90;                 /* 하루 전체 상한 (무료 Gmail 하루 한도 이내) */
var ALLOWED_SENS = { low: '낮음', normal: '보통', high: '높음', mixed: '여러 단계' };

function jsonOut_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

function intIn_(v, lo, hi) {
  if (v === null || v === undefined || v === '') return null;
  var n = Number(v);
  if (!isFinite(n)) return null;
  n = Math.round(n);
  return n < lo ? lo : (n > hi ? hi : n);
}

function roundNum_(v, lo, hi) {
  if (v === null || v === undefined || v === '') return null;
  var n = Number(v);
  if (!isFinite(n)) return null;
  n = Math.round(n * 10) / 10;
  return n < lo ? lo : (n > hi ? hi : n);
}

function hhmm_(m) {
  var v = intIn_(m, 0, 1439);
  if (v === null) return '--:--';
  var h = Math.floor(v / 60);
  var mm = v % 60;
  return (h < 10 ? '0' : '') + h + ':' + (mm < 10 ? '0' : '') + mm;
}

function durationText_(min) {
  var m = intIn_(min, 0, 1440);
  if (m === null) return '—';
  if (m < 60) return m + '분';
  return Math.floor(m / 60) + '시간 ' + (m % 60) + '분';
}

function buildBody_(s) {
  s = s || {};
  var measured = s.measured !== false;
  var lines = [];
  lines.push('밤숨체크 아침 요약');
  lines.push('');
  lines.push('날짜: ' + (/^\d{4}-\d{2}-\d{2}$/.test(String(s.date || '')) ? s.date : '—'));
  if (!measured) {
    lines.push('측정 시간: 측정 기록 없음');
  } else {
    lines.push('측정 시간: ' + hhmm_(s.startMin) + ' ~ ' + hhmm_(s.endMin) + ' (' + durationText_(s.durationMin) + ')');
  }
  var sens = ALLOWED_SENS.hasOwnProperty(s.sensitivity) ? ALLOWED_SENS[s.sensitivity] : '보통';
  var sessions = intIn_(s.sessions, 0, 50);
  lines.push('소리 민감도: ' + sens + (sessions !== null && sessions > 1 ? ' · 같은 밤 ' + sessions + '회 합산' : ''));
  lines.push('');
  lines.push('[참고용 소리 패턴 · 의료 진단 아님]');
  var cough = intIn_(s.cough, 0, 100000);
  var loud = intIn_(s.loud, 0, 100000);
  lines.push('· 기침 유사: ' + (cough === null ? '—' : cough + '회'));
  var delta = intIn_(s.coughDelta, -100000, 100000);
  if (delta !== null) lines.push('· 직전 밤 대비 기침 유사: ' + (delta > 0 ? '+' : '') + delta + '회');
  lines.push('· 큰 소리: ' + (loud === null ? '—' : loud + '회'));
  var snore = intIn_(s.snore, 0, 100000);
  var snoreMin = intIn_(s.snoreMin, 0, 1440);
  lines.push(snore === null
    ? '· 코골이 유사(저주파 지속 소리 추정): —'
    : '· 코골이 유사(저주파 지속 소리 추정): ' + snore + '회 · 감지된 분 ' + (snoreMin === null ? 0 : snoreMin) + '분');
  var pause = intIn_(s.pause, 0, 10000);
  var maxPause = intIn_(s.maxPauseSec, 0, 86400);
  lines.push(pause === null
    ? '· 코골이 유사 구간 사이 10초 이상 정적 간격: 측정 안 됨(코골이 유사 감지 부족)'
    : '· 코골이 유사 구간 사이 10초 이상 정적 간격: ' + pause + '회' + (maxPause !== null ? ' · 최대 ' + maxPause + '초' : ''));
  var quiet = intIn_(s.quietPct, 0, 100);
  lines.push('· 조용한 시간 비율(배경 소음 수준): ' + (quiet === null ? '—' : quiet + '%'));
  var interrupted = intIn_(s.interrupted, 0, 1000);
  lines.push('· 화면 숨김·마이크 중단: ' + (interrupted === null ? '—' : interrupted + '회'));
  var bg = roundNum_(s.bgDb, -140, 0);
  lines.push('· 배경 소음: ' + (bg === null ? '—' : bg.toFixed(1) + ' dB'));
  lines.push('');
  lines.push('원본 음성은 저장·전송하지 않았고, 숫자 요약만 기록했어요.');
  lines.push('코골이 유사·정적 간격은 참고용 추정치이며 의료 진단이 아닙니다.');
  lines.push('이 메일은 밤숨체크에서 동의한 주소로만 발송됩니다.');
  return lines.join('\n');
}

function doPost(e) {
  try {
    var raw = (e && e.postData && e.postData.contents) || '';
    if (typeof raw !== 'string' || raw.length === 0) return jsonOut_({ ok: false, error: 'payload_size' });
    if (Utilities.newBlob(raw).getBytes().length > MAX_PAYLOAD_BYTES) return jsonOut_({ ok: false, error: 'payload_size' });
    var d;
    try { d = JSON.parse(raw); } catch (parseErr) { return jsonOut_({ ok: false, error: 'bad_json' }); }
    if (!d || typeof d !== 'object') return jsonOut_({ ok: false, error: 'bad_payload' });
    if (d.v !== 1) return jsonOut_({ ok: false, error: 'bad_version' });
    if (d.consent !== true) return jsonOut_({ ok: false, error: 'consent_required' });
    var to = String(d.to || '').trim();
    if (to.length < 6 || to.length > 120 || !EMAIL_RE.test(to)) return jsonOut_({ ok: false, error: 'invalid_email' });
    if (!d.summary || typeof d.summary !== 'object') return jsonOut_({ ok: false, error: 'missing_summary' });

    var cache = CacheService.getScriptCache();
    var rlKey = 'rl_' + Utilities.base64EncodeWebSafe(to.toLowerCase()).slice(0, 80);
    if (cache.get(rlKey)) return jsonOut_({ ok: false, error: 'rate_limited' });

    var props = PropertiesService.getScriptProperties();
    var today = Utilities.formatDate(new Date(), 'Asia/Seoul', 'yyyy-MM-dd');
    var dayKey = 'sent_' + today;
    var count = Number(props.getProperty(dayKey) || 0);
    if (!isFinite(count) || count < 0) count = 0;
    if (count >= DAILY_CAP) return jsonOut_({ ok: false, error: 'daily_cap' });
    props.setProperty(dayKey, String(count + 1));
    cache.put(rlKey, '1', PER_ADDRESS_COOLDOWN_SEC);

    MailApp.sendEmail({ to: to, subject: SUBJECT, body: buildBody_(d.summary), name: '밤숨체크' });
    return jsonOut_({ ok: true });
  } catch (err) {
    return jsonOut_({ ok: false, error: 'server_error' });
  }
}

function doGet() {
  return jsonOut_({ ok: true, service: 'bamsumcheck-summary-mailer' });
}
