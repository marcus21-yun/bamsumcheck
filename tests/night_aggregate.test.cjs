const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

process.env.TZ = 'Asia/Seoul';
const ctx = { window: {} };
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '..', 'js', 'store.js'), 'utf8'), ctx);
const S = ctx.window.BamStore;
const at = (s) => new Date(s + '+09:00').getTime();

function add(state, start, seconds, cough, loud = 0, extra = {}) {
  const id = S.nextId(state);
  const startAt = at(start);
  const s = Object.assign({
    id, nightDate: S.nightDateFor(startAt), startAt, endAt: startAt + seconds * 1000,
    durationMin: Math.round(seconds / 60), status: 'COMPLETED', noiseFloorDb: 30,
    interruptReason: 'USER_STOP', mode: 'MIC'
  }, extra);
  state.night_sessions.push(s);
  state.event_buckets_10m.push({ sessionId: id, bucketIndex: 0, coughLikeCount: cough, loudBurstCount: loud, quietRatio: 0.8 });
  return s;
}

test('2시간 209회 + 같은 밤 17초 2회 → 211회, 측정 시간 합산', () => {
  const st = S.emptyState();
  add(st, '2026-12-31T04:16:00', 7200, 209, 3, { status: 'INTERRUPTED', interruptReason: 'SCREEN_OFF' });
  add(st, '2026-12-31T07:15:00', 17, 2, 1);
  const before = JSON.stringify(st);
  const v = S.nightViewFor(st, '2026-12-30');
  const t = S.viewTotals(st, v);
  assert.equal(v.sessionCount, 2);
  assert.equal(t.cough, 211);
  assert.equal(t.loud, 4);
  assert.equal(v.measuredMs, 7217000);
  assert.equal(JSON.stringify(st), before, '저장된 원본 기록은 바꾸지 않는다');
});

test('자정을 넘긴 측정은 한 밤, 낮 12시 이후 다른 밤은 분리', () => {
  const st = S.emptyState();
  add(st, '2026-12-30T23:30:00', 7200, 10);
  add(st, '2026-12-31T02:00:00', 600, 5);
  add(st, '2026-12-31T11:59:59', 60, 1);
  add(st, '2026-12-31T12:00:00', 300, 7);
  add(st, '2026-12-31T23:00:00', 900, 3);
  const a = S.nightViewFor(st, '2026-12-30');
  const b = S.nightViewFor(st, '2026-12-31');
  assert.equal(a.sessionCount, 3);
  assert.equal(S.viewTotals(st, a).cough, 16);
  assert.equal(a.measuredMs, 7860000);
  assert.equal(b.sessionCount, 2);
  assert.equal(S.viewTotals(st, b).cough, 10);
  assert.equal(b.measuredMs, 1200000);
  assert.equal(S.nightViewFor(st, '2026-12-29'), null);
});

test('예시·화면 테스트·측정 없는 기록은 실제 측정 합산에서 제외', () => {
  const st = S.emptyState();
  add(st, '2026-12-30T23:00:00', 7200, 209, 2);
  add(st, '2026-12-31T01:15:00', 17, 2, 1);
  for (const [i, extra] of [
    { mode: 'DEMO' }, { mode: 'MANUAL' }, { mode: 'SIMULATED' }, { mode: 'SAMPLE' },
    { simulated: true }, { interruptReason: 'MIC_DENIED' }, { interruptReason: 'MANUAL' }
  ].entries()) {
    add(st, '2026-12-31T0' + (i + 2) + ':00:00', 3600, 100, 100, extra);
  }
  const v = S.nightViewFor(st, '2026-12-30');
  assert.equal(v.sessionCount, 2);
  assert.equal(S.viewTotals(st, v).cough, 211);
  assert.equal(S.viewTotals(st, v).loud, 3);
  assert.equal(v.measuredMs, 7217000);
});

test('예시만 있는 날은 예시로 표시하고, 아침 체크는 같은 밤에서 유지', () => {
  const demo = S.fillDemo(S.emptyState(), at('2026-12-31T07:00:00'));
  const d = S.nightViewFor(demo, '2026-12-30');
  assert.equal(d.mode, 'DEMO');
  assert.equal(d.aggregated, undefined);

  const st = S.emptyState();
  const first = add(st, '2026-12-30T23:00:00', 7200, 209);
  S.upsertCheck(st, first.id, { dryMouth: true, memo: '기존 메모' });
  add(st, '2026-12-31T02:00:00', 17, 2);
  const v = S.nightViewFor(st, '2026-12-30');
  assert.equal(S.nightCheck(st, v).memo, '기존 메모');
  assert.equal(S.nightCheckTarget(st, v), first.id);
});
