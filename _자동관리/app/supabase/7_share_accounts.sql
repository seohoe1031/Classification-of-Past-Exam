-- 공유용 앱 계정 (2026-12-11, share/psy2 부터) — 이름 + 내 비밀번호로 들어오면 어느 기기에서든 풀이 기록이 이어진다.
--  · apps.js 에 qacct: true 인 공유 앱만 쓴다. 처음 들어올 때 적은 이름·비밀번호로 계정이 생기고, 다음부터는 같은 비밀번호여야 함
--  · 비밀번호는 bcrypt 해시만 저장(pgcrypto). 10분 안에 8번 틀리면 10분 동안 그 이름은 못 들어옴
--  · 이름 규칙·차단은 6_visit_blocks.sql 과 같음(한글 2~4자, visit_blocks). 들어올 때 visits 에도 기록(👥)
--  · 손님(anon)은 아래 share_* 함수로만 쓰고 읽는다. 표는 관리자(owner)만 직접 본다
--  · 관리자가 「비밀번호 초기화」하면 pw_hash 가 비고, 다음에 그 이름으로 들어오는 비밀번호가 새 비밀번호가 됨(기록은 그대로)
create table if not exists public.share_accounts (
  app        text not null,
  name       text not null,
  pw_hash    text,
  fails      integer not null default 0,
  fail_at    timestamptz,
  created_at timestamptz not null default now(),
  last_at    timestamptz not null default now(),
  primary key (app, name)
);
create table if not exists public.share_sessions (
  token      text primary key,
  app        text not null,
  name       text not null,
  created_at timestamptz not null default now(),
  last_at    timestamptz not null default now()
);
create index if not exists share_sessions_user on public.share_sessions (app, name);
create table if not exists public.share_data (
  app        text not null,
  name       text not null,
  k          text not null,
  v          jsonb,
  updated_at timestamptz not null default now(),
  primary key (app, name, k)
);
alter table public.share_accounts enable row level security;
alter table public.share_sessions enable row level security;
alter table public.share_data enable row level security;
revoke all on public.share_accounts, public.share_sessions, public.share_data from public, anon, authenticated;
grant select, update, delete on public.share_accounts to authenticated;
grant delete on public.share_sessions to authenticated;
drop policy if exists "share_accounts owner" on public.share_accounts;
create policy "share_accounts owner" on public.share_accounts for all to authenticated
  using (public.my_role() = 'owner') with check (public.my_role() = 'owner');
drop policy if exists "share_sessions owner" on public.share_sessions;
create policy "share_sessions owner" on public.share_sessions for delete to authenticated using (public.my_role() = 'owner');

-- 이름이 막혔는지 (6_visit_blocks.sql 의 log_visit 과 같은 규칙)
create or replace function public.share_blocked(p_app text, p_name text, p_device text) returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.visit_blocks b where b.app in (p_app, '*') and (
    (b.device is not null and b.device = p_device) or
    (b.name is not null and (b.name = p_name or (b.contains and position(b.name in p_name) > 0)))));
$$;
revoke all on function public.share_blocked(text, text, text) from public, anon, authenticated;

-- 토큰 → 계정 (180일 안 쓴 토큰은 버림, 막힌 이름은 토큰도 무효)
create or replace function public.share_who(p_token text, p_device text default '') returns public.share_sessions
language plpgsql security definer set search_path = public as $$
declare s public.share_sessions;
begin
  select * into s from public.share_sessions where token = p_token and last_at > now() - interval '180 days';
  if s.token is null then return null; end if;
  if public.share_blocked(s.app, s.name, coalesce(p_device, '')) then
    delete from public.share_sessions where app = s.app and name = s.name;
    return null;
  end if;
  if s.last_at < now() - interval '10 minutes' then update public.share_sessions set last_at = now() where token = p_token; end if;
  return s;
end $$;
revoke all on function public.share_who(text, text) from public, anon, authenticated;

create or replace function public.share_login(p_app text, p_name text, p_pw text, p_device text) returns jsonb
language plpgsql security definer set search_path = public, extensions as $$
declare
  v_app text := left(btrim(coalesce(p_app, '')), 40);
  v_name text := btrim(coalesce(p_name, ''));
  v_dev text := left(btrim(coalesce(p_device, '')), 40);
  a public.share_accounts;
  v_new boolean := false;
  v_tok text;
begin
  if v_app !~ '^share/[a-z0-9_-]+$' then return jsonb_build_object('status', 'bad'); end if;
  if v_name !~ '^[가-힣]{2,4}$' then return jsonb_build_object('status', 'bad_name'); end if;
  if length(coalesce(p_pw, '')) < 4 or length(p_pw) > 64 then return jsonb_build_object('status', 'bad_pw'); end if;
  if public.share_blocked(v_app, v_name, v_dev) then return jsonb_build_object('status', 'blocked'); end if;
  select * into a from public.share_accounts where app = v_app and name = v_name for update;
  if a.name is null then
    insert into public.share_accounts (app, name, pw_hash) values (v_app, v_name, crypt(p_pw, gen_salt('bf', 8)));
    v_new := true;
  elsif a.pw_hash is null then
    update public.share_accounts set pw_hash = crypt(p_pw, gen_salt('bf', 8)), fails = 0, last_at = now() where app = v_app and name = v_name;
    v_new := true;
  else
    if a.fails >= 8 and a.fail_at > now() - interval '10 minutes' then return jsonb_build_object('status', 'locked'); end if;
    if crypt(p_pw, a.pw_hash) <> a.pw_hash then
      update public.share_accounts set fails = case when fail_at > now() - interval '10 minutes' then fails + 1 else 1 end, fail_at = now()
        where app = v_app and name = v_name;
      return jsonb_build_object('status', 'wrong_pw');
    end if;
    update public.share_accounts set fails = 0, last_at = now() where app = v_app and name = v_name;
  end if;
  v_tok := encode(gen_random_bytes(24), 'hex');
  insert into public.share_sessions (token, app, name) values (v_tok, v_app, v_name);
  if v_dev <> '' then
    insert into public.visits (app, device, name) values (v_app, v_dev, v_name)
    on conflict (app, device) do update set name = excluded.name, last_at = now(),
      n = public.visits.n + case when public.visits.last_at < now() - interval '30 minutes' then 1 else 0 end;
  end if;
  return jsonb_build_object('status', 'ok', 'token', v_tok, 'name', v_name, 'created', v_new);
end $$;

-- 다시 열 때: 저장된 토큰이 아직 맞는지 + 들어온 기록
create or replace function public.share_whoami(p_token text, p_device text) returns jsonb
language plpgsql security definer set search_path = public as $$
declare s public.share_sessions; v_dev text := left(btrim(coalesce(p_device, '')), 40);
begin
  s := public.share_who(p_token, v_dev);
  if s.token is null then return jsonb_build_object('status', 'none'); end if;
  if v_dev <> '' then
    insert into public.visits (app, device, name) values (s.app, v_dev, s.name)
    on conflict (app, device) do update set name = excluded.name, last_at = now(),
      n = public.visits.n + case when public.visits.last_at < now() - interval '30 minutes' then 1 else 0 end;
  end if;
  return jsonb_build_object('status', 'ok', 'name', s.name, 'app', s.app);
end $$;

create or replace function public.share_get(p_token text, p_key text) returns jsonb
language plpgsql security definer set search_path = public as $$
declare s public.share_sessions; r public.share_data;
begin
  s := public.share_who(p_token);
  if s.token is null then raise exception 'not_signed_in' using errcode = '28000'; end if;
  select * into r from public.share_data where app = s.app and name = s.name and k = p_key;
  return jsonb_build_object('exists', r.k is not null, 'v', r.v);
end $$;

create or replace function public.share_set(p_token text, p_key text, p_val jsonb) returns void
language plpgsql security definer set search_path = public as $$
declare s public.share_sessions;
begin
  s := public.share_who(p_token);
  if s.token is null then raise exception 'not_signed_in' using errcode = '28000'; end if;
  if length(coalesce(p_key, '')) not between 1 and 80 then raise exception 'bad_key'; end if;
  if pg_column_size(p_val) > 1500000 then raise exception 'quota_exceeded' using errcode = '53400'; end if;
  if not exists (select 1 from public.share_data where app = s.app and name = s.name and k = p_key)
     and (select count(*) from public.share_data where app = s.app and name = s.name) >= 40 then
    raise exception 'quota_exceeded' using errcode = '53400';
  end if;
  insert into public.share_data (app, name, k, v) values (s.app, s.name, p_key, p_val)
  on conflict (app, name, k) do update set v = excluded.v, updated_at = now();
end $$;

create or replace function public.share_logout(p_token text) returns void
language sql security definer set search_path = public as $$
  delete from public.share_sessions where token = p_token;
$$;

-- 관리자: 비밀번호 초기화(기록은 그대로, 그 이름의 로그인은 모두 풀림)
create or replace function public.share_reset_pw(p_app text, p_name text) returns void
language plpgsql security definer set search_path = public as $$
begin
  if public.my_role() <> 'owner' then raise exception 'not_owner' using errcode = '42501'; end if;
  update public.share_accounts set pw_hash = null, fails = 0 where app = p_app and name = p_name;
  delete from public.share_sessions where app = p_app and name = p_name;
end $$;

revoke all on function public.share_login(text, text, text, text), public.share_whoami(text, text), public.share_get(text, text),
  public.share_set(text, text, jsonb), public.share_logout(text), public.share_reset_pw(text, text) from public;
grant execute on function public.share_login(text, text, text, text), public.share_whoami(text, text), public.share_get(text, text),
  public.share_set(text, text, jsonb), public.share_logout(text) to anon, authenticated;
grant execute on function public.share_reset_pw(text, text) to authenticated;
