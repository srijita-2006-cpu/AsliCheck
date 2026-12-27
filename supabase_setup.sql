create table public.aslicheck_reports (
    id uuid primary key,
    user_id uuid not null references auth.users(id) on delete cascade,
    order_id text not null,
    product_url text not null default '',
    product_name text,
    parcel_batch_code text,
    listing_batch_code text,
    batch_match boolean,
    description text not null,
    evidence_files jsonb not null default '[]'::jsonb,
    created_at timestamptz not null default now()
);

grant insert, select on public.aslicheck_reports to authenticated;
alter table public.aslicheck_reports enable row level security;

create policy "Users can insert their own reports"
on public.aslicheck_reports
for insert to authenticated
with check ((select auth.uid()) = user_id);

create policy "Users can read their own reports"
on public.aslicheck_reports
for select to authenticated
using ((select auth.uid()) = user_id);

create table public.aslicheck_assessments (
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

create policy "Users can insert their own assessments"
on public.aslicheck_assessments
for insert to authenticated
with check ((select auth.uid()) = user_id);

create policy "Users can read their own assessments"
on public.aslicheck_assessments
for select to authenticated
using ((select auth.uid()) = user_id);

create policy "Users can delete their own assessments"
on public.aslicheck_assessments
for delete to authenticated
using ((select auth.uid()) = user_id);

create policy "Users can upload to their own private folder"
on storage.objects
for insert to authenticated
with check (
    bucket_id = 'aslicheck-private'
    and (storage.foldername(name))[1] = (select auth.uid()::text)
);

create policy "Users can read files in their own private folder"
on storage.objects
for select to authenticated
using (
    bucket_id = 'aslicheck-private'
    and (storage.foldername(name))[1] = (select auth.uid()::text)
);

create policy "Users can delete files in their own private folder"
on storage.objects
for delete to authenticated
using (
    bucket_id = 'aslicheck-private'
    and (storage.foldername(name))[1] = (select auth.uid()::text)
);
