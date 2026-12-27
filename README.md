# AsliCheck

AsliCheck is a Flask demo for checking sample product listings, looking up
Amazon product details, and recording parcel concerns with optional evidence
uploads.

> **Important:** This is a prototype, not a counterfeit detector. The built-in
> listings and complaint records are fictional. Amazon product details come
> from RapidAPI and do not include AsliCheck complaint data. The app does not
> contact sellers, submit reports to marketplaces, or verify the authenticity
> of products or documents.

## Features

- Browse fictional sample listings and complaint records.
- Look up one Amazon product by ASIN using the Scout - Amazon Data API.
- Use a manual checklist when there is no listing in the demo data.
- Optionally read text from a photo using OCR.space.
- Create an account and save proof uploads and parcel reports privately through
  Supabase.

## Run locally on Windows

You need Python and PowerShell. From the project folder, create and activate a
virtual environment, then install the dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Set a Flask session secret and start the app:

```powershell
$env:SECRET_KEY = (python -c "import secrets; print(secrets.token_hex(32))")
python app.py
```

Open <http://127.0.0.1:5000>.

The home page and fictional sample listings can be used without configuring
Amazon, OCR, or Supabase. Account, upload, and report features require Supabase.

## Configure integrations

The app reads configuration from environment variables. `.env.example` is a
placeholder reference only; Flask does not load it automatically. On Windows,
set variables in PowerShell before running `python app.py`. In production, set
them in your hosting provider's environment-variable settings.

| Variable | Needed for | Notes |
| --- | --- | --- |
| `SECRET_KEY` | Flask sessions | Required. Generate a unique value; keep it private. |
| `SUPABASE_URL` | Accounts, uploads, and reports | Your Supabase project's URL. |
| `SUPABASE_ANON_KEY` | Accounts, uploads, and reports | Use the public/anon key, never the service-role or secret key. |
| `SUPABASE_STORAGE_BUCKET` | Private uploads | Optional; defaults to `aslicheck-private`. |
| `COOKIE_SECURE` | HTTPS deployments | Set to `true` on HTTPS hosting. Leave unset or `false` for local HTTP. |
| `AMAZON_RAPIDAPI_KEY` | Amazon lookup | Optional. Get a key for the Scout - Amazon Data API on RapidAPI. |
| `OCR_SPACE_API_KEY` | Photo text reading | Optional. Get a key from OCR.space. |

### Supabase setup

1. Create a Supabase project and enable email/password sign-in.
2. Create a **private** Storage bucket named `aslicheck-private`.
3. Run [`supabase_setup.sql`](./supabase_setup.sql) once in the Supabase SQL
   Editor. It creates the report/proof tables and user-specific security
   policies.
4. Set the Supabase environment variables from the table above. For local
   PowerShell testing:

   ```powershell
   $env:SUPABASE_URL = "https://your-project-ref.supabase.co"
   $env:SUPABASE_ANON_KEY = "your-public-anon-key"
   $env:SUPABASE_STORAGE_BUCKET = "aslicheck-private"
   python app.py
   ```

5. Register in AsliCheck and confirm your email if Supabase requires it. If
   confirmation is enabled, configure the Supabase Auth Site URL for the
   address where you are testing.

The app uses the signed-in user's access token with the public/anon project
key. It does not need a service-role key. Never commit API keys, passwords,
tokens, or real `.env` files.

### Amazon product lookup

Set `AMAZON_RAPIDAPI_KEY` to a key for the Scout - Amazon Data API on RapidAPI.
The lookup accepts an Amazon product URL containing an ASIN or a 10-character
ASIN. It requests product data for the US region; it does not search the full
Amazon catalog by product name.

### OCR photo reading

Set `OCR_SPACE_API_KEY` to enable OCR.space photo reading. Images must be JPG or
PNG. If OCR is unavailable, you can continue without photo reading.

## Upload and privacy notes

- Proof uploads accept PDF, JPG, or PNG invoices, and JPG/PNG batch or package
  photos. Parcel evidence accepts JPG/PNG.
- Uploads are checked for extension, file signature, and size (4 MB combined
  per request). These checks are not malware scanning or authenticity
  verification.
- Reports and files submitted through the account workflows are stored in
  Supabase and remain there until removed by the project owner. The demo does
  not provide an in-app download or delete page.
- Order IDs and descriptions are stored as submitted. Do not use real personal
  or order information unless you have configured and reviewed your Supabase
  project's access and retention settings.

## Run tests

From the project folder:

```powershell
python -m unittest discover -v
```

The integration tests mock RapidAPI and Supabase; they do not verify live
service credentials or cloud configuration.

## Deploy to Vercel

1. Push this project to GitHub and import the repository in Vercel.
2. Use the project folder as the root directory and let Vercel detect the
   Python app from `app.py` and `requirements.txt`.
3. In **Project Settings → Environment Variables**, set `SECRET_KEY`,
   `SUPABASE_URL`, `SUPABASE_ANON_KEY`, and `COOKIE_SECURE=true`. Set
   `SUPABASE_STORAGE_BUCKET` if you use a bucket name other than the default.
4. Add `AMAZON_RAPIDAPI_KEY` and `OCR_SPACE_API_KEY` if you want those optional
   integrations.
5. Deploy. `vercel.json` includes the `templates` and `static` directories
   required by the app.

## Project files

- `app.py` — Flask routes and integrations.
- `data.py` — fictional sample listings and complaint records.
- `templates/` — HTML pages.
- `static/` — styles and images used by the pages.
- `test_app.py` — automated tests.
- `supabase_setup.sql` — Supabase tables and row/storage security policies.
