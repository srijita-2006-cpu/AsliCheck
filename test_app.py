import json
from io import BytesIO
import os
import unittest
from urllib.error import HTTPError
from unittest.mock import patch

import app as app_module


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
            ):
                response = self.client.post(
                    "/amazon-product-search",
                    data={"query": "B00B21TLQU"},
                    follow_redirects=True,
                )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'data-open-after-search="true"', response.data)
        self.assertIn(b"VIVO Single Monitor Desk Mount", response.data)
        self.assertIn(b"20,558", response.data)
        self.assertIn(b"In Stock", response.data)
        self.assertIn(b"<table", response.data)

    def test_footer_search_rejects_product_names(self):
        with patch("urllib.request.urlopen") as urlopen:
            response = self.client.post(
                "/amazon-product-search",
                data={"query": "monitor stand"},
                follow_redirects=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"We couldn&#39;t find an ASIN", response.data)
        self.assertIn(b"short share link", response.data)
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
        self.assertIn(b"Check the code or product link", response.data)

    def test_missing_key_does_not_make_api_request(self):
        with patch.dict(os.environ, {"AMAZON_RAPIDAPI_KEY": ""}):
            with patch("urllib.request.urlopen") as urlopen:
                listing, message = app_module.fetch_amazon_listing("B00B21TLQU")

        self.assertIsNone(listing)
        self.assertIn("AMAZON_RAPIDAPI_KEY", message)
        urlopen.assert_not_called()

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

    def test_seller_upload_rejects_file_with_wrong_signature(self):
        self.client.set_cookie("aslicheck-access-token", "test-access-token")

        def fake_supabase_request(path, **kwargs):
            if path == "auth/v1/user":
                return {"id": "user-123"}
            return None

        with patch("app.supabase_request", side_effect=fake_supabase_request):
            response = self.client.post(
                "/send-reply",
                data={
                    "proof_items": ["Batch code photo"],
                    "batch_code_photo": (BytesIO(b"not an image"), "batch.png"),
                },
                follow_redirects=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"file contents do not match its extension", response.data)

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

    def test_seller_upload_saves_valid_private_proof(self):
        self.client.set_cookie("aslicheck-access-token", "test-access-token")
        saved_rows = []
        storage_paths = []

        def fake_supabase_request(path, **kwargs):
            if path == "auth/v1/user":
                return {"id": "user-123"}
            if path.startswith("storage/v1/object/"):
                storage_paths.append(path)
            if path == "rest/v1/aslicheck_proofs":
                saved_rows.extend(kwargs["payload"])
            return None

        with patch("app.supabase_request", side_effect=fake_supabase_request):
            response = self.client.post(
                "/send-reply",
                data={
                    "proof_items": ["Invoice"],
                    "invoice": (BytesIO(b"%PDF-1.7 demo"), "invoice.pdf"),
                },
                follow_redirects=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"uploaded and saved to private storage", response.data)
        self.assertIn(b"Invoice", response.data)
        self.assertEqual(len(storage_paths), 1)
        self.assertEqual(saved_rows[0]["user_id"], "user-123")
        self.assertEqual(saved_rows[0]["item_name"], "Invoice")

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
