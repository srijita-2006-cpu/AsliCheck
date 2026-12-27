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

create table public.aslicheck_proofs (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    request_id text not null,
    item_name text not null,
    file_name text not null,
    object_path text not null,
    created_at timestamptz not null default now()
);

grant insert, select on public.aslicheck_proofs to authenticated;
alter table public.aslicheck_proofs enable row level security;

create policy "Users can insert their own proofs"
on public.aslicheck_proofs
for insert to authenticated
with check ((select auth.uid()) = user_id);

create policy "Users can read their own proofs"
on public.aslicheck_proofs
for select to authenticated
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
