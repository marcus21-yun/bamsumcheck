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
