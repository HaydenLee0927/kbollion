-- Anonymous answer log, used to blend crowd rarity into tiers.
create table if not exists public.answer_log (
  id bigint generated always as identity primary key,
  card_date date not null,
  prompt_id text not null,
  answer_id text,          -- null = time ran out
  guess text,
  created_at timestamptz not null default now()
);

alter table public.answer_log enable row level security;

-- Anyone may insert; nobody may read through the public API (read with the service key).
create policy "anon insert" on public.answer_log for insert to anon with check (true);
