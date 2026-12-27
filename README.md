# AsliCheck

AsliCheck is a Flask demo for checking sample product listings, looking up
Amazon product details, and recording parcel concerns with optional evidence
uploads.

> **Important:** This is a prototype, not a counterfeit detector. The built-in
> listings and complaint records are fictional. Amazon product details come
> from RapidAPI and do not include AsliCheck complaint data. The app does not
> contact sellers, submit reports to marketplaces, or verify the authenticity
> of products or documents. The current Amazon lookup shows listing metadata;
> it does not analyze review text or determine whether a product is counterfeit.

## Features

- Browse fictional sample listings and complaint records.
- Look up one Amazon product by ASIN using the Scout - Amazon Data API.
- See a quick summary of Amazon listing details, including a cautious
  interpretation of the aggregate star rating and rating count, then optionally
  follow a five-screen product, seller, price, payment, and purchase-decision
  checklist.
- Extract visible text from up to five product screenshots or images using
  OCR.space. This is text extraction, not image or authenticity analysis.
- Generate an editable seller message from selected concerns. Copy and send it
  yourself; AsliCheck does not contact sellers or receive replies.
- Save, compare, and export assessments. Saved assessments are private to the
  signed-in account.
- Create an account and save parcel reports and evidence privately through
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
| `SUPABASE_PUBLISHABLE_KEY` | Accounts, uploads, and reports | Copy the publishable key (`sb_publishable_...`) from Supabase. Do not use a secret key. |
| `SUPABASE_STORAGE_BUCKET` | Private uploads | Optional; defaults to `aslicheck-private`. |
| `COOKIE_SECURE` | HTTPS deployments | Set to `true` on HTTPS hosting. Leave unset or `false` for local HTTP. |
| `AMAZON_RAPIDAPI_KEY` | Amazon lookup | Optional. Get a key for the Scout - Amazon Data API on RapidAPI. |
| `OCR_SPACE_API_KEY` | Photo text reading | Optional. Get a key from OCR.space. |

### Supabase setup

1. Create a Supabase project and enable email/password sign-in.
2. Create a **private** Storage bucket named `aslicheck-private`.
3. For a new Supabase project, run [`supabase_setup.sql`](./supabase_setup.sql)
   once in the Supabase SQL Editor. It creates the report and assessment tables
   with user-specific security policies. If you already ran an earlier version
   of this setup, run [`supabase_migration_assessments.sql`](./supabase_migration_assessments.sql)
   to add the saved-assessment table and policies; do not rerun the original
   setup script.
4. In **Project Settings → API Keys**, copy the **Publishable key**. Also copy
   the **Project URL** from the **Connect** dialog. Do not use the secret key:
   it bypasses Row Level Security and is not needed by this app.
5. Set the Supabase environment variables from the table above. For local
   PowerShell testing:

   ```powershell
   $env:SUPABASE_URL = "https://your-project-ref.supabase.co"
   $env:SUPABASE_PUBLISHABLE_KEY = "sb_publishable_your-key"
   $env:SUPABASE_STORAGE_BUCKET = "aslicheck-private"
   python app.py
   ```

6. Register in AsliCheck and confirm your email if Supabase requires it. If
   confirmation is enabled, configure the Supabase Auth Site URL for the
   address where you are testing.

#### Confirmation email not arriving?

The login page includes **Resend confirmation email**. Supabase's default
email sender is for development: it may only deliver to addresses belonging
to your Supabase organization, and sending is rate-limited. Check the spam
folder and the **Authentication → Users** page to see whether the account was
created. For local-only testing, you can turn off email confirmation in the
Supabase Email provider settings and create a fresh account. To send
confirmations to other addresses, configure a custom SMTP provider in the
Supabase Auth SMTP settings. Do not repeatedly request resends; wait if you
reach the provider's rate limit.

The app sends the publishable key as the `apikey` and uses the signed-in user's
access token for authenticated requests. The legacy `SUPABASE_ANON_KEY` is
accepted as a temporary compatibility fallback, but new setups should use
`SUPABASE_PUBLISHABLE_KEY`. The app does not need a secret key. Never commit
API keys, passwords, tokens, or real `.env` files.

### Amazon product lookup

Set `AMAZON_RAPIDAPI_KEY` to a key for the Scout - Amazon Data API on RapidAPI.
The lookup accepts an Amazon product URL containing an ASIN, supported short
links such as `amzn.in/d/<ASIN>`, or a 10-character ASIN. It requests product
data for the US region; it does not search the full Amazon catalog by product
name.

### OCR photo reading

Set `OCR_SPACE_API_KEY` to enable OCR.space photo reading. Images must be JPG or
PNG. If OCR is unavailable, you can continue without photo reading.

## Upload and privacy notes

- Seller messages are prepared for manual sending and are never sent by
  AsliCheck. They are included in a saved assessment only if you choose to save
  it. Seller replies and seller documents are not received by the app.
- Product-image uploads are sent to OCR.space for visible-text extraction and
  are not stored by AsliCheck. OCR does not identify visual inconsistencies or
  authenticate a product.
- Parcel report evidence accepts JPG/PNG and is stored privately in Supabase
  with the report.
- Uploads are checked for extension, file signature, and size (4 MB combined
  per request). These checks are not malware scanning or authenticity
  verification.
- Parcel reports and evidence are stored in Supabase until removed; there is no
  in-app report download/delete page. Saved assessments can be removed from
  **Saved checks**.
- Order IDs and descriptions are stored as submitted. Do not use real personal
  or order information unless you have configured and reviewed your Supabase
  project's access and retention settings.
- Seller names, product observations, payment answers, and assessments are
  based on information entered by the user. The app does not independently
  verify seller identity, business records, price history, payment protection,
  product authenticity, or the user's observations. Recommendations are not
  guarantees.
- If you used an earlier version to upload simulated seller proof, those files
  and rows are not removed automatically. Review and remove any old files and
  rows from Supabase Storage and the `aslicheck_proofs` table if no longer
  needed. The current version no longer uses that table.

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
   `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, and `COOKIE_SECURE=true`. Set
   `SUPABASE_STORAGE_BUCKET` if you use a bucket name other than the default.
4. Add `AMAZON_RAPIDAPI_KEY` and `OCR_SPACE_API_KEY` if you want those optional
   integrations.
5. Deploy. `vercel.json` includes the `templates` and `static` directories
   required by the app.

## Project files

- `app.py` — Flask routes and integrations.
- `assessment.py` — user-answer-based findings and message generation.
- `data.py` — fictional sample listings and complaint records.
- `templates/` — HTML pages.
- `static/` — styles and images used by the pages.
- `test_app.py` — automated tests.
- `supabase_setup.sql` — Supabase tables and row/storage security policies.
- `supabase_migration_assessments.sql` — add saved assessments to an existing
  Supabase setup.
