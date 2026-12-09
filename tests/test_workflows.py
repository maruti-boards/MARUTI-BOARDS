import http.cookiejar
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TINY_PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j0NoAAAAASUVORK5CYII="


class WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="maruti-boards-test-")
        cls.db_path = str(Path(cls.temp.name) / "workflow.sqlite3")
        cls.upload_path = str(Path(cls.temp.name) / "uploads")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            cls.port = sock.getsockname()[1]
        env = os.environ.copy()
        env.update({"MARUTI_DB": cls.db_path, "MARUTI_UPLOADS": cls.upload_path,
                    "MARUTI_PORT": str(cls.port), "MARUTI_HOST": "127.0.0.1",
                    "MARUTI_ADMIN_CODE": "test-admin-code-2026"})
        cls.process = subprocess.Popen(
            [sys.executable, str(ROOT / "app.py")],
            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )
        for _ in range(80):
            try:
                cls.request("GET", "/api/me")
                break
            except Exception:
                time.sleep(0.15)
        else:
            cls.process.terminate()
            try:
                cls.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                cls.process.kill()
            cls.temp.cleanup()
            raise RuntimeError("The test server did not start.")

    @classmethod
    def tearDownClass(cls):
        cls.process.terminate()
        try:
            cls.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.process.kill()
        cls.temp.cleanup()

    @classmethod
    def request(cls, method, path, payload=None):
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            cls.base + path, data=data, method=method,
            headers={"Content-Type": "application/json"} if data is not None else {},
        )
        try:
            with cls.opener.open(req, timeout=5) as response:
                return response.status, response.read(), response.headers
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(), exc.headers

    @classmethod
    def json_request(cls, method, path, payload=None):
        status, body, headers = cls.request(method, path, payload)
        data = json.loads(body) if "application/json" in headers.get("Content-Type", "") else body
        return status, data

    def test_catalogue_enquiry_inventory_and_admin_workflow(self):
        status, home_html, _ = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"/customer.js", home_html)
        self.assertNotIn(b"admin-open", home_html)
        self.assertIn(b"/account", home_html)
        self.assertEqual(self.request("GET", "/admin")[0], 200)
        self.assertEqual(self.request("GET", "/account")[0], 200)
        self.assertEqual(self.request("GET", "/admin.js")[0], 200)
        self.assertEqual(self.request("GET", "/customer.js")[0], 200)
        self.assertEqual(self.request("GET", "/account.js")[0], 200)

        status, _ = self.json_request("GET", "/api/admin/dashboard")
        self.assertEqual(status, 401)

        status, me = self.json_request("GET", "/api/me")
        self.assertTrue(me["setup_needed"])
        self.assertEqual(self.json_request("POST", "/api/admin/code-login", {"code": "wrong-code"})[0], 401)
        status, result = self.json_request("POST", "/api/admin/code-login", {"code": "test-admin-code-2026"})
        self.assertEqual(status, 201)
        self.assertEqual(result["admin"]["username"], "admin")

        status, dashboard = self.json_request("GET", "/api/admin/dashboard")
        self.assertEqual(status, 200)
        self.assertEqual(dashboard["counts"]["products"], 0)

        status, categories = self.json_request("GET", "/api/admin/categories")
        self.assertEqual(status, 200)
        plywood = next(c for c in categories if c["name"] == "Plywood")

        status, custom = self.json_request("POST", "/api/admin/categories", {
            "name": "Project Boards", "description": "Made for one careful workflow.",
            "image_data": TINY_PNG,
        })
        self.assertEqual(status, 201)
        status, categories = self.json_request("PUT", f"/api/admin/categories/{custom['id']}", {
            "name": "Project Boards", "description": "Updated description.",
        })
        self.assertEqual(status, 200)
        product_data = {
            "name": "Waterproof Marine Ply", "category_id": plywood["id"],
            "description": "A sturdy board for a considered interior.",
            "brand": "Maruti Select", "thickness": "18 mm", "dimensions": "8 × 4 ft",
            "specifications": "Moisture resistant · interior grade", "price": "1234",
            "stock": "10", "active": True, "featured": True, "images": [TINY_PNG],
        }
        status, product_result = self.json_request("POST", "/api/admin/products", product_data)
        self.assertEqual(status, 201)
        product_id = product_result["id"]
        status, public = self.json_request("GET", "/api/public")
        self.assertEqual(status, 200)
        product = next(p for p in public["products"] if p["id"] == product_id)
        self.assertTrue(product["available"])
        self.assertNotIn("stock", product)
        self.assertNotIn("quantity", product)
        self.assertNotIn("price", product)
        self.assertEqual(len(product["images"]), 1)
        self.assertEqual(self.request("GET", product["images"][0])[0], 200)
        valid_status, valid = self.json_request("POST", "/api/selection/validate", {
            "items": [{"product_id": product_id, "quantity": 9}],
        })
        self.assertEqual(valid_status, 200)
        self.assertTrue(valid["valid"])
        self.assertNotIn("stock", valid)
        invalid_status, invalid = self.json_request("POST", "/api/selection/validate", {
            "items": [{"product_id": product_id, "quantity": 11}],
        })
        self.assertEqual(invalid_status, 200)
        self.assertFalse(invalid["valid"])
        self.assertNotIn("quantity", invalid)

        status, empty_product = self.json_request("POST", "/api/admin/products", {
            **product_data, "name": "Sample zero stock board", "stock": "0",
            "featured": False, "images": [],
        })
        self.assertEqual(status, 201)
        status, public = self.json_request("GET", "/api/public")
        zero_stock = next(p for p in public["products"] if p["id"] == empty_product["id"])
        self.assertFalse(zero_stock["available"])
        self.assertIn(zero_stock, public["products"])
        _, zero_rejected = self.json_request("POST", "/api/selection/validate", {
            "items": [{"product_id": empty_product["id"], "quantity": 1}],
        })
        self.assertFalse(zero_rejected["valid"])
        _, zero_reset = self.json_request("POST", "/api/selection/validate", {
            "items": [{"product_id": empty_product["id"], "quantity": 0}],
        })
        self.assertTrue(zero_reset["valid"])

        status, _ = self.json_request("POST", "/api/enquiries", {
            "delivery_location": "Indore", "items": [{"product_id": product_id, "quantity": 1}],
        })
        self.assertEqual(status, 401)
        status, registered = self.json_request("POST", "/api/customer/register", {
            "name": "Asha Sharma", "email": "asha@example.com", "phone": "+91 98765 43210",
            "password": "customer-secure-pass",
        })
        self.assertEqual(status, 201)
        self.assertEqual(registered["customer"]["email"], "asha@example.com")
        self.assertEqual(self.json_request("GET", "/api/customer/me")[1]["customer"]["name"], "Asha Sharma")
        self.assertEqual(self.json_request("POST", "/api/customer/logout", {})[0], 200)
        self.assertIsNone(self.json_request("GET", "/api/customer/me")[1]["customer"])
        self.assertEqual(self.json_request("POST", "/api/customer/login", {
            "identity": "98765 43210", "password": "customer-secure-pass",
        })[0], 200)
        enquiry = {"delivery_location": "Vijay Nagar, Indore",
                   "message": "Please check these boards for my project.",
                   "items": [{"product_id": product_id, "quantity": 3}]}
        status, submitted = self.json_request("POST", "/api/enquiries", enquiry)
        self.assertEqual(status, 201)
        status, admin_enquiries = self.json_request("GET", "/api/admin/enquiries")
        self.assertEqual(status, 200)
        saved_enquiry = next(o for o in admin_enquiries if o["id"] == submitted["id"])
        self.assertEqual(saved_enquiry["customer_name"], "Asha Sharma")
        self.assertEqual(saved_enquiry["customer_email"], "asha@example.com")
        self.assertEqual(saved_enquiry["phone"], "919876543210")
        self.assertEqual(saved_enquiry["delivery_location"], "Vijay Nagar, Indore")
        self.assertEqual(saved_enquiry["items"][0]["quantity"], 3)
        status, admin_products = self.json_request("GET", "/api/admin/products")
        self.assertEqual(next(p for p in admin_products if p["id"] == product_id)["stock"], 10)

        status, _ = self.json_request("PUT", f"/api/admin/enquiries/{submitted['id']}", {"status":"Processing"})
        self.assertEqual(status, 409)
        status, _ = self.json_request("PUT", f"/api/admin/enquiries/{submitted['id']}", {"status":"Confirmed"})
        self.assertEqual(status, 200)
        status, admin_products = self.json_request("GET", "/api/admin/products")
        self.assertEqual(next(p for p in admin_products if p["id"] == empty_product["id"])["stock"], 0)
        self.assertEqual(next(p for p in admin_products if p["id"] == product_id)["stock"], 7)
        self.json_request("PUT", f"/api/admin/enquiries/{submitted['id']}", {"status":"Confirmed"})
        status, admin_products = self.json_request("GET", "/api/admin/products")
        self.assertEqual(next(p for p in admin_products if p["id"] == product_id)["stock"], 7)

        status, _ = self.json_request("PUT", f"/api/admin/enquiries/{submitted['id']}", {"status":"Cancelled"})
        self.assertEqual(status, 200)
        self.json_request("PUT", f"/api/admin/enquiries/{submitted['id']}", {"status":"Cancelled"})
        status, admin_products = self.json_request("GET", "/api/admin/products")
        self.assertEqual(next(p for p in admin_products if p["id"] == product_id)["stock"], 10)
        status, history = self.json_request("GET", "/api/admin/inventory")
        self.assertEqual(status, 200)
        self.assertEqual(sum(r["delta"] for r in history if r["product_name"] == product_data["name"]), 10)

        status, too_many = self.json_request("POST", "/api/enquiries", {
            **enquiry, "items": [{"product_id": product_id, "quantity": 11}],
        })
        self.assertEqual(status, 409)
        status, _ = self.json_request("DELETE", f"/api/admin/products/{product_id}")
        self.assertEqual(status, 409)

        update = {**product_data, "stock": "12", "active": False, "images": []}
        status, _ = self.json_request("PUT", f"/api/admin/products/{product_id}", update)
        self.assertEqual(status, 200)
        status, public = self.json_request("GET", "/api/public")
        self.assertNotIn(product_id, [p["id"] for p in public["products"]])
        self.assertEqual(self.request("GET", f"/p/waterproof-marine-ply-{product_id.lower()}")[0], 200)

        status, _ = self.json_request("POST", "/api/admin/settings", {
            "shop_name": "Maruti Boards Studio", "phone": "+91 98765 43210",
            "phone2": "6267535802",
            "whatsapp": "919876543210", "address": "Shop 4, Main Market",
            "maps_url": "https://maps.google.com/?q=Maruti+Boards", "show_prices": True,
        })
        self.assertEqual(status, 200)
        self.assertEqual(self.json_request("GET", "/api/public")[1]["settings"]["shop_name"], "Maruti Boards Studio")
        self.assertEqual(self.json_request("GET", "/api/public")[1]["settings"]["phone2"], "6267535802")

        status, csv_body, headers = self.request("GET", "/api/admin/enquiries.csv")
        self.assertEqual(status, 200)
        self.assertIn("text/csv", headers["Content-Type"])
        self.assertIn(b"Asha Sharma", csv_body)
        self.assertIn(b"asha@example.com", csv_body)
        self.assertIn(b"Vijay Nagar, Indore", csv_body)

        status, _ = self.json_request("DELETE", f"/api/admin/categories/{custom['id']}")
        self.assertEqual(status, 200)
        status, _ = self.json_request("DELETE", f"/api/admin/products/{empty_product['id']}")
        self.assertEqual(status, 200)

        status, _ = self.json_request("POST", "/api/admin/access-code", {
            "current_code":"test-admin-code-2026",
            "new_code":"updated-test-code-2026",
        })
        self.assertEqual(status, 200)
        status, _ = self.json_request("GET", "/api/admin/dashboard")
        self.assertEqual(status, 401)
        status, _ = self.json_request("POST", "/api/admin/code-login", {
            "code":"updated-test-code-2026",
        })
        self.assertEqual(status, 201)
        status, _ = self.json_request("GET", "/api/admin/dashboard")
        self.assertEqual(status, 200)


if __name__ == "__main__":
    unittest.main()
