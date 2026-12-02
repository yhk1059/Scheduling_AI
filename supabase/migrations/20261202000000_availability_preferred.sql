-- 직원 선호 시간 (ADR-028). slots와 같은 형식이고, 선호 칸이 가능 칸 안에 있는지는 클라이언트가 맞춘다.
alter table public.availability_links
  add column preferred jsonb not null default '{}' check (octet_length(preferred::text) <= 50000);

-- slots 형식 검사. 내부용이라 anon에게 열지 않는다.
create function public.check_availability_slots(p_slots jsonb, p_start date, p_length int)
returns void
language plpgsql
immutable
set search_path = ''
as $$
declare
  v_day text;
  v_ranges jsonb;
  v_range jsonb;
  v_from text;
  v_to text;
  v_time constant text := '^([01][0-9]|2[0-4]):(00|30)$';
begin
  if jsonb_typeof(p_slots) is distinct from 'object' then
    raise exception 'slots must be an object' using errcode = '22023';
  end if;

  for v_day, v_ranges in select key, value from jsonb_each(p_slots) loop
    if v_day !~ '^\d{4}-\d{2}-\d{2}$'
      or to_char(to_date(v_day, 'YYYY-MM-DD'), 'YYYY-MM-DD') <> v_day
      or v_day::date < p_start
      or v_day::date >= p_start + p_length then
      raise exception 'date out of period: %', v_day using errcode = '22023';
    end if;
    if jsonb_typeof(v_ranges) <> 'array' then
      raise exception 'ranges must be an array: %', v_day using errcode = '22023';
    end if;
    for v_range in select value from jsonb_array_elements(v_ranges) loop
      if jsonb_typeof(v_range) <> 'array' or jsonb_array_length(v_range) <> 2
        or jsonb_typeof(v_range -> 0) <> 'string' or jsonb_typeof(v_range -> 1) <> 'string' then
        raise exception 'range must be [from, to]: %', v_day using errcode = '22023';
      end if;
      v_from := v_range ->> 0;
      v_to := v_range ->> 1;
      if v_from !~ v_time or v_to !~ v_time or v_from < '06:00' or v_to > '24:00' or v_from >= v_to then
        raise exception 'invalid time range: % %~%', v_day, v_from, v_to using errcode = '22023';
      end if;
    end loop;
  end loop;
end;
$$;

revoke all on function public.check_availability_slots(jsonb, date, int) from public, anon, authenticated;

-- 돌려주는 칼럼이 바뀌어 다시 만든다.
drop function public.get_availability(uuid);

create function public.get_availability(p_token uuid)
returns table (
  shop_name text,
  employee_name text,
  period_start date,
  period_length int,
  slots jsonb,
  preferred jsonb,
  submitted_at timestamptz,
  locked boolean
)
language sql
stable
security definer
set search_path = ''
as $$
  select l.shop_name, l.employee_name, l.period_start, l.period_length, l.slots, l.preferred, l.submitted_at, l.locked_at is not null
  from public.availability_links l
  where l.token = p_token;
$$;

-- 선호를 함께 받는다. 옛 클라이언트(인자 둘)는 선호 없이 제출한다.
drop function public.submit_availability(uuid, jsonb);

create function public.submit_availability(p_token uuid, p_slots jsonb, p_preferred jsonb default '{}')
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_start date;
  v_length int;
  v_locked timestamptz;
begin
  select l.period_start, l.period_length, l.locked_at into v_start, v_length, v_locked
  from public.availability_links l
  where l.token = p_token
  for update;

  if not found then
    raise exception 'availability link not found' using errcode = 'P0002';
  end if;
  if v_locked is not null then
    raise exception 'availability link is locked' using errcode = 'P0001';
  end if;

  perform public.check_availability_slots(p_slots, v_start, v_length);
  perform public.check_availability_slots(p_preferred, v_start, v_length);

  update public.availability_links
  set slots = p_slots, preferred = p_preferred, submitted_at = now()
  where token = p_token;
end;
$$;

revoke all on function public.get_availability(uuid) from public, anon, authenticated;
revoke all on function public.submit_availability(uuid, jsonb, jsonb) from public, anon, authenticated;
grant execute on function public.get_availability(uuid) to anon, authenticated;
grant execute on function public.submit_availability(uuid, jsonb, jsonb) to anon, authenticated;
