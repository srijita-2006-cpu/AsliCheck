# Load Flask and demo data.
import json
import os
import re
import uuid
from functools import wraps
import urllib.error
import urllib.request
from urllib.parse import parse_qs
from urllib.parse import quote
from urllib.parse import urlencode
from urllib.parse import urlparse

from flask import Flask
from flask import g
from flask import render_template
from flask import Response
from flask import request
from flask import session
from flask import redirect
from flask import url_for
from werkzeug.utils import secure_filename

import data
from assessment import build_assessment_summary
from assessment import parse_price
from assessment import summarize_rating_signal


OCR_SPACE_ENDPOINT = "https://api.ocr.space/parse/image"
AMAZON_RAPIDAPI_HOST = "scout-amazon-data.p.rapidapi.com"
SUPABASE_BUCKET = "aslicheck-private"
MAX_UPLOAD_SIZE = 4 * 1024 * 1024
MAX_REQUEST_SIZE = MAX_UPLOAD_SIZE + 64 * 1024
ASIN_HELP_TEXT = (
    "Most reliable way to find the ASIN on Amazon:\n"
    "1. Open the exact product listing in Amazon (choose the correct size, "
    "color, or variant).\n"
    "2. Scroll down to Product specifications or Product information.\n"
    "3. Find the Item details section.\n"
    "4. Copy the ASIN shown there. It is a 10-character code.\n"
    "5. Paste that code here and search again."
)


class SupabaseError(Exception):
    def __init__(
        self,
        message,
        status_code=None,
        error_code=None,
        response_message=None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.response_message = response_message


# Create the app and use the secret key from the environment.
app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY")
app.config["MAX_CONTENT_LENGTH"] = MAX_REQUEST_SIZE
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = (
    os.environ.get("COOKIE_SECURE", "").casefold() == "true"
)


def supabase_request(
    path,
    method="GET",
    payload=None,
    access_token=None,
    body=None,
    content_type="application/json",
    extra_headers=None,
):
    project_url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    api_key = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "").strip()
    if api_key == "":
        api_key = os.environ.get("SUPABASE_ANON_KEY", "").strip()
    if project_url == "" or api_key == "":
        raise SupabaseError(
            "Supabase is not configured. Set SUPABASE_URL and "
            "SUPABASE_PUBLISHABLE_KEY."
        )

    if body is None and payload is not None:
        body = json.dumps(payload).encode("utf-8")

    request_headers = {"apikey": api_key}
    if access_token:
        request_headers["Authorization"] = "Bearer " + access_token
    elif not os.environ.get("SUPABASE_PUBLISHABLE_KEY", "").strip():
        request_headers["Authorization"] = "Bearer " + api_key
    if body is not None and content_type is not None:
        request_headers["Content-Type"] = content_type
    if extra_headers is not None:
        request_headers.update(extra_headers)

    api_request = urllib.request.Request(
        project_url + "/" + path.lstrip("/"),
        data=body,
        headers=request_headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(api_request, timeout=30) as response:
            response_text = response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        error_code = None
        response_message = None
        try:
            error_data = json.loads(error.read().decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            error_data = None
        if isinstance(error_data, dict):
            response_code = error_data.get(
                "code",
                error_data.get("error_code", error_data.get("error")),
            )
            if isinstance(response_code, str):
                error_code = response_code
            response_detail = error_data.get(
                "message",
                error_data.get("msg", error_data.get("error_description")),
            )
            if isinstance(response_detail, str):
                response_message = response_detail[:300]
        raise SupabaseError(
            "Supabase request failed (HTTP " + str(error.code) + ").",
            error.code,
            error_code,
            response_message,
        ) from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise SupabaseError("Supabase could not be reached.") from error
    except UnicodeDecodeError as error:
        raise SupabaseError("Supabase returned an unreadable response.") from error

    if response_text == "":
        return None

    try:
        return json.loads(response_text)
    except json.JSONDecodeError as error:
        raise SupabaseError("Supabase returned an unreadable response.") from error


def validate_upload(upload, allowed_extensions, label):
    file_name = secure_filename(os.path.basename(upload.filename or ""))
    if file_name == "":
        return None, label + ": choose a file."

    extension = os.path.splitext(file_name)[1].casefold()
    if extension not in allowed_extensions:
        allowed = ", ".join(sorted(allowed_extensions))
        return None, label + ": use one of these file types: " + allowed + "."

    file_bytes = upload.read(MAX_UPLOAD_SIZE + 1)
    if len(file_bytes) == 0:
        return None, label + ": the selected file is empty."
    if len(file_bytes) > MAX_UPLOAD_SIZE:
        return None, label + ": the file must be 4 MB or smaller."

    if extension == ".pdf":
        file_signature_matches = file_bytes.startswith(b"%PDF-")
        content_type = "application/pdf"
    elif extension in (".jpg", ".jpeg"):
        file_signature_matches = file_bytes.startswith(b"\xff\xd8\xff")
        content_type = "image/jpeg"
    else:
        file_signature_matches = file_bytes.startswith(
            b"\x89PNG\r\n\x1a\n"
        )
        content_type = "image/png"

    if not file_signature_matches:
        return None, label + ": the file contents do not match its extension."

    return {
        "file_name": file_name,
        "extension": extension,
        "content_type": content_type,
        "contents": file_bytes,
    }, ""


def upload_private_file(upload, user_id, record_id, access_token):
    bucket = os.environ.get("SUPABASE_STORAGE_BUCKET", SUPABASE_BUCKET).strip()
    if bucket == "":
        raise SupabaseError("Set SUPABASE_STORAGE_BUCKET to your private bucket name.")

    object_path = (
        user_id
        + "/"
        + record_id
        + "/"
        + uuid.uuid4().hex
        + upload["extension"]
    )
    storage_path = "storage/v1/object/" + quote(bucket, safe="")
    storage_path += "/" + quote(object_path, safe="/")
    supabase_request(
        storage_path,
        method="POST",
        access_token=access_token,
        body=upload["contents"],
        content_type=upload["content_type"],
        extra_headers={"x-upsert": "false"},
    )
    return {
        "file_name": upload["file_name"],
        "object_path": object_path,
    }


def insert_private_rows(table_name, rows, access_token):
    supabase_request(
        "rest/v1/" + quote(table_name, safe=""),
        method="POST",
        payload=rows,
        access_token=access_token,
        extra_headers={"Prefer": "return=minimal"},
    )


def delete_private_uploads(object_paths, access_token):
    bucket = os.environ.get("SUPABASE_STORAGE_BUCKET", SUPABASE_BUCKET).strip()
    if len(object_paths) == 0:
        return

    storage_path = "storage/v1/object/" + quote(bucket, safe="")
    try:
        supabase_request(
            storage_path,
            method="DELETE",
            payload={"prefixes": object_paths},
            access_token=access_token,
        )
    except SupabaseError as error:
        app.logger.error(
            "Could not remove incomplete private uploads: %s",
            error,
        )


def set_auth_cookies(response, token_data):
    secure_cookie = app.config["SESSION_COOKIE_SECURE"]
    response.set_cookie(
        "aslicheck-access-token",
        token_data["access_token"],
        max_age=int(token_data.get("expires_in", 3600)),
        httponly=True,
        secure=secure_cookie,
        samesite="Lax",
    )
    refresh_token = token_data.get("refresh_token")
    if isinstance(refresh_token, str) and refresh_token != "":
        response.set_cookie(
            "aslicheck-refresh-token",
            refresh_token,
            max_age=60 * 60 * 24 * 30,
            httponly=True,
            secure=secure_cookie,
            samesite="Lax",
        )


def clear_auth_cookies(response):
    response.delete_cookie(
        "aslicheck-access-token",
        httponly=True,
        secure=app.config["SESSION_COOKIE_SECURE"],
        samesite="Lax",
    )
    response.delete_cookie(
        "aslicheck-refresh-token",
        httponly=True,
        secure=app.config["SESSION_COOKIE_SECURE"],
        samesite="Lax",
    )


def safe_next_url(target):
    if (
        not isinstance(target, str)
        or not target.startswith("/")
        or target.startswith("//")
        or "\\" in target
    ):
        return url_for("home")
    parsed_target = urlparse(target)
    if parsed_target.netloc != "" or parsed_target.scheme != "":
        return url_for("home")
    return target


def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        access_token = request.cookies.get("aslicheck-access-token", "")
        if access_token == "":
            return redirect(url_for("login", next=request.path))

        try:
            user = supabase_request(
                "auth/v1/user",
                access_token=access_token,
            )
        except SupabaseError as error:
            if error.status_code != 401:
                session["auth_message"] = str(error)
                return redirect(url_for("login", next=request.path))

            refresh_token = request.cookies.get("aslicheck-refresh-token", "")
            if refresh_token == "":
                response = redirect(url_for("login", next=request.path))
                return clear_auth_cookies(response)

            try:
                token_data = supabase_request(
                    "auth/v1/token?grant_type=refresh_token",
                    method="POST",
                    payload={"refresh_token": refresh_token},
                )
                if (
                    not isinstance(token_data, dict)
                    or not isinstance(token_data.get("access_token"), str)
                    or not isinstance(token_data.get("user"), dict)
                    or not isinstance(token_data["user"].get("id"), str)
                ):
                    raise SupabaseError(
                        "Supabase did not return a valid refreshed session."
                    )
                user = token_data.get("user")
                g.refreshed_auth_tokens = token_data
            except (SupabaseError, AttributeError):
                response = redirect(url_for("login", next=request.path))
                return clear_auth_cookies(response)

        if not isinstance(user, dict) or not isinstance(user.get("id"), str):
            response = redirect(url_for("login", next=request.path))
            return clear_auth_cookies(response)

        g.current_user = user
        g.access_token = getattr(g, "refreshed_auth_tokens", {}).get(
            "access_token",
            access_token,
        )
        return view(*args, **kwargs)

    return wrapped_view


@app.after_request
def update_auth_cookies(response):
    token_data = getattr(g, "refreshed_auth_tokens", None)
    if isinstance(token_data, dict):
        set_auth_cookies(response, token_data)
    return response


# Add https when the pasted text has no website scheme.
def add_scheme(link_text):
    cleaned_link = link_text.strip()
    if cleaned_link.startswith("http://"):
        return cleaned_link
    if cleaned_link.startswith("https://"):
        return cleaned_link
    return "https://" + cleaned_link


# Check that the pasted text is a website link.
def is_valid_link(link_text):
    if link_text == "":
        return False

    full_link = add_scheme(link_text)
    parsed_link = urlparse(full_link)
    if parsed_link.scheme != "http":
        if parsed_link.scheme != "https":
            return False

    if parsed_link.netloc == "":
        return False
    if "." not in parsed_link.netloc:
        return False

    return True


# Build the data.py link format from a pasted website link.
def get_demo_match(link_text):
    full_link = add_scheme(link_text)
    parsed_link = urlparse(full_link)
    match_link = parsed_link.netloc + parsed_link.path
    return match_link


# Extract an ASIN only from a recognized Amazon product URL.
def get_amazon_asin(link_text):
    parsed_link = urlparse(add_scheme(link_text))
    hostname = (parsed_link.hostname or "").casefold()
    amazon_domains = [
        "amazon.com",
        "amazon.in",
        "amazon.ca",
        "amazon.de",
        "amazon.fr",
        "amazon.it",
        "amazon.es",
        "amazon.nl",
        "amazon.se",
        "amazon.pl",
        "amazon.sg",
        "amazon.ae",
        "amazon.sa",
        "amazon.eg",
        "amazon.co.uk",
        "amazon.co.jp",
        "amazon.com.au",
        "amazon.com.mx",
        "amazon.com.br",
        "amazon.com.tr",
        "amzn.in",
    ]
    is_amazon_domain = False
    for domain in amazon_domains:
        if hostname == domain or hostname.endswith("." + domain):
            is_amazon_domain = True
            break
    if not is_amazon_domain:
        asin_pattern = re.compile(r"[A-Z0-9]{10}", re.IGNORECASE)
        if asin_pattern.fullmatch(link_text.strip()):
            return link_text.strip().upper()
        return None

    asin_pattern = re.compile(r"[A-Z0-9]{10}", re.IGNORECASE)
    path_match = re.search(
        r"/(?:dp|d|gp/product|gp/aw/d)/([A-Z0-9]{10})(?:[/?]|$)",
        parsed_link.path,
        re.IGNORECASE,
    )
    if path_match is not None:
        return path_match.group(1).upper()

    for asin in parse_qs(parsed_link.query).get("asin", []):
        if asin_pattern.fullmatch(asin):
            return asin.upper()

    return None


# Look up an Amazon ASIN through RapidAPI and adapt it to the listing view.
def fetch_amazon_listing(asin):
    api_key = os.environ.get("AMAZON_RAPIDAPI_KEY", "").strip()
    if api_key == "":
        return None, "Amazon lookup is unavailable. Set AMAZON_RAPIDAPI_KEY and try again."

    query = urlencode({"region": "US", "asin": asin})
    api_url = "https://" + AMAZON_RAPIDAPI_HOST + "/Amazon-Product-Data?" + query
    api_request = urllib.request.Request(
        api_url,
        headers={
            "x-rapidapi-key": api_key,
            "x-rapidapi-host": AMAZON_RAPIDAPI_HOST,
        },
    )

    try:
        with urllib.request.urlopen(api_request, timeout=30) as response:
            response_text = response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None, (
                "Amazon could not find a product for that ASIN in the US "
                "catalog. Confirm that the code matches the exact product "
                "variant.\n\n" + ASIN_HELP_TEXT
            )
        return None, "Amazon API returned HTTP " + str(error.code) + "."
    except (urllib.error.URLError, TimeoutError):
        return None, "Amazon API could not be reached. Try again."
    except UnicodeDecodeError:
        return None, "Amazon API returned an unreadable response."

    try:
        response_data = json.loads(response_text)
    except json.JSONDecodeError:
        return None, "Amazon API returned an unreadable response."

    if not isinstance(response_data, dict):
        return None, "Amazon API returned an unexpected response."

    product_name = response_data.get("product_name")
    if not isinstance(product_name, str) or product_name.strip() == "":
        return None, (
            "Amazon returned no product details for that ASIN. It may not be "
            "available in the US catalog. Confirm the code and product "
            "variant.\n\n" + ASIN_HELP_TEXT
        )

    price_info = response_data.get("price_info", {})
    price = None
    if isinstance(price_info, dict):
        price = price_info.get("Price", price_info.get("price"))
    if price is None:
        price = response_data.get("price", response_data.get("Price"))
    if not isinstance(price, (str, int, float)):
        price = None

    product_rating = response_data.get("star_rating")
    if not isinstance(product_rating, (str, int, float)):
        product_rating = None

    rating_count = response_data.get("num_ratings")
    if not isinstance(rating_count, (str, int)):
        rating_count = None

    availability = response_data.get("product_availability")
    if not isinstance(availability, str):
        availability = None

    listing = {
        "listing_id": "AMAZON-" + asin,
        "link": "https://www.amazon.com/dp/" + asin,
        "asin": asin,
        "product_name": product_name.strip(),
        "seller_name": None,
        "price": price,
        "product_rating": product_rating,
        "rating_count": rating_count,
        "rating_signal": summarize_rating_signal(product_rating, rating_count),
        "availability": availability,
        "price_currency": "USD",
        "source": "amazon_api",
        "batch_code": None,
    }
    return listing, ""


# Send one photo to OCR.space and return readable text or a clear error.
def read_photo_text(photo_bytes, file_name):
    api_key = os.environ.get("OCR_SPACE_API_KEY")
    if api_key is None:
        return "", "OCR is unavailable. Set OCR_SPACE_API_KEY and try again."
    if api_key.strip() == "":
        return "", "OCR is unavailable. Set OCR_SPACE_API_KEY and try again."

    safe_name = os.path.basename(file_name)
    safe_name = safe_name.replace('"', "")
    boundary = "----AsliCheckPhotoBoundary"
    body = b""
    body += ("--" + boundary + "\r\n").encode("utf-8")
    body += b'Content-Disposition: form-data; name="language"\r\n\r\n'
    body += b"eng\r\n"
    body += ("--" + boundary + "\r\n").encode("utf-8")
    body += b'Content-Disposition: form-data; name="isOverlayRequired"\r\n\r\n'
    body += b"false\r\n"
    body += ("--" + boundary + "\r\n").encode("utf-8")
    body += (
        'Content-Disposition: form-data; name="file"; filename="'
        + safe_name
        + '"\r\n'
    ).encode("utf-8")
    body += b"Content-Type: application/octet-stream\r\n\r\n"
    body += photo_bytes
    body += b"\r\n"
    body += ("--" + boundary + "--\r\n").encode("utf-8")

    ocr_request = urllib.request.Request(
        OCR_SPACE_ENDPOINT,
        data=body,
        headers={
            "apikey": api_key,
            "Content-Type": "multipart/form-data; boundary=" + boundary,
        },
    )

    try:
        with urllib.request.urlopen(ocr_request, timeout=30) as response:
            response_text = response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        error_message = "OCR service returned HTTP " + str(error.code) + "."
        return "", error_message
    except (urllib.error.URLError, TimeoutError):
        return "", "OCR service could not be reached. Try again."
    except UnicodeDecodeError:
        return "", "OCR service returned an unreadable response."

    try:
        response_data = json.loads(response_text)
    except json.JSONDecodeError:
        return "", "OCR service returned an unreadable response."

    if not isinstance(response_data, dict):
        return "", "OCR service returned an unreadable response."

    if response_data.get("IsErroredOnProcessing") is True:
        error_message = response_data.get("ErrorMessage", "")
        if isinstance(error_message, list):
            if len(error_message) > 0:
                error_message = str(error_message[0])
        if not isinstance(error_message, str):
            error_message = ""
        if error_message == "":
            error_message = "OCR could not read this photo. Try another image."
        return "", error_message

    parsed_results = response_data.get("ParsedResults", [])
    recognized_text = ""
    if isinstance(parsed_results, list):
        for result in parsed_results:
            if isinstance(result, dict):
                parsed_text = result.get("ParsedText", "")
                if isinstance(parsed_text, str):
                    recognized_text = recognized_text + parsed_text + "\n"

    if recognized_text.strip() == "":
        return "", "OCR found no readable text in this photo."

    return recognized_text[:2000], ""


# Return a clear message when the uploaded photo exceeds the size limit.
@app.errorhandler(413)
def upload_too_large(error):
    if request.path == "/submit-report":
        session["report_form_message"] = (
            "The evidence uploads must be 4 MB or smaller in total."
        )
        return redirect(url_for("report", form="1"))
    session["ocr_message"] = "Photo must be 4 MB or smaller."
    return redirect(url_for("home"))


# Read Yes/No/Not sure answers and split them into warning groups.
def check_unknown_answers():
    answers = {}
    answers["return_policy"] = request.form.get("return_policy", "not_sure")
    answers["seller_contact"] = request.form.get("seller_contact", "not_sure")
    answers["new_seller"] = request.form.get("new_seller", "not_sure")
    answers["spelling"] = request.form.get("spelling", "not_sure")
    answers["low_price"] = request.form.get("low_price", "not_sure")

    warning_signs = []
    not_checked_signs = []

    if answers["return_policy"] == "no":
        warning_signs.append("The return policy is unclear or missing.")
    if answers["return_policy"] == "not_sure":
        not_checked_signs.append("Whether the return policy is clear.")

    if answers["seller_contact"] == "no":
        warning_signs.append("Seller contact information may be incomplete.")
    if answers["seller_contact"] == "not_sure":
        not_checked_signs.append("Whether seller contact details are complete.")

    if answers["new_seller"] == "yes":
        warning_signs.append("The seller is new or barely rated.")
    if answers["new_seller"] == "not_sure":
        not_checked_signs.append("Whether the seller is new or barely rated.")

    if answers["spelling"] == "yes":
        warning_signs.append("The description has noticeable spelling mistakes.")
    if answers["spelling"] == "not_sure":
        not_checked_signs.append("Whether the description has spelling mistakes.")

    if answers["low_price"] == "yes":
        warning_signs.append("The price is far below the usual price.")
    if answers["low_price"] == "not_sure":
        not_checked_signs.append("Whether the price is far below usual.")

    return warning_signs, not_checked_signs, answers


# Show the Home screen and any result from the latest link check.
@app.route("/")
def home():
    message = session.pop("home_message", "")
    ocr_message = session.pop("ocr_message", "")
    ocr_text = session.pop("ocr_text", "")
    link_text = session.get("checked_link", "")
    listing = session.get("checked_listing")
    unknown_answered = session.get("unknown_answered", False)
    warning_signs = session.get("warning_signs", [])
    not_checked_signs = session.get("not_checked_signs", [])
    unknown_answers = session.get("unknown_answers", {})
    product_name = session.get("unknown_product_name", "")
    product_price = session.get("unknown_product_price", "")
    amazon_search_open = session.pop("amazon_search_open", False)
    amazon_search_query = session.pop("amazon_search_query", "")
    amazon_search_result = session.pop("amazon_search_result", None)
    amazon_search_message = session.pop("amazon_search_message", "")
    reviewed_complaints = []
    if listing is not None:
        listing_id = listing["listing_id"]
        reviewed_complaints = data.get_reviewed_complaints(listing_id)

    return render_template(
        "home.html",
        message=message,
        ocr_message=ocr_message,
        ocr_text=ocr_text,
        link_text=link_text,
        listing=listing,
        unknown_answered=unknown_answered,
        warning_signs=warning_signs,
        not_checked_signs=not_checked_signs,
        unknown_answers=unknown_answers,
        product_name=product_name,
        product_price=product_price,
        reviewed_complaints=reviewed_complaints,
        amazon_search_open=amazon_search_open,
        amazon_search_query=amazon_search_query,
        amazon_search_result=amazon_search_result,
        amazon_search_message=amazon_search_message,
        active_step=1,
        assessment_steps=ASSESSMENT_STEPS,
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    message = session.pop("auth_message", "")
    next_url = safe_next_url(request.values.get("next", ""))
    email_value = request.values.get("email", "").strip()

    if request.method == "POST":
        email = request.form.get("email", "").strip()
        email_value = email
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if "@" not in email or " " in email:
            message = "Enter a valid email address."
        elif len(password) < 8:
            message = "Use a password with at least 8 characters."
        elif password != confirm_password:
            message = "The passwords do not match."
        else:
            try:
                token_data = supabase_request(
                    "auth/v1/signup",
                    method="POST",
                    payload={"email": email, "password": password},
                )
            except SupabaseError as error:
                message = error.response_message or str(error)
            else:
                if isinstance(token_data, dict) and token_data.get("access_token"):
                    response = redirect(next_url)
                    session["account_signed_in"] = True
                    set_auth_cookies(response, token_data)
                    return response
                message = (
                    "Account created. Check your email to confirm it, then sign in."
                )

    return render_template(
        "account.html",
        mode="register",
        message=message,
        next_url=next_url,
        email_value=email_value,
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    message = session.pop("auth_message", "")
    next_url = safe_next_url(request.values.get("next", ""))
    email_value = request.values.get("email", "").strip()

    if request.method == "POST":
        email = request.form.get("email", "").strip()
        email_value = email
        password = request.form.get("password", "")
        if email == "" or password == "":
            message = "Enter your email and password."
        else:
            try:
                token_data = supabase_request(
                    "auth/v1/token?grant_type=password",
                    method="POST",
                    payload={"email": email, "password": password},
                )
            except SupabaseError as error:
                error_code = (error.error_code or "").casefold()
                response_message = (error.response_message or "").strip()
                normalized_message = response_message.casefold()
                if (
                    error_code == "email_not_confirmed"
                    or "email not confirmed" in normalized_message
                ):
                    message = (
                        "Confirm your email using the Supabase confirmation "
                        "message, then try signing in again. Check your spam "
                        "folder if you cannot find it."
                    )
                elif error_code in ("invalid_credentials", "invalid_grant") or (
                    "invalid login credentials" in normalized_message
                ):
                    message = (
                        "Email or password was not accepted. Check both and "
                        "make sure the account belongs to this Supabase project."
                    )
                elif "invalid api key" in normalized_message:
                    message = (
                        "Supabase rejected the API key. Check that "
                        "SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY belong to "
                        "the same project."
                    )
                elif response_message:
                    message = "Supabase sign-in failed: " + response_message
                elif error.status_code in (400, 401):
                    message = (
                        "Supabase rejected the sign-in request (HTTP "
                        + str(error.status_code)
                        + "). Check the account, email confirmation, and "
                        "project configuration."
                    )
                else:
                    message = str(error)
            else:
                if (
                    isinstance(token_data, dict)
                    and isinstance(token_data.get("access_token"), str)
                    and isinstance(token_data.get("refresh_token"), str)
                ):
                    response = redirect(next_url)
                    session["account_signed_in"] = True
                    set_auth_cookies(response, token_data)
                    return response
                message = "Supabase did not return a valid sign-in session."

    return render_template(
        "account.html",
        mode="login",
        message=message,
        next_url=next_url,
        email_value=email_value,
    )


@app.route("/resend-confirmation", methods=["POST"])
def resend_confirmation():
    email = request.form.get("email", "").strip()
    next_url = safe_next_url(request.form.get("next", ""))

    if "@" not in email or " " in email:
        message = "Enter the email address you used to create your account."
    else:
        try:
            supabase_request(
                "auth/v1/resend",
                method="POST",
                payload={"type": "signup", "email": email},
            )
        except SupabaseError as error:
            if error.status_code == 429:
                message = (
                    "Supabase is limiting confirmation emails. Wait before "
                    "trying again, or configure a custom SMTP provider."
                )
            elif error.response_message:
                message = (
                    "Supabase could not resend the confirmation: "
                    + error.response_message
                )
            else:
                message = str(error)
        else:
            message = (
                "If this address has a pending signup, Supabase has accepted "
                "a request to resend its confirmation email. Check your "
                "inbox and spam folder. If it still does not arrive, see the "
                "email-delivery setup note below."
            )

    return render_template(
        "account.html",
        mode="login",
        message=message,
        next_url=next_url,
        email_value=email,
    )


@app.route("/logout", methods=["POST"])
def logout():
    access_token = request.cookies.get("aslicheck-access-token", "")
    session.clear()
    if access_token != "":
        try:
            supabase_request(
                "auth/v1/logout",
                method="POST",
                access_token=access_token,
            )
        except SupabaseError as error:
            session["home_message"] = (
                "Signed out in this browser. " + str(error)
            )

    response = redirect(url_for("home"))
    return clear_auth_cookies(response)


# Search one Amazon product by ASIN and show its details in the footer dialog.
@app.route("/amazon-product-search", methods=["POST"])
def amazon_product_search():
    search_query = request.form.get("query", "").strip()
    asin = get_amazon_asin(search_query)

    session["amazon_search_open"] = True
    session["amazon_search_query"] = search_query
    session["amazon_search_result"] = None
    session.pop("amazon_assessment_listing", None)
    if asin is None:
        session["amazon_search_message"] = (
            "We couldn't find a valid ASIN in that input. Paste an Amazon "
            "product link or enter the 10-character ASIN.\n\n" + ASIN_HELP_TEXT
        )
    else:
        listing, message = fetch_amazon_listing(asin)
        session["amazon_search_result"] = listing
        if listing is not None:
            session["amazon_assessment_listing"] = listing
        session["amazon_search_message"] = message

    return redirect(url_for("home"))


@app.route("/assessment/start-amazon", methods=["POST"])
def start_amazon_assessment():
    listing = session.pop("amazon_assessment_listing", None)
    if not isinstance(listing, dict) or listing.get("source") != "amazon_api":
        session["home_message"] = (
            "Search for an Amazon product first, then continue to its "
            "purchase assessment."
        )
        return redirect(url_for("home"))

    asin = listing.get("asin")
    product_name = listing.get("product_name")
    if (
        not isinstance(asin, str)
        or re.fullmatch(r"[A-Z0-9]{10}", asin, re.IGNORECASE) is None
        or not isinstance(product_name, str)
        or product_name.strip() == ""
    ):
        session["home_message"] = (
            "The product details could not be carried into the assessment. "
            "Search for the product again."
        )
        return redirect(url_for("home"))

    session.pop("purchase_assessment", None)
    assessment = get_purchase_assessment()
    price = listing.get("price")
    assessment["product"] = {
        "name": product_name.strip(),
        "url": "https://www.amazon.com/dp/" + asin.upper(),
        "current_price": "" if price is None else str(price),
        "usual_price": "",
        "currency": listing.get("price_currency", "USD"),
        "source_note": "Amazon product-data API",
    }
    assessment["seller"]["name"] = str(listing.get("seller_name") or "")
    session["purchase_assessment"] = assessment
    return redirect(url_for("assessment_seller"))


# Check uploaded photo text without saving the image.
@app.route("/read-photo", methods=["POST"])
def read_uploaded_photo():
    photos = request.files.getlist("photos")
    if not photos:
        photo = request.files.get("photo")
        if photo is not None:
            photos = [photo]
    photos = [photo for photo in photos if photo.filename != ""]
    if not photos:
        session["ocr_message"] = "Choose a photo first."
        return redirect(url_for("home"))

    if len(photos) > 5:
        session["ocr_message"] = "Upload no more than 5 images at a time."
        return redirect(url_for("home"))

    recognized_text = []
    ocr_errors = []
    for photo in photos:
        validated_photo, upload_error = validate_upload(
            photo,
            {".jpg", ".jpeg", ".png"},
            photo.filename or "Photo",
        )
        if upload_error:
            session["ocr_text"] = ""
            session["ocr_message"] = upload_error
            return redirect(url_for("home"))

        ocr_text, ocr_message = read_photo_text(
            validated_photo["contents"],
            validated_photo["file_name"],
        )
        if ocr_text:
            recognized_text.append(
                validated_photo["file_name"] + ":\n" + ocr_text
            )
        if ocr_message:
            ocr_errors.append(validated_photo["file_name"] + ": " + ocr_message)

    session["ocr_text"] = "\n\n".join(recognized_text)[:8000]
    session["ocr_message"] = " ".join(ocr_errors)
    return redirect(url_for("home"))


# Run OCR on the built-in parcel sample photo.
@app.route("/read-sample-photo", methods=["POST"])
def read_sample_photo():
    sample_path = os.path.join(
        app.static_folder,
        "images",
        "parcel.jpg",
    )
    with open(sample_path, "rb") as sample_file:
        photo_bytes = sample_file.read()

    ocr_text, ocr_message = read_photo_text(photo_bytes, "parcel.jpg")
    session["ocr_text"] = ocr_text
    session["ocr_message"] = ocr_message
    return redirect(url_for("home"))


# Validate a pasted link and find it in the demo data.
@app.route("/check", methods=["GET", "POST"])
def check_link():
    session["checked_link"] = ""
    session["checked_listing"] = None
    session["unknown_answered"] = False
    session["warning_signs"] = []
    session["not_checked_signs"] = []
    session["unknown_answers"] = {}
    session["unknown_product_name"] = ""
    session["unknown_product_price"] = ""
    session.pop("purchase_assessment", None)

    link_text = ""
    if request.method == "POST":
        link_text = request.form.get("link", "").strip()
    else:
        demo_name = request.args.get("demo", "")
        if demo_name == "charger-a":
            link_text = "demo.shop/charger-a"
        if demo_name == "charger-b":
            link_text = "demo.shop/charger-b"
        if demo_name == "earbuds":
            link_text = "demo.shop/earbuds"
        if demo_name == "power-bank":
            link_text = "demo.shop/power-bank"
        if demo_name == "sunscreen":
            link_text = "demo.shop/sunscreen"
        if demo_name == "xyz":
            link_text = "demo.shop/xyz"
    if link_text == "":
        session["home_message"] = "Please paste a valid link."
        return redirect(url_for("home"))

    if not is_valid_link(link_text):
        session["home_message"] = "Please paste a valid link."
        return redirect(url_for("home"))

    full_link = add_scheme(link_text)
    match_link = get_demo_match(link_text)
    listing = data.find_listing(match_link)
    api_message = ""
    if listing is None:
        asin = get_amazon_asin(link_text)
        if asin is not None:
            listing, api_message = fetch_amazon_listing(asin)

    session["checked_link"] = full_link
    session["checked_listing"] = listing

    if listing is None:
        if api_message != "":
            session["home_message"] = api_message
        else:
            session["home_message"] = (
                "We have no complaints data. That does not mean it is safe."
            )
    else:
        session["home_message"] = ""

    return redirect(url_for("home"))


# Save answers for the not-found checklist.
@app.route("/check-unknown", methods=["POST"])
def check_unknown():
    warning_signs, not_checked_signs, answers = check_unknown_answers()
    session["unknown_answered"] = True
    session["warning_signs"] = warning_signs
    session["not_checked_signs"] = not_checked_signs
    session["unknown_answers"] = answers
    session["unknown_product_name"] = request.form.get("product_name", "").strip()
    session["unknown_product_price"] = request.form.get("product_price", "").strip()
    session["home_message"] = (
        "We have no complaints data. That does not mean it is safe."
    )
    return redirect(url_for("home"))


# Explain that seller contact and replies happen outside AsliCheck.
@app.route("/proof")
def proof():
    return render_template("proof.html")


ASSESSMENT_STEPS = [
    ("home", "Product"),
    ("assessment_seller", "Seller"),
    ("assessment_product", "Product & price"),
    ("assessment_safety", "Payment & parcel"),
    ("assessment_decision", "Decision"),
]
ASSESSMENT_STATUSES = {"yes", "no", "not_sure"}
COMMUNICATION_FLAG_VALUES = {
    "pressure",
    "off_platform",
    "contradictions",
    "guarantees",
}


def get_purchase_assessment():
    assessment = session.get("purchase_assessment")
    if isinstance(assessment, dict):
        return assessment

    listing = session.get("checked_listing")
    if not isinstance(listing, dict):
        listing = {}

    product_name = listing.get(
        "product_name",
        session.get("unknown_product_name", ""),
    )
    product_price = listing.get(
        "price",
        session.get("unknown_product_price", ""),
    )
    assessment = {
        "product": {
            "name": str(product_name or ""),
            "url": session.get("checked_link", ""),
            "current_price": str(product_price or ""),
            "usual_price": str(listing.get("usual_price") or ""),
            "currency": listing.get("price_currency", "INR"),
            "source_note": (
                "Fictional sample data"
                if listing.get("simulated_label")
                else (
                    "Amazon product-data API"
                    if listing.get("source") == "amazon_api"
                    else "Manual entry or unknown source"
                )
            ),
        },
        "seller": {
            "name": str(listing.get("seller_name") or ""),
            "profile_url": "",
            "identity_clear": "not_sure",
            "business_details": "not_sure",
            "contact_visible": "not_sure",
            "invoice_available": "not_sure",
            "authenticity_evidence": "not_sure",
            "communication_flags": [],
        },
        "product_checks": {
            "specifications_complete": "not_sure",
            "images_consistent": "not_sure",
            "description_specific": "not_sure",
        },
        "purchase": {
            "payment_method": "not_sure",
            "payment_protected": "not_sure",
            "advance_payment": "not_sure",
            "cod_available": "not_sure",
            "delivery_charges_clear": "not_sure",
            "tracking_available": "not_sure",
            "inspect_before_acceptance": "not_sure",
            "returns_clear": "not_sure",
        },
    }
    session["purchase_assessment"] = assessment
    return assessment


def render_assessment_step(template_name, active_step, **context):
    context["active_step"] = active_step
    context["assessment_steps"] = ASSESSMENT_STEPS
    return render_template(template_name, **context)


def form_status(form, field_name):
    value = form.get(field_name, "not_sure")
    if value not in ASSESSMENT_STATUSES:
        return "not_sure"
    return value


@app.route("/assessment/seller", methods=["GET", "POST"])
def assessment_seller():
    assessment = get_purchase_assessment()
    seller = assessment["seller"]
    message = ""
    if request.method == "POST":
        seller_name = request.form.get("seller_name", "").strip()
        profile_url = request.form.get("profile_url", "").strip()
        if len(seller_name) > 160:
            message = "Seller or business name must be 160 characters or fewer."
        elif len(profile_url) > 500:
            message = "Seller profile link must be 500 characters or fewer."
        elif profile_url and not is_valid_link(profile_url):
            message = "Enter a valid seller profile link, or leave it blank."
        else:
            seller = {
                "name": seller_name,
                "profile_url": add_scheme(profile_url) if profile_url else "",
                "identity_clear": form_status(request.form, "identity_clear"),
                "business_details": form_status(request.form, "business_details"),
                "contact_visible": form_status(request.form, "contact_visible"),
                "invoice_available": form_status(request.form, "invoice_available"),
                "authenticity_evidence": form_status(
                    request.form,
                    "authenticity_evidence",
                ),
                "communication_flags": [
                    flag
                    for flag in request.form.getlist("communication_flags")
                    if flag in COMMUNICATION_FLAG_VALUES
                ],
            }
            assessment["seller"] = seller
            session["purchase_assessment"] = assessment
            return redirect(url_for("assessment_product"))
        seller = {
            "name": seller_name,
            "profile_url": profile_url,
            "identity_clear": form_status(request.form, "identity_clear"),
            "business_details": form_status(request.form, "business_details"),
            "contact_visible": form_status(request.form, "contact_visible"),
            "invoice_available": form_status(request.form, "invoice_available"),
            "authenticity_evidence": form_status(
                request.form,
                "authenticity_evidence",
            ),
            "communication_flags": request.form.getlist("communication_flags"),
        }

    return render_assessment_step(
        "assessment_seller.html",
        2,
        seller=seller,
        message=message,
    )


@app.route("/assessment/product", methods=["GET", "POST"])
def assessment_product():
    assessment = get_purchase_assessment()
    product = assessment["product"]
    product_checks = assessment["product_checks"]
    message = ""
    if request.method == "POST":
        name = request.form.get("product_name", "").strip()
        current_price = request.form.get("current_price", "").strip()
        usual_price = request.form.get("usual_price", "").strip()
        if len(name) > 200:
            message = "Product name must be 200 characters or fewer."
        elif len(current_price) > 40 or len(usual_price) > 40:
            message = "Price entries must be 40 characters or fewer."
        elif current_price and parse_price(current_price) is None:
            message = "Enter a numeric current price, or leave it blank."
        elif usual_price and parse_price(usual_price) is None:
            message = "Enter a numeric usual price, or leave it blank."
        else:
            assessment["product"] = {
                "name": name,
                "url": product.get("url", ""),
                "current_price": current_price,
                "usual_price": usual_price,
                "currency": request.form.get("currency", "INR")[:8],
                "source_note": product.get("source_note", "Manual entry"),
            }
            assessment["product_checks"] = {
                "specifications_complete": form_status(
                    request.form,
                    "specifications_complete",
                ),
                "images_consistent": form_status(
                    request.form,
                    "images_consistent",
                ),
                "description_specific": form_status(
                    request.form,
                    "description_specific",
                ),
            }
            session["purchase_assessment"] = assessment
            return redirect(url_for("assessment_safety"))

        product = {
            "name": name,
            "url": product.get("url", ""),
            "current_price": current_price,
            "usual_price": usual_price,
            "currency": request.form.get("currency", "INR")[:8],
            "source_note": product.get("source_note", "Manual entry"),
        }
        product_checks = {
            "specifications_complete": form_status(
                request.form,
                "specifications_complete",
            ),
            "images_consistent": form_status(request.form, "images_consistent"),
            "description_specific": form_status(
                request.form,
                "description_specific",
            ),
        }

    return render_assessment_step(
        "assessment_product.html",
        3,
        product=product,
        product_checks=product_checks,
        message=message,
    )


@app.route("/assessment/safety", methods=["GET", "POST"])
def assessment_safety():
    assessment = get_purchase_assessment()
    purchase = assessment["purchase"]
    if request.method == "POST":
        payment_methods = {
            "retailer_checkout",
            "credit_or_debit_card",
            "digital_wallet",
            "bank_transfer",
            "cash_on_delivery",
            "not_sure",
        }
        payment_method = request.form.get("payment_method", "not_sure")
        if payment_method not in payment_methods:
            payment_method = "not_sure"
        assessment["purchase"] = {
            "payment_method": payment_method,
            "payment_protected": form_status(request.form, "payment_protected"),
            "advance_payment": form_status(request.form, "advance_payment"),
            "cod_available": form_status(request.form, "cod_available"),
            "delivery_charges_clear": form_status(
                request.form,
                "delivery_charges_clear",
            ),
            "tracking_available": form_status(
                request.form,
                "tracking_available",
            ),
            "inspect_before_acceptance": form_status(
                request.form,
                "inspect_before_acceptance",
            ),
            "returns_clear": form_status(request.form, "returns_clear"),
        }
        session["purchase_assessment"] = assessment
        return redirect(url_for("assessment_decision"))

    return render_assessment_step(
        "assessment_safety.html",
        4,
        purchase=purchase,
    )


@app.route("/assessment/decision")
def assessment_decision():
    assessment = get_purchase_assessment()
    summary = build_assessment_summary(assessment)
    saved_message = session.pop("assessment_saved_message", "")
    return render_assessment_step(
        "assessment_decision.html",
        5,
        assessment=assessment,
        summary=summary,
        saved_message=saved_message,
        save_prompt=request.args.get("save_prompt") == "1",
    )


@app.route("/assessment/export", methods=["POST"])
def export_assessment():
    assessment = get_purchase_assessment()
    summary = build_assessment_summary(assessment)
    custom_message = request.form.get("seller_message")
    if custom_message is not None and len(custom_message) > 2000:
        return Response(
            "The seller message must be 2,000 characters or fewer.",
            status=400,
            mimetype="text/plain",
        )
    if custom_message is not None:
        custom_message = custom_message.strip()
        summary["seller_message"] = custom_message
    export_data = {
        "product": assessment["product"],
        "seller_checks": assessment["seller"],
        "product_checks": assessment["product_checks"],
        "payment_and_delivery_checks": assessment["purchase"],
        "assessment": summary,
        "notice": (
            "This assessment reflects user-provided information and is not "
            "independent verification."
        ),
    }
    response = Response(
        json.dumps(export_data, indent=2, ensure_ascii=True),
        mimetype="application/json",
    )
    response.headers["Content-Disposition"] = (
        "attachment; filename=aslicheck-assessment.json"
    )
    return response


@app.route("/assessment/save", methods=["GET", "POST"])
@login_required
def save_assessment():
    if request.method == "GET":
        return redirect(url_for("assessment_decision", save_prompt="1"))

    assessment = get_purchase_assessment()
    summary = build_assessment_summary(assessment)
    custom_message = request.form.get("seller_message")
    if custom_message is not None and len(custom_message) > 2000:
        session["assessment_saved_message"] = (
            "The seller message must be 2,000 characters or fewer."
        )
        return redirect(url_for("assessment_decision"))
    if custom_message is not None:
        custom_message = custom_message.strip()
        summary["seller_message"] = custom_message
    saved_assessment = {
        "product": assessment["product"],
        "seller_checks": assessment["seller"],
        "product_checks": assessment["product_checks"],
        "payment_and_delivery_checks": assessment["purchase"],
        "assessment": summary,
    }
    try:
        supabase_request(
            "rest/v1/aslicheck_assessments",
            method="POST",
            payload=[
                {
                    "id": str(uuid.uuid4()),
                    "user_id": g.current_user["id"],
                    "product_name": assessment["product"].get("name", ""),
                    "product_url": assessment["product"].get("url", ""),
                    "recommendation": summary["recommendation"],
                    "assessment": saved_assessment,
                }
            ],
            access_token=g.access_token,
            extra_headers={"Prefer": "return=minimal"},
        )
    except SupabaseError as error:
        if error.status_code == 404:
            session["assessment_saved_message"] = (
                "The saved-assessment table is not set up. Run "
                "supabase_migration_assessments.sql in the Supabase SQL Editor."
            )
        else:
            session["assessment_saved_message"] = str(error)
    else:
        session["assessment_saved_message"] = (
            "Assessment saved privately to your shortlist."
        )
    return redirect(url_for("assessment_decision"))


@app.route("/assessments")
@login_required
def saved_assessments():
    query = urlencode(
        {
            "select": "id,product_name,product_url,recommendation,assessment,created_at",
            "user_id": "eq." + g.current_user["id"],
            "order": "created_at.desc",
        }
    )
    message = session.pop("assessments_message", "")
    try:
        assessments = supabase_request(
            "rest/v1/aslicheck_assessments?" + query,
            access_token=g.access_token,
        )
    except SupabaseError as error:
        assessments = []
        if error.status_code == 404:
            message = (
                "The saved-assessment table is not set up. Run "
                "supabase_migration_assessments.sql in the Supabase SQL Editor."
            )
        else:
            message = str(error)
    if not isinstance(assessments, list):
        assessments = []
    return render_template(
        "saved_assessments.html",
        assessments=assessments,
        message=message,
    )


@app.route("/assessments/compare", methods=["POST"])
@login_required
def compare_assessments():
    selected_ids = request.form.getlist("assessment_ids")
    normalized_ids = []
    try:
        for selected_id in selected_ids:
            normalized_ids.append(str(uuid.UUID(selected_id)))
    except (ValueError, AttributeError):
        session["assessments_message"] = "Select two valid saved assessments."
        return redirect(url_for("saved_assessments"))
    if len(set(normalized_ids)) != 2:
        session["assessments_message"] = (
            "Select exactly two different assessments to compare."
        )
        return redirect(url_for("saved_assessments"))

    query = urlencode(
        {
            "select": "id,product_name,product_url,recommendation,assessment,created_at",
            "user_id": "eq." + g.current_user["id"],
            "id": "in.(" + ",".join(normalized_ids) + ")",
            "order": "created_at.desc",
        }
    )
    try:
        assessments = supabase_request(
            "rest/v1/aslicheck_assessments?" + query,
            access_token=g.access_token,
        )
    except SupabaseError as error:
        session["assessments_message"] = str(error)
        return redirect(url_for("saved_assessments"))
    if not isinstance(assessments, list) or len(assessments) != 2:
        session["assessments_message"] = (
            "Both saved assessments must belong to your account."
        )
        return redirect(url_for("saved_assessments"))
    return render_template("compare_assessments.html", assessments=assessments)


@app.route("/assessments/delete", methods=["POST"])
@login_required
def delete_assessment():
    try:
        assessment_id = str(uuid.UUID(request.form.get("assessment_id", "")))
    except (ValueError, AttributeError):
        session["assessments_message"] = "Choose a valid saved assessment."
        return redirect(url_for("saved_assessments"))
    query = urlencode(
        {
            "id": "eq." + assessment_id,
            "user_id": "eq." + g.current_user["id"],
        }
    )
    try:
        supabase_request(
            "rest/v1/aslicheck_assessments?" + query,
            method="DELETE",
            access_token=g.access_token,
            extra_headers={"Prefer": "return=minimal"},
        )
    except SupabaseError as error:
        session["assessments_message"] = str(error)
    else:
        session["assessments_message"] = "Saved assessment removed."
    return redirect(url_for("saved_assessments"))


def render_report_page(
    report_open=False,
    report_submitted=False,
    batch_message="",
    report_form_message="",
    report_form_values=None,
):
    if not isinstance(report_form_values, dict):
        report_form_values = {}
    listing = session.get("checked_listing")
    batch_code = None
    if listing is not None:
        batch_code = listing.get("batch_code")

    parcel_batch_code = session.get("parcel_batch_code", "")
    return render_template(
        "report.html",
        batch_code=batch_code,
        report_open=report_open,
        report_submitted=report_submitted,
        batch_message=batch_message,
        report_form_message=report_form_message,
        report_form_values=report_form_values,
        parcel_batch_code=parcel_batch_code,
    )


# Open the post-purchase parcel batch-code check.
@app.route("/report")
@login_required
def report():
    return render_report_page(
        report_open=request.args.get("form") == "1",
        report_submitted=session.pop("report_submitted", False),
        batch_message=session.pop("batch_message", ""),
        report_form_message=session.pop("report_form_message", ""),
    )


# Compare the parcel code with the code saved for the listing.
@app.route("/compare-batch", methods=["POST"])
@login_required
def compare_batch():
    listing = session.get("checked_listing")
    expected_batch = None
    if listing is not None:
        expected_batch = listing.get("batch_code")

    parcel_batch = request.form.get("batch_code", "").strip()
    session["parcel_batch_code"] = parcel_batch
    if len(parcel_batch) > 120:
        session["batch_message"] = "Batch code must be 120 characters or fewer."
    elif expected_batch is None:
        session["batch_message"] = "No batch code is available on the listing."
    elif parcel_batch == "":
        session["batch_message"] = "Enter the batch code on the parcel."
    elif parcel_batch.casefold() == expected_batch.casefold():
        session["batch_message"] = (
            "Batch code matches the listing record. A match is not a guarantee."
        )
    else:
        session["batch_message"] = "Batch code does not match."

    return redirect(url_for("report"))


# Explain when the parcel has no readable batch code.
@app.route("/no-batch-code", methods=["POST"])
@login_required
def no_batch_code():
    session["parcel_batch_code"] = ""
    session["batch_message"] = (
        "No batch code was entered. There is nothing to compare."
    )
    return redirect(url_for("report"))


# Save a private parcel report and its optional evidence images.
@app.route("/submit-report", methods=["POST"])
@login_required
def submit_report():
    order_id = request.form.get("order_id", "").strip()
    description = request.form.get("description", "").strip()
    parcel_batch_code = request.form.get("batch_code", "").strip()
    report_form_values = {
        "order_id": order_id,
        "description": description,
        "batch_code": parcel_batch_code,
    }

    if order_id == "":
        return render_report_page(
            report_open=True,
            report_form_message="Enter the order ID.",
            report_form_values=report_form_values,
        )
    if len(order_id) > 120:
        return render_report_page(
            report_open=True,
            report_form_message="Order ID must be 120 characters or fewer.",
            report_form_values=report_form_values,
        )
    if description == "":
        return render_report_page(
            report_open=True,
            report_form_message="Describe what you observed.",
            report_form_values=report_form_values,
        )
    if len(description) > 2000:
        return render_report_page(
            report_open=True,
            report_form_message=(
                "Description must be 2,000 characters or fewer."
            ),
            report_form_values=report_form_values,
        )
    if len(parcel_batch_code) > 120:
        return render_report_page(
            report_open=True,
            report_form_message=(
                "Batch code must be 120 characters or fewer."
            ),
            report_form_values=report_form_values,
        )

    evidence_uploads = []
    for upload in request.files.getlist("evidence_photos"):
        if upload.filename == "":
            continue
        validated_upload, upload_error = validate_upload(
            upload,
            {".jpg", ".jpeg", ".png"},
            "Parcel or item photo",
        )
        if upload_error != "":
            return render_report_page(
                report_open=True,
                report_form_message=upload_error,
                report_form_values=report_form_values,
            )
        evidence_uploads.append(validated_upload)

    listing = session.get("checked_listing")
    expected_batch_code = None
    product_name = None
    if isinstance(listing, dict):
        expected_batch_code = listing.get("batch_code")
        product_name = listing.get("product_name")
    if not isinstance(expected_batch_code, str) or expected_batch_code == "":
        expected_batch_code = None

    batch_match = None
    if expected_batch_code is not None and parcel_batch_code != "":
        batch_match = (
            parcel_batch_code.casefold() == expected_batch_code.casefold()
        )

    report_id = str(uuid.uuid4())
    stored_uploads = []
    try:
        for upload in evidence_uploads:
            stored_file = upload_private_file(
                upload,
                g.current_user["id"],
                report_id,
                g.access_token,
            )
            stored_uploads.append(stored_file)

        report_record = {
            "id": report_id,
            "user_id": g.current_user["id"],
            "order_id": order_id,
            "product_url": session.get("checked_link", ""),
            "product_name": product_name,
            "parcel_batch_code": parcel_batch_code or None,
            "listing_batch_code": expected_batch_code,
            "batch_match": batch_match,
            "description": description,
            "evidence_files": stored_uploads,
        }
        insert_private_rows(
            "aslicheck_reports",
            [report_record],
            g.access_token,
        )
    except SupabaseError as error:
        delete_private_uploads(
            [item["object_path"] for item in stored_uploads],
            g.access_token,
        )
        return render_report_page(
            report_open=True,
            report_form_message=str(error),
            report_form_values=report_form_values,
        )

    session["report_submitted"] = True
    if batch_match is True:
        session["batch_message"] = (
            "Parcel batch code matches the listing record. A match is not a guarantee."
        )
    elif batch_match is False:
        session["batch_message"] = "Parcel batch code does not match the listing record."
    elif parcel_batch_code == "":
        session["batch_message"] = "No parcel batch code was entered."
    else:
        session["batch_message"] = (
            "No listing batch code is available to compare with the parcel."
        )
    return redirect(url_for("report", form="1"))


# Clear the selected listing when the buyer skips this product.
@app.route("/skip-product")
@login_required
def skip_product():
    session["checked_link"] = ""
    session["checked_listing"] = None
    session.pop("parcel_batch_code", None)
    return redirect(url_for("home"))


# Run locally with Flask's development server.
if __name__ == "__main__":
    app.run(debug=True)
