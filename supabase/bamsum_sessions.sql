-- 밤숨체크 — 익명 수치 텔레메트리 테이블 (Supabase 무료 프로젝트 didutaketodaymed · zynrvdbrcwybubgbihsd)
-- 원본 음성·이름·이메일·전화번호 등 개인정보 없음: 숫자 / 짧은 enum / 무작위 UUID 만 저장한다.
-- anon(공개 publishable 키)은 INSERT 전용. SELECT·UPDATE·DELETE 는 정책도 권한도 주지 않는다.
-- 적용 위치: 2027-01-01 Supabase SQL Editor 에서 실행 완료.

create table public.bamsum_sessions (
  id uuid primary key default gen_random_uuid(),
  session_key text not null check (char_length(session_key) = 36),          -- 클라이언트 무작위 UUID (한 측정의 start/heartbeat/stop 행을 묶음)
  event_type text not null check (event_type in ('start', 'heartbeat', 'stop', 'interrupt')),
  started_at timestamptz not null check (started_at >= '2026-01-01' and started_at <= '2030-01-01'),
  ended_at timestamptz null check (ended_at is null or (ended_at >= '2026-01-01' and ended_at <= '2030-01-01')),
  duration_sec integer null check (duration_sec is null or (duration_sec >= 0 and duration_sec <= 86400)),
  cough_count integer null check (cough_count is null or (cough_count >= 0 and cough_count <= 100000)),
  loud_count integer null check (loud_count is null or (loud_count >= 0 and loud_count <= 100000)),
  bg_db real null check (bg_db is null or (bg_db >= -140 and bg_db <= 0)),       -- 배경 소음(dBFS)
  peak_db real null check (peak_db is null or (peak_db >= -140 and peak_db <= 0)), -- 측정 중 최대 음량(dBFS)
  sensitivity text null check (sensitivity is null or sensitivity in ('low', 'normal', 'high')),
  device_type text null check (device_type is null or device_type in ('ios', 'android', 'desktop', 'other')),
  app_version text null check (app_version is null or char_length(app_version) <= 32),
  user_agent_short text null check (user_agent_short is null or char_length(user_agent_short) <= 40), -- 예: 'iOS/Safari' (원본 UA 아님)
  created_at timestamptz not null default now()
);

create index bamsum_sessions_session_key_idx on public.bamsum_sessions (session_key);
create index bamsum_sessions_created_at_idx on public.bamsum_sessions (created_at desc);

alter table public.bamsum_sessions enable row level security;

revoke all on table public.bamsum_sessions from public;
revoke all on table public.bamsum_sessions from anon;
revoke all on table public.bamsum_sessions from authenticated;

grant insert on table public.bamsum_sessions to anon;

create policy bamsum_sessions_anon_insert
  on public.bamsum_sessions
  for insert
  to anon
  with check (true);

notify pgrst, 'reload schema';

-- 검증 결과 (2027-01-01, publishable 키로 curl):
--   POST  /rest/v1/bamsum_sessions                          → 201 Created
--   GET   /rest/v1/bamsum_sessions?select=*                 → 401 permission denied (42501)
--   DELETE/rest/v1/bamsum_sessions?...                      → 401 permission denied (42501)
--   POST  event_type='hack' / duration_sec=99999999         → 400 check constraint (23514)
-- 테스트 행은 SQL Editor 로 삭제 (select count(*) = 0 확인).

-- =====================================================================
-- 2027-01-01 PR #9 — 참고용 소리 패턴 숫자 컬럼 추가 (additive only · 기존 컬럼·데이터 유지)
--   · 원본 음성·이메일·이름 없음. 숫자/정수만. 의료 지표가 아닌 참고용 추정치.
--   · pause_count / max_pause_sec 은 '측정 안 됨'이면 NULL (0으로 지어내지 않음).
-- =====================================================================
alter table public.bamsum_sessions
  add column if not exists snore_count integer null check (snore_count is null or (snore_count >= 0 and snore_count <= 100000)),
  add column if not exists snore_minutes integer null check (snore_minutes is null or (snore_minutes >= 0 and snore_minutes <= 1440)),
  add column if not exists pause_count integer null check (pause_count is null or (pause_count >= 0 and pause_count <= 10000)),
  add column if not exists max_pause_sec integer null check (max_pause_sec is null or (max_pause_sec >= 0 and max_pause_sec <= 86400)),
  add column if not exists quiet_ratio integer null check (quiet_ratio is null or (quiet_ratio >= 0 and quiet_ratio <= 100)),
  add column if not exists interrupted_count integer null check (interrupted_count is null or (interrupted_count >= 0 and interrupted_count <= 1000));

comment on column public.bamsum_sessions.snore_count is '코골이 유사(저주파 지속 소리) v1 추정 횟수 · 의료 지표 아님';
comment on column public.bamsum_sessions.snore_minutes is '코골이 유사가 감지된 분(分) 수 · 분 칸 기준 0~1440';
comment on column public.bamsum_sessions.pause_count is '코골이 유사 구간 사이 10초 이상 연속 조용 간격 수 (측정 불가 시 NULL) · 의료 지표 아님';
comment on column public.bamsum_sessions.max_pause_sec is '정적 간격 중 최대 초 (측정 불가 시 NULL)';
comment on column public.bamsum_sessions.quiet_ratio is '측정 프레임 중 배경 소음 수준(조용함) 비율 0~100 정수 %';
comment on column public.bamsum_sessions.interrupted_count is '측정 중 화면 숨김·오디오 중단 횟수';

notify pgrst, 'reload schema';

-- Optional stop-event metadata. Omitted fields default to NULL.
alter table public.bamsum_sessions
  add column if not exists condition_tag text
  check (condition_tag in ('평소', '감기·기침', '피곤', '음주'));
