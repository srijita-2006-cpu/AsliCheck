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
from flask import request
from flask import session
from flask import redirect
from flask import url_for
from werkzeug.utils import secure_filename

import data


# Keep the buyer's editable note available to the seller view.
DEFAULT_BUYER_NOTE = (
    "Hello! Before I pay, could you share your invoice, a photo of the "
    "batch code, and a photo of the pack you will send? Thank you."
)
OCR_SPACE_ENDPOINT = "https://api.ocr.space/parse/image"
AMAZON_RAPIDAPI_HOST = "scout-amazon-data.p.rapidapi.com"
SUPABASE_BUCKET = "aslicheck-private"
MAX_UPLOAD_SIZE = 4 * 1024 * 1024
MAX_REQUEST_SIZE = MAX_UPLOAD_SIZE + 64 * 1024
SELLER_PROOF_FIELDS = {
    "Invoice": ("invoice", {".pdf", ".jpg", ".jpeg", ".png"}),
    "Batch code photo": ("batch_code_photo", {".jpg", ".jpeg", ".png"}),
    "Pack photo": ("pack_photo", {".jpg", ".jpeg", ".png"}),
}


class SupabaseError(Exception):
    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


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
    anon_key = os.environ.get("SUPABASE_ANON_KEY", "").strip()
    if project_url == "" or anon_key == "":
        raise SupabaseError(
            "Supabase is not configured. Set SUPABASE_URL and SUPABASE_ANON_KEY."
        )

    if body is None and payload is not None:
        body = json.dumps(payload).encode("utf-8")

    request_headers = {
        "apikey": anon_key,
        "Authorization": "Bearer " + (access_token or anon_key),
    }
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
        raise SupabaseError(
            "Supabase request failed (HTTP " + str(error.code) + ").",
            error.code,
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
        r"/(?:dp|gp/product|gp/aw/d)/([A-Z0-9]{10})(?:[/?]|$)",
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
                "Amazon could not find a product for that ASIN. Check the code "
                "or product link and try again."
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
            "Amazon returned no product details for that ASIN. Check the code "
            "or try a product available in the US Amazon catalog."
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
    if request.path == "/send-reply":
        session["seller_upload_message"] = (
            "The proof uploads must be 4 MB or smaller in total."
        )
        return redirect(url_for("seller"))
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
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    message = session.pop("auth_message", "")
    next_url = safe_next_url(request.values.get("next", ""))

    if request.method == "POST":
        email = request.form.get("email", "").strip()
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
                message = str(error)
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
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    message = session.pop("auth_message", "")
    next_url = safe_next_url(request.values.get("next", ""))

    if request.method == "POST":
        email = request.form.get("email", "").strip()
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
                if error.status_code in (400, 401):
                    message = "Email or password was not accepted."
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
    if asin is None:
        session["amazon_search_message"] = (
            "We couldn't find an ASIN in that input. Paste the full Amazon "
            "product-page URL (not a product name or short share link), or "
            "enter the 10-character ASIN. To use a short share link, open it "
            "in a browser first and copy the final product-page URL."
        )
    else:
        listing, message = fetch_amazon_listing(asin)
        session["amazon_search_result"] = listing
        session["amazon_search_message"] = message

    return redirect(url_for("home"))


# Check uploaded photo text without saving the image.
@app.route("/read-photo", methods=["POST"])
def read_uploaded_photo():
    photo = request.files.get("photo")
    if photo is None:
        session["ocr_message"] = "Choose a photo first."
        return redirect(url_for("home"))

    if photo.filename == "":
        session["ocr_message"] = "Choose a photo first."
        return redirect(url_for("home"))

    validated_photo, upload_error = validate_upload(
        photo,
        {".jpg", ".jpeg", ".png"},
        "Photo",
    )
    if upload_error != "":
        session["ocr_message"] = upload_error
        return redirect(url_for("home"))

    ocr_text, ocr_message = read_photo_text(
        validated_photo["contents"],
        validated_photo["file_name"],
    )
    session["ocr_text"] = ocr_text
    session["ocr_message"] = ocr_message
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
    session["proof_items"] = []
    session["proof_status"] = "Proof not requested"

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


# Show the buyer's proof request form.
@app.route("/ask-seller")
@login_required
def ask_seller():
    buyer_note = session.get("buyer_note", DEFAULT_BUYER_NOTE)
    return render_template("ask_proof.html", buyer_note=buyer_note)


# Save the note and show the seller view.
@app.route("/send-request", methods=["POST"])
@login_required
def send_request():
    buyer_note = request.form.get("buyer_note", "").strip()
    session["buyer_note"] = buyer_note
    session["proof_items"] = []
    session["proof_status"] = "Waiting for the seller's reply"
    return redirect(url_for("seller"))


# Show the seller page with the buyer's note.
@app.route("/seller")
@login_required
def seller():
    buyer_note = session.get("buyer_note", DEFAULT_BUYER_NOTE)
    upload_message = session.pop("seller_upload_message", "")
    return render_template(
        "seller.html",
        buyer_note=buyer_note,
        upload_message=upload_message,
    )


# Validate and save the seller's selected proof files privately.
@app.route("/send-reply", methods=["POST"])
@login_required
def send_reply():
    selected_items = request.form.getlist("proof_items")
    selected_set = set(selected_items)
    if any(item not in SELLER_PROOF_FIELDS for item in selected_set):
        session["seller_upload_message"] = "Choose a valid proof option."
        return redirect(url_for("seller"))

    uploads = []
    upload_errors = []
    for item, (field_name, allowed_extensions) in SELLER_PROOF_FIELDS.items():
        upload = request.files.get(field_name)
        has_file = upload is not None and upload.filename != ""
        if item in selected_set and not has_file:
            upload_errors.append("Choose a file for " + item + ".")
        elif item not in selected_set and has_file:
            upload_errors.append("Select " + item + " before attaching its file.")
        elif item in selected_set:
            validated_upload, upload_error = validate_upload(
                upload,
                allowed_extensions,
                item,
            )
            if upload_error != "":
                upload_errors.append(upload_error)
            else:
                uploads.append((item, validated_upload))

    if len(selected_set) == 0:
        upload_errors.append("Select at least one proof item and attach its file.")
    if upload_errors:
        session["seller_upload_message"] = " ".join(upload_errors)
        return redirect(url_for("seller"))

    request_id = uuid.uuid4().hex
    stored_uploads = []
    try:
        for item, upload in uploads:
            stored_file = upload_private_file(
                upload,
                g.current_user["id"],
                request_id,
                g.access_token,
            )
            stored_file["item_name"] = item
            stored_uploads.append(stored_file)

        proof_rows = []
        for stored_file in stored_uploads:
            proof_rows.append(
                {
                    "user_id": g.current_user["id"],
                    "request_id": request_id,
                    "item_name": stored_file["item_name"],
                    "file_name": stored_file["file_name"],
                    "object_path": stored_file["object_path"],
                }
            )
        insert_private_rows("aslicheck_proofs", proof_rows, g.access_token)
    except SupabaseError as error:
        delete_private_uploads(
            [item["object_path"] for item in stored_uploads],
            g.access_token,
        )
        session["seller_upload_message"] = str(error)
        return redirect(url_for("seller"))

    proof_items = []
    for stored_file in stored_uploads:
        proof_items.append(stored_file["item_name"])

    session["proof_items"] = proof_items
    session["proof_status"] = (
        str(len(proof_items))
        + " proof item(s) uploaded and saved to private storage. "
        "Authenticity is not independently verified."
    )

    return redirect(url_for("proof"))


# Clear all choices and show the no-reply state.
@app.route("/no-reply", methods=["POST"])
@login_required
def no_reply():
    session["proof_items"] = []
    session["proof_status"] = (
        "No reply yet (0). A non-response alone does not establish a problem."
    )
    return redirect(url_for("proof"))


# Show the proof status when the buyer cannot contact the seller.
@app.route("/cannot-contact", methods=["POST"])
@login_required
def cannot_contact():
    session["proof_items"] = []
    session["proof_status"] = "Proof not requested"
    return redirect(url_for("proof"))


# Show the current proof status and submitted items.
@app.route("/proof")
@login_required
def proof():
    proof_status = session.get("proof_status", "Proof not requested")
    proof_items = session.get("proof_items", [])
    warning = "A match is not a guarantee."
    return render_template(
        "proof.html",
        proof_status=proof_status,
        proof_items=proof_items,
        warning=warning,
    )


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


# Open Screen 5 with the known listing batch code.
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
    session["proof_items"] = []
    session["proof_status"] = "Proof not requested"
    session.pop("parcel_batch_code", None)
    return redirect(url_for("home"))


# Run locally with Flask's development server.
if __name__ == "__main__":
    app.run(debug=True)
