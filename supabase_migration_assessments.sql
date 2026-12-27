create table if not exists public.aslicheck_assessments (
    id uuid primary key,
    user_id uuid not null references auth.users(id) on delete cascade,
    product_name text not null default '',
    product_url text not null default '',
    recommendation text not null,
    assessment jsonb not null,
    created_at timestamptz not null default now()
);

grant insert, select, delete on public.aslicheck_assessments to authenticated;
alter table public.aslicheck_assessments enable row level security;

drop policy if exists "Users can insert their own assessments"
on public.aslicheck_assessments;
create policy "Users can insert their own assessments"
on public.aslicheck_assessments
for insert to authenticated
with check ((select auth.uid()) = user_id);

drop policy if exists "Users can read their own assessments"
on public.aslicheck_assessments;
create policy "Users can read their own assessments"
on public.aslicheck_assessments
for select to authenticated
using ((select auth.uid()) = user_id);

drop policy if exists "Users can delete their own assessments"
on public.aslicheck_assessments;
create policy "Users can delete their own assessments"
on public.aslicheck_assessments
for delete to authenticated
using ((select auth.uid()) = user_id);
