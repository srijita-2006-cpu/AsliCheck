import json
from io import BytesIO
import os
import unittest
from urllib.error import HTTPError
from unittest.mock import patch

import app as app_module
import assessment as assessment_module


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exception_type, exception, traceback):
        return False

    def read(self):
        return self.payload


class AppWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.original_secret_key = app_module.app.config["SECRET_KEY"]
        app_module.app.config["SECRET_KEY"] = "test-secret"
        self.client = app_module.app.test_client()

    def tearDown(self):
        app_module.app.config["SECRET_KEY"] = self.original_secret_key

    def test_extracts_asin_from_amazon_product_url(self):
        asin = app_module.get_amazon_asin(
            "https://www.amazon.com/gp/product/B00B21TLQU?ref_=test"
        )

        self.assertEqual(asin, "B00B21TLQU")
        self.assertEqual(
            app_module.get_amazon_asin("https://amzn.in/d/B0D4R31HWL"),
            "B0D4R31HWL",
        )
        self.assertIsNone(
            app_module.get_amazon_asin(
                "https://amazon.com.example.org/dp/B00B21TLQU"
            )
        )

    def test_amazon_link_uses_api_and_renders_product_details(self):
        api_result = {
            "product_name": "VIVO Single Monitor Desk Mount",
            "star_rating": "4.5",
            "num_ratings": "20,558",
            "price_info": {
                "Price": "34.99",
                "delivery_location": "US",
            },
        }
        with patch.dict(os.environ, {"AMAZON_RAPIDAPI_KEY": "test-key"}):
            with patch(
                "urllib.request.urlopen",
                return_value=FakeResponse(api_result),
            ) as urlopen:
                response = self.client.post(
                    "/check",
                    data={"link": "https://www.amazon.com/dp/B00B21TLQU"},
                    follow_redirects=True,
                )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"VIVO Single Monitor Desk Mount", response.data)
        self.assertIn(b"34.99", response.data)
        self.assertIn(b"Complaint data unavailable", response.data)
        api_request = urlopen.call_args.args[0]
        self.assertIn("asin=B00B21TLQU", api_request.full_url)
        self.assertEqual(api_request.headers["X-rapidapi-key"], "test-key")
        self.assertEqual(
            api_request.headers["X-rapidapi-host"],
            "scout-amazon-data.p.rapidapi.com",
        )

    def test_demo_link_still_uses_sample_data(self):
        with patch("urllib.request.urlopen") as urlopen:
            response = self.client.get("/check?demo=charger-a", follow_redirects=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"VoltMax 20W Charger", response.data)
        self.assertIn(b"3 reviewed complaints", response.data)
        urlopen.assert_not_called()

    def test_home_shows_four_samples_and_prominent_amazon_search(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Try 4 sample listings", response.data)
        self.assertIn(b"Phone charger", response.data)
        self.assertIn(b"Wireless earbuds", response.data)
        self.assertIn(b"Power bank", response.data)
        self.assertIn(b"Sunscreen", response.data)
        self.assertIn(b"Search Amazon products", response.data)
        self.assertIn(b"Don't have a product link or photo?", response.data)
        self.assertIn(b"Check without a link", response.data)

    def test_added_sample_products_open_their_demo_listings(self):
        sample_routes = [
            ("/check?demo=earbuds", "Nivora Wireless Earbuds"),
            ("/check?demo=power-bank", "Orvella 10000mAh Power Bank"),
            ("/check?demo=sunscreen", "Solvani Daily Sunscreen SPF 50"),
        ]
        with patch("urllib.request.urlopen") as urlopen:
            for route, product_name in sample_routes:
                response = self.client.get(route, follow_redirects=True)

                self.assertEqual(response.status_code, 200)
                self.assertIn(product_name.encode("utf-8"), response.data)

        urlopen.assert_not_called()

    def test_footer_search_shows_api_product_in_dialog_table(self):
        api_result = {
            "product_name": "VIVO Single Monitor Desk Mount",
            "star_rating": "4.5",
            "num_ratings": "20,558",
            "price_info": {
                "Price": "34.99",
                "delivery_location": "US",
            },
            "product_availability": "In Stock",
        }
        with patch.dict(os.environ, {"AMAZON_RAPIDAPI_KEY": "test-key"}):
            with patch(
                "urllib.request.urlopen",
                return_value=FakeResponse(api_result),
            ) as urlopen:
                response = self.client.post(
                    "/amazon-product-search",
                    data={"query": "https://amzn.in/d/B0D4R31HWL"},
                    follow_redirects=True,
                )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "asin=B0D4R31HWL",
            urlopen.call_args.args[0].full_url,
        )
        self.assertIn(b'data-open-after-search="true"', response.data)
        self.assertIn(b"VIVO Single Monitor Desk Mount", response.data)
        self.assertIn(b"20,558", response.data)
        self.assertIn(b"In Stock", response.data)
        self.assertIn(b"favorable average", response.data)
        self.assertIn(b"20,558 ratings", response.data)
        self.assertIn(b"<table", response.data)
        self.assertIn(b"Authenticity: not determined", response.data)
        self.assertIn(b"does not currently show the seller's identity", response.data)
        self.assertIn(b"review text", response.data)
        self.assertIn(b"Open detailed checks (optional)", response.data)

        assessment_response = self.client.post(
            "/assessment/start-amazon",
            follow_redirects=True,
        )
        self.assertEqual(assessment_response.status_code, 200)
        self.assertIn(b"Seller details", assessment_response.data)
        with self.client.session_transaction() as client_session:
            product = client_session["purchase_assessment"]["product"]
        self.assertEqual(product["name"], "VIVO Single Monitor Desk Mount")
        self.assertEqual(product["current_price"], "34.99")
        self.assertEqual(product["currency"], "USD")
        self.assertEqual(product["source_note"], "Amazon product-data API")

    def test_footer_search_rejects_product_names(self):
        with patch("urllib.request.urlopen") as urlopen:
            response = self.client.post(
                "/amazon-product-search",
                data={"query": "monitor stand"},
                follow_redirects=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"We couldn&#39;t find a valid ASIN", response.data)
        self.assertIn(b"Product specifications", response.data)
        self.assertIn(b"Item details", response.data)
        self.assertIn(b"10-character code", response.data)
        urlopen.assert_not_called()

    def test_footer_search_explains_asin_not_found_by_api(self):
        not_found = HTTPError(
            "https://scout-amazon-data.p.rapidapi.com/Amazon-Product-Data",
            404,
            "Not Found",
            None,
            None,
        )
        with patch.dict(os.environ, {"AMAZON_RAPIDAPI_KEY": "test-key"}):
            with patch("urllib.request.urlopen", side_effect=not_found):
                response = self.client.post(
                    "/amazon-product-search",
                    data={"query": "B00B21TLQU"},
                    follow_redirects=True,
                )
        not_found.close()

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"could not find a product for that ASIN", response.data)
        self.assertIn(b"Product specifications", response.data)
        self.assertIn(b"Item details", response.data)
        self.assertIn(b"Paste that code here", response.data)

    def test_rating_signal_is_cautious_and_handles_sparse_or_missing_data(self):
        favorable_signal = assessment_module.summarize_rating_signal(
            "4.4",
            "1,192",
        )
        self.assertIn("positive customer-satisfaction signal", favorable_signal)
        self.assertIn("does not prove", favorable_signal)

        sparse_signal = assessment_module.summarize_rating_signal(4.8, 8)
        self.assertIn("small feedback sample", sparse_signal)

        no_signal = assessment_module.summarize_rating_signal(None, None)
        self.assertIn("did not return usable rating data", no_signal)
        self.assertIn("cannot determine authenticity", no_signal)

    def test_missing_key_does_not_make_api_request(self):
        with patch.dict(os.environ, {"AMAZON_RAPIDAPI_KEY": ""}):
            with patch("urllib.request.urlopen") as urlopen:
                listing, message = app_module.fetch_amazon_listing("B00B21TLQU")

        self.assertIsNone(listing)
        self.assertIn("AMAZON_RAPIDAPI_KEY", message)
        urlopen.assert_not_called()

    def test_supabase_uses_publishable_key_and_user_token_separately(self):
        environment = {
            "SUPABASE_URL": "https://project.example.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test",
        }
        with patch.dict(os.environ, environment, clear=True):
            with patch(
                "urllib.request.urlopen",
                return_value=FakeResponse({}),
            ) as urlopen:
                app_module.supabase_request(
                    "auth/v1/signup",
                    method="POST",
                    payload={"email": "buyer@example.org"},
                )
                publishable_request = urlopen.call_args.args[0]

                app_module.supabase_request(
                    "auth/v1/user",
                    access_token="user-access-token",
                )
                authenticated_request = urlopen.call_args.args[0]

        self.assertEqual(
            publishable_request.get_header("Apikey"),
            "sb_publishable_test",
        )
        self.assertIsNone(publishable_request.get_header("Authorization"))
        self.assertEqual(
            authenticated_request.get_header("Apikey"),
            "sb_publishable_test",
        )
        self.assertEqual(
            authenticated_request.get_header("Authorization"),
            "Bearer user-access-token",
        )

    def test_supabase_accepts_legacy_anon_key_as_a_compatibility_fallback(self):
        environment = {
            "SUPABASE_URL": "https://project.example.supabase.co",
            "SUPABASE_ANON_KEY": "legacy-anon-test",
        }
        with patch.dict(os.environ, environment, clear=True):
            with patch(
                "urllib.request.urlopen",
                return_value=FakeResponse({}),
            ) as urlopen:
                app_module.supabase_request("auth/v1/signup", method="POST")

        api_request = urlopen.call_args.args[0]
        self.assertEqual(api_request.get_header("Apikey"), "legacy-anon-test")
        self.assertEqual(
            api_request.get_header("Authorization"),
            "Bearer legacy-anon-test",
        )

    def test_private_pages_redirect_anonymous_users_to_login(self):
        response = self.client.get("/report")

        self.assertEqual(response.status_code, 302)
        self.assertIn("/login?next=/report", response.headers["Location"])

    def test_login_keeps_tokens_in_httponly_cookies_and_rejects_external_next(self):
        token_data = {
            "access_token": "test-access",
            "refresh_token": "test-refresh",
            "expires_in": 3600,
        }
        with patch("app.supabase_request", return_value=token_data):
            response = self.client.post(
                "/login?next=https://example.org",
                data={"email": "buyer@example.org", "password": "password123"},
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/")
        cookies = response.headers.getlist("Set-Cookie")
        self.assertTrue(any("aslicheck-access-token=test-access" in cookie for cookie in cookies))
        self.assertTrue(any("aslicheck-refresh-token=test-refresh" in cookie for cookie in cookies))
        self.assertTrue(all("HttpOnly" in cookie for cookie in cookies))

    def test_login_shows_actionable_supabase_auth_errors(self):
        cases = [
            (
                {
                    "code": "email_not_confirmed",
                    "message": "Email not confirmed",
                },
                b"Confirm your email",
            ),
            (
                {
                    "code": "invalid_credentials",
                    "message": "Invalid login credentials",
                },
                b"Email or password was not accepted",
            ),
            (
                {"code": "invalid_api_key", "message": "Invalid API key"},
                b"SUPABASE_PUBLISHABLE_KEY",
            ),
        ]
        environment = {
            "SUPABASE_URL": "https://project.example.supabase.co",
            "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test",
        }

        for error_data, expected_message in cases:
            auth_error = HTTPError(
                "https://project.example.supabase.co/auth/v1/token",
                400,
                "Bad Request",
                None,
                BytesIO(json.dumps(error_data).encode("utf-8")),
            )
            with patch.dict(os.environ, environment, clear=True):
                with patch("urllib.request.urlopen", side_effect=auth_error):
                    response = self.client.post(
                        "/login",
                        data={
                            "email": "buyer@example.org",
                            "password": "wrong-password",
                        },
                    )
            auth_error.close()

            self.assertEqual(response.status_code, 200)
            self.assertIn(expected_message, response.data)

    def test_login_page_has_confirmation_resend_form(self):
        response = self.client.get("/login")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Resend confirmation email", response.data)
        self.assertIn(b"Supabase's default email service is", response.data)

    def test_resend_confirmation_calls_supabase_with_signup_email(self):
        with patch("app.supabase_request", return_value={}) as supabase_request:
            response = self.client.post(
                "/resend-confirmation",
                data={
                    "email": "buyer@example.org",
                    "next": "/report",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"accepted a request to resend", response.data)
        self.assertIn(b'value="/report"', response.data)
        supabase_request.assert_called_once_with(
            "auth/v1/resend",
            method="POST",
            payload={"type": "signup", "email": "buyer@example.org"},
        )

    def test_resend_confirmation_explains_email_rate_limit(self):
        rate_limit_error = app_module.SupabaseError(
            "Supabase request failed (HTTP 429).",
            status_code=429,
        )
        with patch(
            "app.supabase_request",
            side_effect=rate_limit_error,
        ):
            response = self.client.post(
                "/resend-confirmation",
                data={"email": "buyer@example.org"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"limiting confirmation emails", response.data)
        self.assertIn(b"custom SMTP provider", response.data)

    def test_cleanup_removes_private_uploads_in_one_storage_request(self):
        object_paths = ["user-123/report-456/file.png"]
        with patch("app.supabase_request") as supabase_request:
            app_module.delete_private_uploads(object_paths, "test-access-token")

        supabase_request.assert_called_once_with(
            "storage/v1/object/aslicheck-private",
            method="DELETE",
            payload={"prefixes": object_paths},
            access_token="test-access-token",
        )

    def test_five_screen_assessment_builds_issue_specific_message(self):
        response = self.client.get("/")
        self.assertNotIn(b"Screen 1", response.data)
        self.assertIn(b'aria-label="Product, current step"', response.data)

        seller_response = self.client.get("/assessment/seller")
        self.assertEqual(seller_response.status_code, 200)
        self.assertIn(b"Seller details", seller_response.data)
        self.assertNotIn(b"Screen 2", seller_response.data)

        response = self.client.post(
            "/assessment/seller",
            data={
                "seller_name": "Example Store",
                "identity_clear": "yes",
                "business_details": "no",
                "contact_visible": "no",
                "invoice_available": "no",
                "authenticity_evidence": "not_sure",
                "communication_flags": ["off_platform", "pressure"],
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/assessment/product")

        product_page = self.client.get("/assessment/product")
        self.assertEqual(product_page.status_code, 200)
        self.assertIn(b"Product and price", product_page.data)
        self.assertNotIn(b"Screen 3", product_page.data)
        response = self.client.post(
            "/assessment/product",
            data={
                "product_name": "Example Charger",
                "current_price": "500",
                "usual_price": "1000",
                "currency": "INR",
                "specifications_complete": "no",
                "images_consistent": "not_sure",
                "description_specific": "no",
            },
        )
        self.assertEqual(response.headers["Location"], "/assessment/safety")

        safety_page = self.client.get("/assessment/safety")
        self.assertEqual(safety_page.status_code, 200)
        self.assertIn(b"Payment and parcel safety", safety_page.data)
        self.assertNotIn(b"Screen 4", safety_page.data)
        response = self.client.post(
            "/assessment/safety",
            data={
                "payment_method": "bank_transfer",
                "payment_protected": "no",
                "advance_payment": "yes",
                "cod_available": "no",
                "delivery_charges_clear": "no",
                "tracking_available": "not_sure",
                "inspect_before_acceptance": "no",
                "returns_clear": "no",
            },
        )
        self.assertEqual(response.headers["Location"], "/assessment/decision")

        decision_page = self.client.get("/assessment/decision")
        self.assertEqual(decision_page.status_code, 200)
        self.assertIn(b"Your buying snapshot", decision_page.data)
        self.assertNotIn(b"Screen 5", decision_page.data)
        self.assertIn(b"Summary of reported checks", decision_page.data)
        self.assertIn(b"Questions to clarify", decision_page.data)
        self.assertIn(b"Practical next steps", decision_page.data)
        self.assertIn(b"Avoid for Now", decision_page.data)
        self.assertIn(b"retailer&#39;s platform", decision_page.data)
        self.assertIn(b"proper invoice", decision_page.data)
        self.assertIn(b"return, replacement, and refund terms", decision_page.data)
        self.assertIn(b"Download assessment JSON", decision_page.data)
        with self.client.session_transaction() as client_session:
            summary = assessment_module.build_assessment_summary(
                client_session["purchase_assessment"]
            )
        self.assertLessEqual(len(summary["seller_message"]), 2000)

    def test_assessment_price_check_uses_user_entered_comparison(self):
        summary = assessment_module.build_assessment_summary(
            {
                "product": {
                    "current_price": "₹500",
                    "usual_price": "1,000",
                    "currency": "INR",
                },
                "seller": {},
                "product_checks": {},
                "purchase": {},
            }
        )

        self.assertEqual(summary["price_comparison"]["discount_percent"], 50.0)
        self.assertIn("price", summary["warning_signs"][0].lower())
        self.assertEqual(summary["recommendation"], "Proceed with Caution")

    def test_assessment_save_and_private_shortlist_use_current_user(self):
        self.client.set_cookie("aslicheck-access-token", "test-access-token")
        saved_rows = []
        assessment_data = {
            "product": {
                "name": "Example Charger",
                "url": "https://shop.example/item",
                "current_price": "500",
                "usual_price": "900",
                "currency": "INR",
            },
            "seller": {},
            "product_checks": {},
            "purchase": {},
        }

        def fake_supabase_request(path, **kwargs):
            if path == "auth/v1/user":
                return {"id": "user-123"}
            if path == "rest/v1/aslicheck_assessments":
                saved_rows.extend(kwargs["payload"])
            if path.startswith("rest/v1/aslicheck_assessments?"):
                return saved_rows
            return None

        with self.client.session_transaction() as client_session:
            client_session["purchase_assessment"] = assessment_data

        with patch("app.supabase_request", side_effect=fake_supabase_request):
            save_response = self.client.post(
                "/assessment/save",
                data={"seller_message": "Please confirm the model."},
            )
            list_response = self.client.get("/assessments")

        self.assertEqual(save_response.status_code, 302)
        self.assertEqual(len(saved_rows), 1)
        self.assertEqual(saved_rows[0]["user_id"], "user-123")
        self.assertEqual(saved_rows[0]["product_name"], "Example Charger")
        self.assertEqual(
            saved_rows[0]["assessment"]["assessment"]["seller_message"],
            "Please confirm the model.",
        )
        self.assertEqual(list_response.status_code, 200)
        self.assertIn(b"Example Charger", list_response.data)
        self.assertIn(b"Compare this assessment", list_response.data)

    def test_saved_assessments_compare_only_two_owned_rows(self):
        self.client.set_cookie("aslicheck-access-token", "test-access-token")
        first_id = "12345678-1234-5678-1234-567812345678"
        second_id = "87654321-4321-8765-4321-876543218765"
        rows = [
            {
                "id": first_id,
                "product_name": "Product A",
                "recommendation": "Proceed with Caution",
                "assessment": {
                    "product": {"current_price": "500", "currency": "INR"},
                    "seller_checks": {"identity_clear": "yes"},
                    "product_checks": {"specifications_complete": "no"},
                    "payment_and_delivery_checks": {"returns_clear": "no"},
                    "assessment": {"warning_signs": ["warning"], "missing_information": []},
                },
            },
            {
                "id": second_id,
                "product_name": "Product B",
                "recommendation": "Proceed",
                "assessment": {
                    "product": {"current_price": "700", "currency": "INR"},
                    "seller_checks": {"identity_clear": "yes"},
                    "product_checks": {"specifications_complete": "yes"},
                    "payment_and_delivery_checks": {"returns_clear": "yes"},
                    "assessment": {"warning_signs": [], "missing_information": []},
                },
            },
        ]

        def fake_supabase_request(path, **kwargs):
            if path == "auth/v1/user":
                return {"id": "user-123"}
            if path.startswith("rest/v1/aslicheck_assessments?"):
                self.assertIn("user_id=eq.user-123", path)
                return rows
            return None

        with patch("app.supabase_request", side_effect=fake_supabase_request):
            response = self.client.post(
                "/assessments/compare",
                data={"assessment_ids": [first_id, second_id]},
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Compare saved products", response.data)
        self.assertIn(b"Product A", response.data)
        self.assertIn(b"Product B", response.data)

    def test_assessment_can_be_exported_as_json(self):
        with self.client.session_transaction() as client_session:
            client_session["purchase_assessment"] = {
                "product": {"name": "Example product"},
                "seller": {},
                "product_checks": {},
                "purchase": {},
            }

        response = self.client.post(
            "/assessment/export",
            data={"seller_message": "Please confirm the model."},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "attachment; filename=aslicheck-assessment.json",
            response.headers["Content-Disposition"],
        )
        exported = json.loads(response.data.decode("utf-8"))
        self.assertEqual(exported["product"]["name"], "Example product")
        self.assertEqual(
            exported["assessment"]["seller_message"],
            "Please confirm the model.",
        )

    def test_product_analysis_extracts_text_from_multiple_images(self):
        with patch(
            "app.read_photo_text",
            side_effect=[
                ("Model: A100", ""),
                ("Power: 20W", ""),
            ],
        ) as read_photo_text:
            response = self.client.post(
                "/read-photo",
                data={
                    "photos": [
                        (BytesIO(b"\x89PNG\r\n\x1a\nfirst"), "front.png"),
                        (BytesIO(b"\xff\xd8\xffsecond"), "label.jpg"),
                    ]
                },
                follow_redirects=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"front.png", response.data)
        self.assertIn(b"Model: A100", response.data)
        self.assertIn(b"Power: 20W", response.data)
        self.assertEqual(read_photo_text.call_count, 2)

    def test_parcel_report_saves_order_batch_description_and_evidence(self):
        self.client.set_cookie("aslicheck-access-token", "test-access-token")
        saved_rows = []

        def fake_supabase_request(path, **kwargs):
            if path == "auth/v1/user":
                return {"id": "user-123"}
            if path == "rest/v1/aslicheck_reports":
                saved_rows.extend(kwargs["payload"])
            return None

        with self.client.session_transaction() as client_session:
            client_session["checked_link"] = "https://demo.shop/charger-a"
            client_session["checked_listing"] = {
                "product_name": "VoltMax 20W Charger",
                "batch_code": "B24-0731",
            }

        with patch("app.supabase_request", side_effect=fake_supabase_request):
            response = self.client.post(
                "/submit-report",
                data={
                    "order_id": "123-1234567-1234567",
                    "batch_code": "B24-0731",
                    "description": "The parcel seal was broken.",
                    "evidence_photos": (
                        BytesIO(b"\x89PNG\r\n\x1a\nimage data"),
                        "parcel.png",
                    ),
                },
                follow_redirects=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"saved privately to your account", response.data)
        self.assertEqual(len(saved_rows), 1)
        self.assertEqual(saved_rows[0]["order_id"], "123-1234567-1234567")
        self.assertEqual(saved_rows[0]["batch_match"], True)
        self.assertEqual(saved_rows[0]["description"], "The parcel seal was broken.")
        self.assertEqual(saved_rows[0]["evidence_files"][0]["file_name"], "parcel.png")

    def test_report_page_renders_after_authentication(self):
        self.client.set_cookie("aslicheck-access-token", "test-access-token")
        with patch(
            "app.supabase_request",
            return_value={"id": "user-123"},
        ):
            response = self.client.get("/report")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Check your parcel", response.data)
        self.assertIn(b"Batch code on your parcel", response.data)

    def test_report_validation_keeps_details_out_of_session_cookie(self):
        self.client.set_cookie("aslicheck-access-token", "test-access-token")
        with patch(
            "app.supabase_request",
            return_value={"id": "user-123"},
        ):
            response = self.client.post(
                "/submit-report",
                data={
                    "order_id": "",
                    "batch_code": "B24-0731",
                    "description": "Seal was broken.",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Enter the order ID", response.data)
        self.assertIn(b"Seal was broken.", response.data)
        with self.client.session_transaction() as client_session:
            self.assertNotIn("report_form_values", client_session)
            self.assertNotIn("order_id", client_session)


if __name__ == "__main__":
    unittest.main()
