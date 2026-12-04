-- 공유용 앱 입장 규칙 (2026-12-04, 5_visits.sql 다음에 Run)
--  · 이름은 한글 2~4자만 (닉네임·영어·다른 말은 못 들어옴)
--  · 차단 목록(visit_blocks): 관리자 이름(그 글자가 들어간 이름 전부), 관리자가 👥 에서 「삭제」한 사람(이름 + 그 기기)
--  · log_visit 가 들어올 때마다 확인해 'ok' / 'bad_name' / 'blocked' 를 돌려줌. 30분 안에 다시 연 것은 한 번으로 셈
create table if not exists public.visit_blocks (
  id         bigserial primary key,
  app        text not null,                     -- 앱 path, '*' 면 모든 공유 앱
  name       text,                              -- 막을 이름
  contains   boolean not null default false,    -- true 면 이 글자가 들어간 이름 전부
  device     text,                              -- 막을 기기 (visits.device)
  note       text,
  created_at timestamptz not null default now()
);
alter table public.visit_blocks enable row level security;
revoke all on public.visit_blocks from public, anon, authenticated;
grant select, insert, delete on public.visit_blocks to authenticated;
grant usage on sequence public.visit_blocks_id_seq to authenticated;
drop policy if exists "blocks owner" on public.visit_blocks;
create policy "blocks owner" on public.visit_blocks for all to authenticated
  using (public.my_role() = 'owner') with check (public.my_role() = 'owner');

drop function if exists public.log_visit(text, text, text);
create function public.log_visit(p_app text, p_device text, p_name text) returns text
language plpgsql security definer set search_path = public as $$
declare
  v_app text := left(btrim(coalesce(p_app, '')), 40);
  v_dev text := left(btrim(coalesce(p_device, '')), 40);
  v_name text := btrim(coalesce(p_name, ''));
begin
  if v_app = '' or v_dev = '' then return 'bad'; end if;
  if v_name !~ '^[가-힣]{2,4}$' then return 'bad_name'; end if;
  if exists (select 1 from public.visit_blocks b where b.app in (v_app, '*') and (
       (b.device is not null and b.device = v_dev) or
       (b.name is not null and (b.name = v_name or (b.contains and position(b.name in v_name) > 0))))) then
    return 'blocked';
  end if;
  insert into public.visits (app, device, name) values (v_app, v_dev, v_name)
  on conflict (app, device) do update set name = excluded.name, last_at = now(),
    n = public.visits.n + case when public.visits.last_at < now() - interval '30 minutes' then 1 else 0 end;
  return 'ok';
end $$;
revoke all on function public.log_visit(text, text, text) from public;
grant execute on function public.log_visit(text, text, text) to anon, authenticated;

-- 관리자 본인 이름: 로그인해서 들어오므로 이름으로는 못 들어오게 (그 글자가 들어간 이름도)
insert into public.visit_blocks (app, name, contains, note)
select '*', '정서회', true, '관리자 본인 (로그인해서 들어옴)'
where not exists (select 1 from public.visit_blocks where app = '*' and name = '정서회');
