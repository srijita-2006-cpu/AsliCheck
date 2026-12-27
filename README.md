# AsliCheck

AsliCheck is a mobile-first Flask demo for looking up Amazon product details,
reviewing sample listing complaints, asking a seller for sample proof,
checking a parcel batch code, and saving private proof and parcel reports.
Built-in listings and complaints are made up; Amazon product details can be
fetched from RapidAPI. The app does not determine whether a product is
counterfeit, contact sellers, make purchases, or submit reports to a platform.

## Run locally on Windows

Open PowerShell in the project folder and run:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

`.env.example` lists the supported environment variables using placeholders.
Flask does not load that file automatically; set the variables in PowerShell as
shown below. Real `.env` files are ignored by Git.

Generate a secret key:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

Set the generated value and start Flask:

```powershell
$env:SECRET_KEY = "paste-generated-value-here"
python app.py
```

Open <http://127.0.0.1:5000>.

## OCR photo reading

Photo text reading uses OCR.space. Create an OCR.space API key and set it in
PowerShell before starting Flask:

```powershell
$env:OCR_SPACE_API_KEY = "your-ocr-space-key"
```

The key is optional. If it is missing or the OCR service fails, AsliCheck shows
an error and you can continue without photo reading. Images must be JPG or PNG
and uploads are limited to 4 MB per request. Do not commit API keys to the
project.

## Amazon product lookup

Amazon product details use the Scout - Amazon Data API on RapidAPI. Subscribe
to an API plan there, then set your RapidAPI key in PowerShell before starting
Flask:

```powershell
$env:AMAZON_RAPIDAPI_KEY = "your-rapidapi-key"
python app.py
```

Paste an Amazon product URL containing an ASIN, such as
`https://www.amazon.com/dp/B00B21TLQU`, into the link checker. The app sends the
ASIN to the API for the US region. The key stays server-side and must not be
committed. `data.py` remains available for the built-in demo links; Amazon API
results do not include AsliCheck complaint records. The prominent Amazon
search callout opens a dialog that accepts an Amazon product URL or ASIN and
displays the single matching product in a table. This endpoint does not support
searching the full catalog by product name.

## Accounts, private uploads, and report storage

AsliCheck uses Supabase Auth for accounts, a private Supabase Storage bucket
for proof/evidence files, and a Supabase table for report details. The app
uses the user's access token and the public/anon project key; it does not need
the Supabase service-role key. Create a Supabase project, enable email/password
sign-in, create a **private** Storage bucket named `aslicheck-private`, and run
the following SQL once in the Supabase SQL Editor:

```sql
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
```

Set these values in PowerShell before local testing:

```powershell
$env:SUPABASE_URL = "https://your-project-ref.supabase.co"
$env:SUPABASE_ANON_KEY = "your-public-or-anon-project-key"
$env:SUPABASE_STORAGE_BUCKET = "aslicheck-private"
python app.py
```

Open **Create an account** in AsliCheck, register, confirm the email if
Supabase requires it, and sign in. In Vercel, add the same Supabase variables,
`SECRET_KEY`, and `COOKIE_SECURE=true` under **Project Settings → Environment
Variables**. Never put the service-role key in this app or commit credentials.

Invoices may be PDF/JPG/PNG; batch-code, package, and parcel evidence must be
JPG/PNG. Files are checked by extension, signature, and size, with a 4 MB
combined request limit. This is not malware scanning or authenticity
verification. Uploaded files and report details remain in Supabase until
deleted there; this demo does not yet provide an in-app delete/download page.

## Deploy to Vercel

1. Push the project to a Git provider such as GitHub.
2. In Vercel, choose **New Project** and import the repository.
3. Use the project folder as the root directory. Let Vercel detect Flask from
   `app.py` and `requirements.txt`; leave the build command and output directory
   at their defaults.
4. Add `SECRET_KEY`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`,
   `SUPABASE_STORAGE_BUCKET`, and `COOKIE_SECURE=true` under **Project
   Settings → Environment Variables**. Add `OCR_SPACE_API_KEY` if photo text
   reading is needed and `AMAZON_RAPIDAPI_KEY` for Amazon product lookup. Set
   variables for the environments where you will run the app.
5. Deploy the project.

`vercel.json` includes the templates and static assets in the Flask function.
For CLI deployment, install Node.js, then run:

```powershell
npx vercel@latest login
npx vercel@latest deploy
npx vercel@latest deploy --prod
```

Keep local environment files and secret values out of Git.
