-- 공유용 앱(knu1 apps.js 의 open)에 들어온 사람 기록: 들어올 때 적은 이름 + 기기마다 처음·마지막 접속, 횟수.
-- 손님(anon)은 log_visit 함수로 자기 기록만 남길 수 있고, 표를 읽거나 지우는 것은 관리자(owner)만.
create table if not exists public.visits (
  app      text not null,                       -- 앱 path (예: share/psy1)
  device   text not null,                       -- 기기마다 만든 임의 값 (이 브라우저에 저장)
  name     text not null,                       -- 들어올 때 적은 이름·닉네임
  first_at timestamptz not null default now(),
  last_at  timestamptz not null default now(),
  n        integer not null default 1,          -- 연 횟수 (30분 안에 다시 연 것은 한 번)
  primary key (app, device)
);
alter table public.visits enable row level security;
revoke all on public.visits from public, anon, authenticated;
grant select, delete on public.visits to authenticated;
drop policy if exists "visits owner read" on public.visits;
create policy "visits owner read" on public.visits for select to authenticated using (public.my_role() = 'owner');
drop policy if exists "visits owner delete" on public.visits;
create policy "visits owner delete" on public.visits for delete to authenticated using (public.my_role() = 'owner');

create or replace function public.log_visit(p_app text, p_device text, p_name text) returns void
language sql security definer set search_path = public as $$
  insert into public.visits (app, device, name)
  select left(btrim(p_app), 40), left(btrim(p_device), 40), left(btrim(p_name), 30)
  where length(btrim(coalesce(p_app, ''))) > 0 and length(btrim(coalesce(p_device, ''))) > 0 and length(btrim(coalesce(p_name, ''))) > 0
  on conflict (app, device) do update set name = excluded.name, last_at = now(), n = public.visits.n + 1;
$$;
revoke all on function public.log_visit(text, text, text) from public;
grant execute on function public.log_visit(text, text, text) to anon, authenticated;
