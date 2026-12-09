from __future__ import annotations

import base64
import csv
import hashlib
import hmac
import io
import json
import mimetypes
import os
import re
import secrets
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
UPLOADS = Path(os.environ.get("MARUTI_UPLOADS", ROOT / "storage" / "uploads"))
DB_PATH = Path(os.environ.get("MARUTI_DB", ROOT / "storage" / "maruti.sqlite3"))
VOICE_DIR = Path(os.environ.get("MARUTI_VOICE", DB_PATH.parent / "voice"))
HOST = os.environ.get("MARUTI_HOST", "127.0.0.1")
PORT = int(os.environ.get("MARUTI_PORT", "8000"))
ROUNDS = 310_000
SESSION_SECONDS = 7 * 24 * 60 * 60
MAX_BODY = 14 * 1024 * 1024
MAX_IMAGE = 5 * 1024 * 1024
MAX_VOICE = 5 * 1024 * 1024
DEFAULT_ADMIN_CODE_SALT = "6815604acd83d8bf5efe60403ff5f6c7"
DEFAULT_ADMIN_CODE_HASH = "d5ff09153d6ded039f621dbf2987b75d5c3205a5610a1ca255b2b4d32f9f1330"

SCHEMA = """
CREATE TABLE IF NOT EXISTS admins(id INTEGER PRIMARY KEY,username TEXT NOT NULL UNIQUE COLLATE NOCASE,salt BLOB NOT NULL,password_hash BLOB NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY,admin_id INTEGER NOT NULL REFERENCES admins(id) ON DELETE CASCADE,expires_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS customer_accounts(id INTEGER PRIMARY KEY,name TEXT NOT NULL,email TEXT NOT NULL UNIQUE COLLATE NOCASE,phone TEXT NOT NULL UNIQUE,salt BLOB NOT NULL,password_hash BLOB NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS customer_sessions(token_hash TEXT PRIMARY KEY,customer_id INTEGER NOT NULL REFERENCES customer_accounts(id) ON DELETE CASCADE,expires_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS customer_addresses(id INTEGER PRIMARY KEY,customer_id INTEGER NOT NULL REFERENCES customer_accounts(id) ON DELETE CASCADE,label TEXT NOT NULL,location TEXT NOT NULL,is_default INTEGER NOT NULL DEFAULT 0,created_at TEXT NOT NULL,UNIQUE(customer_id,location));
CREATE TABLE IF NOT EXISTS categories(id INTEGER PRIMARY KEY,name TEXT NOT NULL UNIQUE COLLATE NOCASE,description TEXT NOT NULL DEFAULT '',image TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS products(id TEXT PRIMARY KEY,name TEXT NOT NULL,slug TEXT NOT NULL,category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,description TEXT NOT NULL DEFAULT '',brand TEXT NOT NULL DEFAULT '',thickness TEXT NOT NULL DEFAULT '',dimensions TEXT NOT NULL DEFAULT '',specifications TEXT NOT NULL DEFAULT '',price REAL,active INTEGER NOT NULL DEFAULT 1,featured INTEGER NOT NULL DEFAULT 0,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS inventory(product_id TEXT PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,quantity INTEGER NOT NULL DEFAULT 0 CHECK(quantity>=0));
CREATE TABLE IF NOT EXISTS product_images(id INTEGER PRIMARY KEY,product_id TEXT NOT NULL REFERENCES products(id) ON DELETE CASCADE,path TEXT NOT NULL,sort_order INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS inventory_history(id INTEGER PRIMARY KEY,product_id TEXT REFERENCES products(id) ON DELETE SET NULL,product_name TEXT NOT NULL,delta INTEGER NOT NULL,quantity_after INTEGER NOT NULL,reason TEXT NOT NULL,actor TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS enquiries(id TEXT PRIMARY KEY,customer_id INTEGER REFERENCES customer_accounts(id) ON DELETE SET NULL,customer_name TEXT NOT NULL,customer_email TEXT NOT NULL DEFAULT '',phone TEXT NOT NULL,delivery_location TEXT NOT NULL DEFAULT '',message TEXT NOT NULL DEFAULT '',status TEXT NOT NULL DEFAULT 'Pending',stock_deducted INTEGER NOT NULL DEFAULT 0,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS enquiry_items(id INTEGER PRIMARY KEY,enquiry_id TEXT NOT NULL REFERENCES enquiries(id) ON DELETE CASCADE,product_id TEXT REFERENCES products(id) ON DELETE SET NULL,product_name TEXT NOT NULL,category_name TEXT NOT NULL DEFAULT '',quantity INTEGER NOT NULL,price REAL);
CREATE TABLE IF NOT EXISTS enquiry_audio(enquiry_id TEXT PRIMARY KEY REFERENCES enquiries(id) ON DELETE CASCADE,path TEXT NOT NULL,mime_type TEXT NOT NULL,duration REAL NOT NULL DEFAULT 0,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS auth_attempts(username TEXT NOT NULL,ip TEXT NOT NULL,failures INTEGER NOT NULL DEFAULT 0,locked_until TEXT NOT NULL DEFAULT '',PRIMARY KEY(username,ip));
CREATE INDEX IF NOT EXISTS idx_products_active ON products(active,featured,created_at);
CREATE INDEX IF NOT EXISTS idx_enquiries_created ON enquiries(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_customer_sessions_expiry ON customer_sessions(expires_at);
"""

SEED_CATEGORIES = [
    ("Plywood", "Dependable boards for furniture and interiors."),
    ("Commercial Plywood", "Versatile boards for everyday projects."),
    ("Waterproof Plywood", "Moisture-resistant options for demanding spaces."),
    ("MDF Boards", "Smooth boards for precise cutting and finishing."),
    ("HDHMR Boards", "High-density boards for refined interiors."),
    ("Particle Boards", "Practical engineered boards for furniture."),
    ("Laminated Boards", "Ready-finished surfaces in a range of styles."),
    ("Flush Doors", "Clean, sturdy door solutions."),
    ("Block Boards", "Light, stable boards for furniture and doors."),
    ("Decorative Boards", "Statement surfaces for distinctive interiors."),
]
DEFAULTS = {
    "shop_name": "MARUTI BOARDS",
    "about": "Quality boards and dependable guidance for your next project.",
    "phone": "9755042177",
    "phone2": "6267535802",
    "whatsapp": "919755042177",
    "address": "Khajuri Khiriya Bypass Chowk, Jabalpur, Madhya Pradesh",
    "maps_url": "",
    "show_prices": "0",
    "show_announcement": "1",
    "show_hero": "1",
    "show_trust": "1",
    "show_feature": "1",
    "show_about": "1",
    "show_contact": "1",
    "show_footer": "1",
    "enable_animations": "1",
    "theme_pine_dark": "#24332a",
    "theme_pine": "#394a3d",
    "theme_gold": "#ca9d60",
    "theme_wood": "#865332",
    "theme_paper": "#f6f4ef",
    "theme_ink": "#262721",
}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=12)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    UPLOADS.mkdir(parents=True, exist_ok=True)
    VOICE_DIR.mkdir(parents=True, exist_ok=True)
    with db() as con:
        con.executescript(SCHEMA)
        for name, declaration in (
            ("customer_id", "INTEGER REFERENCES customer_accounts(id) ON DELETE SET NULL"),
            ("customer_email", "TEXT NOT NULL DEFAULT ''"),
            ("delivery_location", "TEXT NOT NULL DEFAULT ''"),
        ):
            columns = {row["name"] for row in con.execute("PRAGMA table_info(enquiries)")}
            if name not in columns:
                con.execute(f"ALTER TABLE enquiries ADD COLUMN {name} {declaration}")
        con.execute("CREATE INDEX IF NOT EXISTS idx_customer_enquiries ON enquiries(customer_id,created_at DESC)")
        con.execute(
            "INSERT OR IGNORE INTO customer_addresses(customer_id,label,location,is_default,created_at) "
            "SELECT customer_id,'Saved address',delivery_location,0,MIN(created_at) FROM enquiries "
            "WHERE customer_id IS NOT NULL AND LENGTH(TRIM(delivery_location))>=3 "
            "GROUP BY customer_id,delivery_location"
        )
        con.execute("UPDATE customer_addresses SET is_default=1 WHERE id IN (SELECT MIN(id) FROM customer_addresses GROUP BY customer_id) AND customer_id NOT IN (SELECT customer_id FROM customer_addresses WHERE is_default=1)")
        for name, description in SEED_CATEGORIES:
            con.execute("INSERT OR IGNORE INTO categories(name,description,created_at) VALUES(?,?,?)",
                        (name, description, now()))
        defaults = dict(DEFAULTS)
        configured_code = os.environ.get("MARUTI_ADMIN_CODE", "").strip()
        if configured_code:
            code_salt = secrets.token_bytes(16)
            defaults["admin_code_salt"] = code_salt.hex()
            defaults["admin_code_hash"] = hashlib.pbkdf2_hmac(
                "sha256", configured_code.encode("utf-8"), code_salt, ROUNDS
            ).hex()
        else:
            defaults["admin_code_salt"] = DEFAULT_ADMIN_CODE_SALT
            defaults["admin_code_hash"] = DEFAULT_ADMIN_CODE_HASH
        for key, value in defaults.items():
            con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (key, value))
        for key in ("phone", "phone2", "whatsapp", "address"):
            row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
            if row and not row["value"].strip():
                con.execute("UPDATE settings SET value=? WHERE key=?", (DEFAULTS[key], key))
        configured_code = os.environ.get("MARUTI_ADMIN_CODE", "").strip()
        has_code = con.execute("SELECT 1 FROM settings WHERE key='admin_code_hash'").fetchone()
        if configured_code and not has_code:
            code_salt = secrets.token_bytes(16)
            code_hash = hashlib.pbkdf2_hmac("sha256", configured_code.encode("utf-8"), code_salt, ROUNDS).hex()
            con.execute("INSERT INTO settings(key,value) VALUES('admin_code_salt',?)", (code_salt.hex(),))
            con.execute("INSERT INTO settings(key,value) VALUES('admin_code_hash',?)", (code_hash,))


def digest(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ROUNDS)


def verify_admin_code(con, code):
    if not isinstance(code, str) or not code or len(code) > 200:
        return False
    values = {r["key"]: r["value"] for r in con.execute(
        "SELECT key,value FROM settings WHERE key IN ('admin_code_salt','admin_code_hash')"
    )}
    try:
        salt = bytes.fromhex(values["admin_code_salt"])
        expected = bytes.fromhex(values["admin_code_hash"])
    except (KeyError, ValueError):
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", code.encode("utf-8"), salt, ROUNDS)
    return hmac.compare_digest(candidate, expected)


def slugify(value):
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "board"


def settings(con, public=False):
    result = {r["key"]: r["value"] for r in con.execute("SELECT key,value FROM settings")}
    result.pop("admin_code_salt", None)
    result.pop("admin_code_hash", None)
    if public:
        result.pop("show_prices", None)
    return result


def images(con, product_id):
    return [r["path"] for r in con.execute(
        "SELECT path FROM product_images WHERE product_id=? ORDER BY sort_order,id", (product_id,))]


def clean_uploads(paths):
    for path in paths:
        if isinstance(path, str) and path.startswith("/uploads/"):
            try:
                (UPLOADS / Path(path).name).unlink(missing_ok=True)
            except OSError:
                pass


def parse_image(data_url):
    if not isinstance(data_url, str) or "," not in data_url:
        raise APIError(400, "Choose a valid JPEG, PNG or WebP image.")
    header, encoded = data_url.split(",", 1)
    mime = header[5:].split(";", 1)[0].lower() if header.startswith("data:") else ""
    allowed = {
        "image/jpeg": (".jpg", lambda b: b.startswith(b"\xff\xd8\xff")),
        "image/png": (".png", lambda b: b.startswith(b"\x89PNG\r\n\x1a\n")),
        "image/webp": (".webp", lambda b: len(b) > 12 and b[:4] == b"RIFF" and b[8:12] == b"WEBP"),
    }
    if mime not in allowed or not header.endswith(";base64"):
        raise APIError(400, "Use a JPEG, PNG or WebP image.")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except Exception:
        raise APIError(400, "The selected image could not be read.")
    if not raw or len(raw) > MAX_IMAGE or not allowed[mime][1](raw):
        raise APIError(400, "Image is invalid or larger than 5 MB.")
    return raw, allowed[mime][0]


def save_image(data_url):
    raw, ext = parse_image(data_url)
    name = secrets.token_hex(16) + ext
    (UPLOADS / name).write_bytes(raw)
    return "/uploads/" + name


def save_voice_note(data_url):
    allowed = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".m4a",
               "audio/mpeg": ".mp3", "audio/wav": ".wav", "audio/x-wav": ".wav"}
    if not isinstance(data_url, str) or len(data_url) > 9 * 1024 * 1024:
        raise APIError(400, "Voice notes must be 5 MB or smaller.")
    header, separator, encoded = data_url.partition(",")
    mime = header[5:].split(";", 1)[0].lower() if header.startswith("data:") else ""
    if not separator or mime not in allowed or not header.endswith(";base64"):
        raise APIError(400, "Use a supported audio recording format.")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except Exception:
        raise APIError(400, "The voice recording could not be read.")
    if not raw or len(raw) > MAX_VOICE:
        raise APIError(400, "Voice notes must be 5 MB or smaller.")
    name = secrets.token_hex(16) + allowed[mime]
    (VOICE_DIR / name).write_bytes(raw)
    return name, mime


class APIError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


class Handler(BaseHTTPRequestHandler):
    server_version = "MarutiBoards/1.0"
    sys_version = ""

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.client_address[0], fmt % args))

    def send_headers(self, status, content_type="application/json; charset=utf-8", extra=(), length=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        self.send_header("Cache-Control", "no-store")
        for key, value in extra:
            self.send_header(key, value)
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.end_headers()

    def json(self, value, status=200, extra=()):
        body = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
        self.send_headers(status, extra=extra, length=len(body))
        self.wfile.write(body)

    def error(self, status, message):
        raise APIError(status, message)

    def body(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if size < 0 or size > MAX_BODY:
            self.error(413, "Request is too large.")
        try:
            data = json.loads(self.rfile.read(size).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.error(400, "Send valid JSON.")
        if not isinstance(data, dict):
            self.error(400, "Invalid request data.")
        return data

    def admin(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except Exception:
            return None
        item = cookie.get("maruti_session")
        if not item:
            return None
        token_hash = hashlib.sha256(item.value.encode()).hexdigest()
        with db() as con:
            row = con.execute(
                "SELECT a.id,a.username FROM sessions s JOIN admins a ON a.id=s.admin_id "
                "WHERE s.token_hash=? AND s.expires_at>?", (token_hash, now())).fetchone()
        return dict(row) if row else None

    def customer(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except Exception:
            return None
        item = cookie.get("maruti_customer_session")
        if not item:
            return None
        token_hash = hashlib.sha256(item.value.encode()).hexdigest()
        with db() as con:
            row = con.execute(
                "SELECT c.id,c.name,c.email,c.phone FROM customer_sessions s "
                "JOIN customer_accounts c ON c.id=s.customer_id "
                "WHERE s.token_hash=? AND s.expires_at>?", (token_hash, now())).fetchone()
        return dict(row) if row else None

    def need_admin(self):
        admin = self.admin()
        if not admin:
            self.error(401, "Please sign in to continue.")
        return admin

    def cookie(self, token="", age=0):
        fields = [f"maruti_session={token}", "Path=/", "HttpOnly", "SameSite=Lax", f"Max-Age={age}"]
        if os.environ.get("MARUTI_COOKIE_SECURE") == "1":
            fields.append("Secure")
        return ("Set-Cookie", "; ".join(fields))

    def customer_cookie(self, token="", age=0):
        fields = [f"maruti_customer_session={token}", "Path=/", "HttpOnly", "SameSite=Lax", f"Max-Age={age}"]
        if os.environ.get("MARUTI_COOKIE_SECURE") == "1":
            fields.append("Secure")
        return ("Set-Cookie", "; ".join(fields))

    def dispatch(self, method):
        try:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            if method == "GET":
                self.get(path)
            elif method == "POST":
                self.post(path)
            elif method == "PUT":
                self.put(path)
            elif method == "DELETE":
                self.delete(path)
            else:
                self.error(405, "Method not allowed.")
        except APIError as exc:
            self.json({"error": exc.message}, exc.status)
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as exc:
            print("Request failed:", repr(exc))
            self.json({"error": "Something went wrong. Please try again."}, 500)

    def do_GET(self): self.dispatch("GET")
    def do_POST(self): self.dispatch("POST")
    def do_PUT(self): self.dispatch("PUT")
    def do_DELETE(self): self.dispatch("DELETE")

    def static_file(self, path):
        if not path.is_file():
            self.error(404, "File not found.")
        data = path.read_bytes()
        self.send_headers(200, mimetypes.guess_type(path.name)[0] or "application/octet-stream",
                          length=len(data))
        self.wfile.write(data)

    def get(self, path):
        if path == "/api/public":
            with db() as con:
                cfg = settings(con)
                cats = [dict(r) for r in con.execute(
                    "SELECT c.id,c.name,c.description,c.image,COUNT(p.id) product_count FROM categories c "
                    "LEFT JOIN products p ON p.category_id=c.id AND p.active=1 GROUP BY c.id ORDER BY c.name")]
                rows = con.execute(
                    "SELECT p.*,c.name category_name,COALESCE(i.quantity,0) quantity FROM products p "
                    "LEFT JOIN categories c ON c.id=p.category_id LEFT JOIN inventory i ON i.product_id=p.id "
                    "WHERE p.active=1 ORDER BY p.featured DESC,p.created_at DESC").fetchall()
                result = []
                for row in rows:
                    item = dict(row)
                    item["available"] = item.pop("quantity") > 0
                    item["featured"] = bool(item["featured"])
                    item["images"] = images(con, item["id"])
                    if cfg.get("show_prices") != "1":
                        item.pop("price", None)
                    result.append(item)
                self.json({"settings": settings(con, public=True), "categories": cats, "products": result})
            return
        if path == "/api/me":
            admin = self.admin()
            with db() as con:
                setup = con.execute("SELECT COUNT(*) FROM admins").fetchone()[0] == 0
            self.json({"authenticated": bool(admin), "admin": admin, "setup_needed": setup})
            return
        if path == "/api/customer/me":
            customer = self.customer()
            self.json({"authenticated": bool(customer), "customer": customer})
            return
        if path == "/api/customer/orders":
            customer = self.customer_profile()
            with db() as con:
                orders = []
                rows = con.execute(
                    "SELECT id,status,delivery_location,created_at FROM enquiries "
                    "WHERE customer_id=? ORDER BY created_at DESC", (customer["id"],)
                ).fetchall()
                for row in rows:
                    order = dict(row)
                    order["items"] = [dict(item) for item in con.execute(
                        "SELECT product_id,product_name,quantity FROM enquiry_items WHERE enquiry_id=? ORDER BY id",
                        (row["id"],)
                    )]
                    orders.append(order)
            self.json(orders)
            return
        if path == "/api/customer/addresses":
            customer = self.customer_profile()
            with db() as con:
                rows = [dict(row) for row in con.execute(
                    "SELECT id,label,location,is_default FROM customer_addresses "
                    "WHERE customer_id=? ORDER BY is_default DESC,created_at DESC,id DESC",
                    (customer["id"],)
                )]
            self.json(rows)
            return
        audio_match = re.fullmatch(r"/api/admin/enquiries/([^/]+)/audio", path)
        if audio_match:
            self.need_admin()
            self.admin_enquiry_audio(unquote(audio_match.group(1)))
            return
        if path == "/api/admin/dashboard":
            self.need_admin()
            with db() as con:
                counts = {
                    "products": con.execute("SELECT COUNT(*) FROM products").fetchone()[0],
                    "categories": con.execute("SELECT COUNT(*) FROM categories").fetchone()[0],
                    "available": con.execute("SELECT COUNT(*) FROM products p JOIN inventory i ON p.id=i.product_id WHERE p.active=1 AND i.quantity>0").fetchone()[0],
                    "out_of_stock": con.execute("SELECT COUNT(*) FROM products p LEFT JOIN inventory i ON p.id=i.product_id WHERE p.active=1 AND COALESCE(i.quantity,0)=0").fetchone()[0],
                    "total_stock": con.execute("SELECT COALESCE(SUM(quantity),0) FROM inventory").fetchone()[0],
                    "pending": con.execute("SELECT COUNT(*) FROM enquiries WHERE status='Pending'").fetchone()[0],
                }
                recent_products = [dict(r) for r in con.execute(
                    "SELECT p.id,p.name,p.created_at,c.name category_name,COALESCE(i.quantity,0) stock "
                    "FROM products p LEFT JOIN categories c ON c.id=p.category_id "
                    "LEFT JOIN inventory i ON i.product_id=p.id ORDER BY p.created_at DESC LIMIT 5")]
                recent_enquiries = [dict(r) for r in con.execute(
                    "SELECT id,customer_name,customer_email,phone,delivery_location,status,created_at FROM enquiries ORDER BY created_at DESC LIMIT 5")]
            self.json({"counts": counts, "recent_products": recent_products, "recent_enquiries": recent_enquiries})
            return
        if path == "/api/admin/categories":
            self.need_admin()
            with db() as con:
                self.json([dict(r) for r in con.execute(
                    "SELECT c.*,COUNT(p.id) product_count FROM categories c "
                    "LEFT JOIN products p ON p.category_id=c.id GROUP BY c.id ORDER BY c.name")])
            return
        if path == "/api/admin/products":
            self.need_admin()
            with db() as con:
                rows = con.execute(
                    "SELECT p.*,c.name category_name,COALESCE(i.quantity,0) stock FROM products p "
                    "LEFT JOIN categories c ON c.id=p.category_id LEFT JOIN inventory i ON i.product_id=p.id "
                    "ORDER BY p.created_at DESC").fetchall()
                out = []
                for r in rows:
                    item = dict(r)
                    item["active"] = bool(item["active"])
                    item["featured"] = bool(item["featured"])
                    item["images"] = images(con, item["id"])
                    out.append(item)
            self.json(out)
            return
        if path == "/api/admin/enquiries":
            self.need_admin()
            with db() as con:
                out = []
                for r in con.execute("SELECT * FROM enquiries ORDER BY created_at DESC"):
                    item = dict(r)
                    item["items"] = [dict(x) for x in con.execute(
                        "SELECT product_id,product_name,category_name,quantity,price FROM enquiry_items WHERE enquiry_id=?",
                        (r["id"],))]
                    item["has_voice_note"] = bool(con.execute(
                        "SELECT 1 FROM enquiry_audio WHERE enquiry_id=?", (r["id"],)
                    ).fetchone())
                    out.append(item)
            self.json(out)
            return
        if path == "/api/admin/inventory":
            self.need_admin()
            with db() as con:
                self.json([dict(r) for r in con.execute(
                    "SELECT product_name,delta,quantity_after,reason,actor,created_at "
                    "FROM inventory_history ORDER BY created_at DESC,id DESC LIMIT 300")])
            return
        if path == "/api/admin/settings":
            self.need_admin()
            with db() as con: self.json(settings(con))
            return
        if path == "/api/admin/enquiries.csv":
            self.need_admin()
            out = io.StringIO(newline="")
            writer = csv.writer(out)
            writer.writerow(["Enquiry ID", "Customer", "Email", "Phone", "Delivery / project location", "Products", "Status", "Message", "Created"])
            with db() as con:
                for order in con.execute("SELECT * FROM enquiries ORDER BY created_at DESC"):
                    items = con.execute("SELECT product_name,quantity FROM enquiry_items WHERE enquiry_id=?",
                                        (order["id"],)).fetchall()
                    writer.writerow([order["id"], order["customer_name"], order["customer_email"], order["phone"], order["delivery_location"],
                                     "; ".join(f'{i["product_name"]} x {i["quantity"]}' for i in items),
                                     order["status"], order["message"], order["created_at"]])
            data = ("\ufeff" + out.getvalue()).encode("utf-8")
            self.send_headers(200, "text/csv; charset=utf-8",
                              [("Content-Disposition", 'attachment; filename="maruti-enquiries.csv"')],
                              len(data))
            self.wfile.write(data)
            return
        if path == "/account":
            self.static_file(STATIC / "account.html")
            return
        if path == "/" or path.startswith("/p/"):
            self.static_file(STATIC / "index.html")
            return
        if path in ("/customer.js", "/customer.css", "/account.js", "/account.css", "/i18n.js", "/styles.css", "/admin.css", "/brand-logo.jpeg"):
            self.static_file(STATIC / path.lstrip("/"))
            return
        if path in ("/admin.js", "/admin.css"):
            self.static_file(STATIC / path.lstrip("/"))
            return
        if path in ("/admin", "/admin/"):
            self.static_file(STATIC / "admin.html")
            return
        if path.startswith("/uploads/"):
            name = path.rsplit("/", 1)[-1]
            if not re.fullmatch(r"[a-f0-9]{32}\.(?:jpg|png|webp)", name):
                self.error(404, "File not found.")
            self.static_file(UPLOADS / name)
            return
        self.error(404, "Page not found.")

    def post(self, path):
        if path == "/api/admin/code-login":
            self.admin_code_login()
            return
        if path in ("/api/setup", "/api/login"):
            self.error(404, "Use the admin access-code page.")
        if path == "/api/admin/access-code":
            self.need_admin()
            self.change_admin_code()
            return
        if path == "/api/customer/register":
            self.register_customer()
            return
        if path == "/api/customer/login":
            self.login_customer()
            return
        if path == "/api/customer/logout":
            cookie = SimpleCookie()
            cookie.load(self.headers.get("Cookie", ""))
            item = cookie.get("maruti_customer_session")
            if item:
                with db() as con:
                    con.execute("DELETE FROM customer_sessions WHERE token_hash=?",
                                (hashlib.sha256(item.value.encode()).hexdigest(),))
            self.json({"ok": True}, extra=[self.customer_cookie()])
            return
        if path == "/api/customer/addresses":
            self.save_customer_address()
            return
        default_match = re.fullmatch(r"/api/customer/addresses/(\d+)/default", path)
        if default_match:
            self.set_default_customer_address(int(default_match.group(1)))
            return
        if path == "/api/setup":
            if self.client_address[0] not in ("127.0.0.1", "::1"):
                self.error(403, "Initial admin setup is available only on this computer.")
            data = self.body()
            user, password = str(data.get("username", "")).strip(), str(data.get("password", ""))
            if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", user):
                self.error(400, "Username must have 3–32 letters, numbers, dots, dashes or underscores.")
            if len(password) < 12 or len(password) > 200:
                self.error(400, "Use a password that is at least 12 characters long.")
            salt = secrets.token_bytes(16)
            token = secrets.token_urlsafe(36)
            expiry = (datetime.now(timezone.utc) + timedelta(seconds=SESSION_SECONDS)).isoformat(timespec="seconds")
            with db() as con:
                con.execute("BEGIN IMMEDIATE")
                if con.execute("SELECT 1 FROM admins").fetchone():
                    self.error(409, "Admin setup has already been completed.")
                con.execute("INSERT INTO admins(username,salt,password_hash,created_at) VALUES(?,?,?,?)",
                            (user, salt, digest(password, salt), now()))
                admin_id = con.execute("SELECT id FROM admins WHERE username=?", (user,)).fetchone()[0]
                con.execute("INSERT INTO sessions(token_hash,admin_id,expires_at) VALUES(?,?,?)",
                            (hashlib.sha256(token.encode()).hexdigest(), admin_id, expiry))
            self.json({"ok": True, "admin": {"id": admin_id, "username": user}},
                      201, [self.cookie(token, SESSION_SECONDS)])
            return
        if path == "/api/login":
            data = self.body()
            user, password = str(data.get("username", "")).strip()[:64], str(data.get("password", ""))[:200]
            ip = self.client_address[0]
            token = secrets.token_urlsafe(36)
            expiry = (datetime.now(timezone.utc) + timedelta(seconds=SESSION_SECONDS)).isoformat(timespec="seconds")
            invalid = False
            with db() as con:
                key = user or "unknown"
                attempt = con.execute("SELECT failures,locked_until FROM auth_attempts WHERE username=? AND ip=?",
                                      (key, ip)).fetchone()
                if attempt and attempt["locked_until"] > now():
                    self.error(429, "Too many attempts. Wait 15 minutes and try again.")
                admin = con.execute("SELECT * FROM admins WHERE username=?", (user,)).fetchone()
                valid = bool(admin) and hmac.compare_digest(digest(password, admin["salt"]), admin["password_hash"])
                if not valid:
                    failures = (attempt["failures"] if attempt else 0) + 1
                    locked = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat(timespec="seconds") if failures >= 5 else ""
                    con.execute("INSERT INTO auth_attempts(username,ip,failures,locked_until) VALUES(?,?,?,?) "
                                "ON CONFLICT(username,ip) DO UPDATE SET failures=excluded.failures,locked_until=excluded.locked_until",
                                (key, ip, failures, locked))
                    invalid = True
                else:
                    con.execute("DELETE FROM auth_attempts WHERE username=? AND ip=?", (key, ip))
                    con.execute("INSERT INTO sessions(token_hash,admin_id,expires_at) VALUES(?,?,?)",
                                (hashlib.sha256(token.encode()).hexdigest(), admin["id"], expiry))
            if invalid:
                self.error(401, "Username or password was not correct.")
            self.json({"ok": True, "admin": {"id": admin["id"], "username": admin["username"]}},
                      extra=[self.cookie(token, SESSION_SECONDS)])
            return
        if path == "/api/logout":
            cookie = SimpleCookie()
            cookie.load(self.headers.get("Cookie", ""))
            item = cookie.get("maruti_session")
            if item:
                with db() as con:
                    con.execute("DELETE FROM sessions WHERE token_hash=?",
                                (hashlib.sha256(item.value.encode()).hexdigest(),))
            self.json({"ok": True}, extra=[self.cookie()])
            return
        if path == "/api/enquiries":
            self.customer_enquiry()
            return
        if path == "/api/selection/validate":
            self.validate_selection()
            return
        if path == "/api/admin/products":
            self.need_admin()
            self.save_product(None)
            return
        if path == "/api/admin/categories":
            self.need_admin()
            self.save_category(None)
            return
        if path == "/api/admin/settings":
            self.need_admin()
            self.save_settings()
            return
        if path == "/api/admin/password":
            self.change_password()
            return
        self.error(404, "Page not found.")

    def admin_code_login(self):
        data = self.body()
        code = str(data.get("code", ""))[:200]
        ip = self.client_address[0]
        key = "admin-code"
        token = secrets.token_urlsafe(36)
        expiry = (datetime.now(timezone.utc) + timedelta(seconds=SESSION_SECONDS)).isoformat(timespec="seconds")
        invalid = False
        with db() as con:
            attempt = con.execute(
                "SELECT failures,locked_until FROM auth_attempts WHERE username=? AND ip=?", (key, ip)
            ).fetchone()
            if attempt and attempt["locked_until"] > now():
                self.error(429, "Too many attempts. Wait 15 minutes and try again.")
            if not verify_admin_code(con, code):
                failures = (attempt["failures"] if attempt else 0) + 1
                locked = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat(timespec="seconds") if failures >= 5 else ""
                con.execute(
                    "INSERT INTO auth_attempts(username,ip,failures,locked_until) VALUES(?,?,?,?) "
                    "ON CONFLICT(username,ip) DO UPDATE SET failures=excluded.failures,locked_until=excluded.locked_until",
                    (key, ip, failures, locked)
                )
                invalid = True
            else:
                con.execute("DELETE FROM auth_attempts WHERE username=? AND ip=?", (key, ip))
                admin = con.execute("SELECT id,username FROM admins ORDER BY id LIMIT 1").fetchone()
                if not admin:
                    random_salt = secrets.token_bytes(16)
                    random_password = secrets.token_urlsafe(48)
                    con.execute("INSERT INTO admins(username,salt,password_hash,created_at) VALUES(?,?,?,?)",
                                ("admin", random_salt, digest(random_password, random_salt), now()))
                    admin = con.execute("SELECT id,username FROM admins WHERE username='admin'").fetchone()
                con.execute("INSERT INTO sessions(token_hash,admin_id,expires_at) VALUES(?,?,?)",
                            (hashlib.sha256(token.encode()).hexdigest(), admin["id"], expiry))
        if invalid:
            self.error(401, "That access code was not correct.")
        self.json({"ok": True, "admin": {"id": admin["id"], "username": admin["username"]}},
                  extra=[self.cookie(token, SESSION_SECONDS)])

    def change_admin_code(self):
        data = self.body()
        current = str(data.get("current_code", ""))
        new_code = str(data.get("new_code", ""))
        if len(new_code) < 8 or len(new_code) > 200:
            self.error(400, "Use a new access code that is at least 8 characters.")
        with db() as con:
            if not verify_admin_code(con, current):
                self.error(401, "Current access code was not correct.")
            salt = secrets.token_bytes(16)
            code_hash = hashlib.pbkdf2_hmac("sha256", new_code.encode("utf-8"), salt, ROUNDS).hex()
            con.execute("UPDATE settings SET value=? WHERE key='admin_code_salt'", (salt.hex(),))
            con.execute("UPDATE settings SET value=? WHERE key='admin_code_hash'", (code_hash,))
            con.execute("DELETE FROM sessions")
        self.json({"ok": True}, extra=[self.cookie()])

    def register_customer(self):
        data = self.body()
        name = str(data.get("name", "")).strip()
        email = str(data.get("email", "")).strip().lower()
        raw_phone = str(data.get("phone", "")).strip()
        phone = re.sub(r"\D", "", raw_phone)
        password = str(data.get("password", ""))
        if len(name) < 2 or len(name) > 100:
            self.error(400, "Enter your name (2 to 100 characters).")
        if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            self.error(400, "Enter a valid email address.")
        if len(phone) < 10 or len(phone) > 15:
            self.error(400, "Enter a phone number with 10 to 15 digits.")
        if len(password) < 8 or len(password) > 200:
            self.error(400, "Use a password with at least 8 characters.")
        salt = secrets.token_bytes(16)
        token = secrets.token_urlsafe(36)
        expiry = (datetime.now(timezone.utc) + timedelta(seconds=SESSION_SECONDS)).isoformat(timespec="seconds")
        try:
            with db() as con:
                con.execute("BEGIN IMMEDIATE")
                con.execute(
                    "INSERT INTO customer_accounts(name,email,phone,salt,password_hash,created_at) VALUES(?,?,?,?,?,?)",
                    (name, email, phone, salt, digest(password, salt), now())
                )
                customer = con.execute(
                    "SELECT id,name,email,phone FROM customer_accounts WHERE email=?", (email,)
                ).fetchone()
                con.execute("INSERT INTO customer_sessions(token_hash,customer_id,expires_at) VALUES(?,?,?)",
                            (hashlib.sha256(token.encode()).hexdigest(), customer["id"], expiry))
        except sqlite3.IntegrityError:
            self.error(409, "That email address or phone number is already registered. Sign in instead.")
        self.json({"ok": True, "customer": dict(customer)}, 201,
                  [self.customer_cookie(token, SESSION_SECONDS)])

    def login_customer(self):
        data = self.body()
        identity = str(data.get("identity", "")).strip()[:254]
        password = str(data.get("password", ""))[:200]
        email_identity = identity.lower()
        phone_identity = re.sub(r"\D", "", identity)
        lookup = email_identity if "@" in email_identity else phone_identity
        phone_alternate = ("91" + phone_identity if len(phone_identity) == 10 else
                           phone_identity[-10:] if len(phone_identity) == 12 and phone_identity.startswith("91") else "")
        key = "customer:" + (lookup or "unknown")
        ip = self.client_address[0]
        token = secrets.token_urlsafe(36)
        expiry = (datetime.now(timezone.utc) + timedelta(seconds=SESSION_SECONDS)).isoformat(timespec="seconds")
        invalid = False
        with db() as con:
            attempt = con.execute(
                "SELECT failures,locked_until FROM auth_attempts WHERE username=? AND ip=?", (key, ip)
            ).fetchone()
            if attempt and attempt["locked_until"] > now():
                self.error(429, "Too many attempts. Wait 15 minutes and try again.")
            customer = con.execute(
                "SELECT * FROM customer_accounts WHERE email=? OR phone=? OR phone=? LIMIT 1",
                (email_identity, phone_identity, phone_alternate)
            ).fetchone()
            valid = bool(customer) and hmac.compare_digest(digest(password, customer["salt"]), customer["password_hash"])
            if not valid:
                failures = (attempt["failures"] if attempt else 0) + 1
                locked = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat(timespec="seconds") if failures >= 5 else ""
                con.execute(
                    "INSERT INTO auth_attempts(username,ip,failures,locked_until) VALUES(?,?,?,?) "
                    "ON CONFLICT(username,ip) DO UPDATE SET failures=excluded.failures,locked_until=excluded.locked_until",
                    (key, ip, failures, locked)
                )
                invalid = True
            else:
                con.execute("DELETE FROM auth_attempts WHERE username=? AND ip=?", (key, ip))
                con.execute("INSERT INTO customer_sessions(token_hash,customer_id,expires_at) VALUES(?,?,?)",
                            (hashlib.sha256(token.encode()).hexdigest(), customer["id"], expiry))
        if invalid:
            self.error(401, "Email/phone or password was not correct.")
        self.json({"ok": True, "customer": {
            "id": customer["id"], "name": customer["name"], "email": customer["email"], "phone": customer["phone"]
        }}, extra=[self.customer_cookie(token, SESSION_SECONDS)])

    def customer_profile(self):
        customer = self.customer()
        if not customer:
            self.error(401, "Sign in to send an enquiry.")
        return customer

    def save_customer_address(self):
        customer = self.customer_profile()
        data = self.body()
        label = str(data.get("label", "Home")).strip() or "Home"
        location = str(data.get("location", "")).strip()
        make_default = data.get("is_default") is True or str(data.get("is_default", "")).lower() in ("1", "true", "on", "yes")
        if len(label) > 50 or len(location) < 3 or len(location) > 300:
            self.error(400, "Enter an address label (up to 50 characters) and a location (3 to 300 characters).")
        with db() as con:
            con.execute("BEGIN IMMEDIATE")
            existing = con.execute(
                "SELECT id FROM customer_addresses WHERE customer_id=? AND location=?",
                (customer["id"], location)
            ).fetchone()
            has_addresses = con.execute(
                "SELECT 1 FROM customer_addresses WHERE customer_id=? LIMIT 1", (customer["id"],)
            ).fetchone()
            is_default = make_default or not has_addresses
            if is_default:
                con.execute("UPDATE customer_addresses SET is_default=0 WHERE customer_id=?", (customer["id"],))
            if existing:
                con.execute("UPDATE customer_addresses SET label=?,is_default=CASE WHEN ? THEN 1 ELSE is_default END WHERE id=? AND customer_id=?",
                            (label, int(is_default), existing["id"], customer["id"]))
                address_id, status = existing["id"], 200
            else:
                cur = con.execute(
                    "INSERT INTO customer_addresses(customer_id,label,location,is_default,created_at) VALUES(?,?,?,?,?)",
                    (customer["id"], label, location, int(is_default), now())
                )
                address_id, status = cur.lastrowid, 201
            row = con.execute(
                "SELECT id,label,location,is_default FROM customer_addresses WHERE id=? AND customer_id=?",
                (address_id, customer["id"])
            ).fetchone()
        self.json(dict(row), status)

    def set_default_customer_address(self, address_id):
        customer = self.customer_profile()
        with db() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT id FROM customer_addresses WHERE id=? AND customer_id=?",
                              (address_id, customer["id"])).fetchone()
            if not row:
                self.error(404, "Saved address not found.")
            con.execute("UPDATE customer_addresses SET is_default=0 WHERE customer_id=?", (customer["id"],))
            con.execute("UPDATE customer_addresses SET is_default=1 WHERE id=?", (address_id,))
        self.json({"ok": True})

    def delete_customer_address(self, address_id):
        customer = self.customer_profile()
        with db() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT is_default FROM customer_addresses WHERE id=? AND customer_id=?",
                              (address_id, customer["id"])).fetchone()
            if not row:
                self.error(404, "Saved address not found.")
            con.execute("DELETE FROM customer_addresses WHERE id=? AND customer_id=?", (address_id, customer["id"]))
            if row["is_default"]:
                next_row = con.execute("SELECT id FROM customer_addresses WHERE customer_id=? ORDER BY created_at DESC,id DESC LIMIT 1",
                                       (customer["id"],)).fetchone()
                if next_row:
                    con.execute("UPDATE customer_addresses SET is_default=1 WHERE id=?", (next_row["id"],))
        self.json({"ok": True})

    def admin_enquiry_audio(self, enquiry_id):
        with db() as con:
            row = con.execute("SELECT path,mime_type FROM enquiry_audio WHERE enquiry_id=?", (enquiry_id,)).fetchone()
        if not row or not re.fullmatch(r"[a-f0-9]{32}\.(?:webm|ogg|m4a|mp3|wav)", row["path"]):
            self.error(404, "Voice note not found.")
        path = VOICE_DIR / row["path"]
        try:
            data = path.read_bytes()
        except OSError:
            self.error(404, "Voice note file not found.")
        self.send_headers(200, row["mime_type"], [("Content-Disposition", "inline")], len(data))
        self.wfile.write(data)

    def validate_selection(self):
        data = self.body()
        items = data.get("items")
        if not isinstance(items, list) or not items or len(items) > 30:
            self.error(400, "Select at least one product.")
        quantities = {}
        for item in items:
            try:
                product_id, qty = str(item["product_id"]), int(item["quantity"])
            except (KeyError, ValueError, TypeError, AttributeError):
                self.error(400, "Check the selected products and quantities.")
            if not product_id or qty < 0 or qty > 100000:
                self.error(400, "Each selected quantity must be a whole number of zero or more.")
            quantities[product_id] = quantities.get(product_id, 0) + qty
        unavailable = []
        with db() as con:
            for product_id, qty in quantities.items():
                row = con.execute(
                    "SELECT p.id,COALESCE(i.quantity,0) AS stock FROM products p "
                    "LEFT JOIN inventory i ON i.product_id=p.id WHERE p.id=? AND p.active=1",
                    (product_id,)
                ).fetchone()
                if qty > 0 and (not row or row["stock"] < qty):
                    unavailable.append(product_id)
        self.json({"valid": not unavailable, "unavailable_product_ids": unavailable,
                   "message": "" if not unavailable else "That selection is not currently available. Reduce the quantity or remove the board."})

    def put(self, path):
        if path.startswith("/api/admin/products/"):
            self.need_admin()
            self.save_product(unquote(path.rsplit("/", 1)[-1]))
            return
        if path.startswith("/api/admin/categories/"):
            self.need_admin()
            self.save_category(int(path.rsplit("/", 1)[-1]))
            return
        if path.startswith("/api/admin/enquiries/"):
            self.need_admin()
            self.change_enquiry(unquote(path.rsplit("/", 1)[-1]))
            return
        self.error(404, "Page not found.")

    def delete(self, path):
        address_match = re.fullmatch(r"/api/customer/addresses/(\d+)", path)
        if address_match:
            self.delete_customer_address(int(address_match.group(1)))
            return
        self.need_admin()
        if path.startswith("/api/admin/products/"):
            pid = unquote(path.rsplit("/", 1)[-1])
            with db() as con:
                row = con.execute("SELECT name FROM products WHERE id=?", (pid,)).fetchone()
                if not row:
                    self.error(404, "Product not found.")
                if con.execute("SELECT 1 FROM enquiry_items WHERE product_id=? LIMIT 1", (pid,)).fetchone():
                    self.error(409, "This product is part of an enquiry. Deactivate it to keep the order history.")
                paths = images(con, pid)
                stock = con.execute("SELECT quantity FROM inventory WHERE product_id=?", (pid,)).fetchone()
                con.execute("INSERT INTO inventory_history(product_id,product_name,delta,quantity_after,reason,actor,created_at) VALUES(NULL,?,?,?,?,?,?)",
                            (row["name"], -(stock["quantity"] if stock else 0), 0, "Product deleted", "Admin", now()))
                con.execute("DELETE FROM products WHERE id=?", (pid,))
            clean_uploads(paths)
            self.json({"ok": True})
            return
        if path.startswith("/api/admin/categories/"):
            cid = int(path.rsplit("/", 1)[-1])
            with db() as con:
                row = con.execute("SELECT image FROM categories WHERE id=?", (cid,)).fetchone()
                if not row:
                    self.error(404, "Category not found.")
                con.execute("DELETE FROM categories WHERE id=?", (cid,))
            clean_uploads([row["image"]])
            self.json({"ok": True})
            return
        self.error(404, "Page not found.")

    def save_category(self, cid):
        data = self.body()
        name, description = str(data.get("name", "")).strip(), str(data.get("description", "")).strip()
        if not name or len(name) > 80 or len(description) > 800:
            self.error(400, "Enter a category name up to 80 characters and description up to 800 characters.")
        image_path = None
        if "image_data" in data:
            image_path = save_image(data["image_data"]) if data["image_data"] else ""
        try:
            with db() as con:
                old = con.execute("SELECT image FROM categories WHERE id=?", (cid,)).fetchone() if cid else None
                if cid and not old:
                    self.error(404, "Category not found.")
                if cid:
                    con.execute("UPDATE categories SET name=?,description=?,image=? WHERE id=?",
                                (name, description, image_path if image_path is not None else old["image"], cid))
                    result_id = cid
                else:
                    con.execute("INSERT INTO categories(name,description,image,created_at) VALUES(?,?,?,?)",
                                (name, description, image_path or "", now()))
                    result_id = con.execute("SELECT last_insert_rowid()").fetchone()[0]
        except sqlite3.IntegrityError:
            clean_uploads([image_path])
            self.error(409, "A category with that name already exists.")
        if cid and image_path and old["image"]:
            clean_uploads([old["image"]])
        self.json({"ok": True, "id": result_id}, 201 if cid is None else 200)

    def save_product(self, pid):
        data = self.body()
        name = str(data.get("name", "")).strip()
        if not name or len(name) > 120:
            self.error(400, "Product name is required (up to 120 characters).")
        limits = {"description": 3000, "brand": 100, "thickness": 80, "dimensions": 100, "specifications": 2000}
        vals = {k: str(data.get(k, "")).strip() for k in limits}
        if any(len(vals[k]) > limit for k, limit in limits.items()):
            self.error(400, "One of the product details is too long.")
        category = data.get("category_id") or None
        if category is not None:
            try: category = int(category)
            except (ValueError, TypeError): self.error(400, "Choose a valid category.")
        try:
            price = None if data.get("price") in (None, "") else float(data["price"])
            if price is not None and (price < 0 or price > 100000000): raise ValueError()
            stock = int(data.get("stock", 0 if pid is None else -1))
            if stock < 0 or stock > 100000000: raise ValueError()
        except (ValueError, TypeError):
            self.error(400, "Enter a valid non-negative price and whole-number stock.")
        active = int(bool(data.get("active", True)))
        featured = int(bool(data.get("featured", False)))
        photo_data = data.get("images")
        if photo_data is not None and (not isinstance(photo_data, list) or len(photo_data) > 8):
            self.error(400, "Add up to 8 product photos.")
        paths = []
        try:
            total = 0
            for photo in photo_data or []:
                raw, _ = parse_image(photo)
                total += len(raw)
                if total > 10 * 1024 * 1024: self.error(400, "Product photos must total 10 MB or less.")
                paths.append(save_image(photo))
            with db() as con:
                if category and not con.execute("SELECT id FROM categories WHERE id=?", (category,)).fetchone():
                    self.error(400, "Choose an existing category.")
                stamp = now()
                if pid:
                    old = con.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
                    if not old: self.error(404, "Product not found.")
                    inv = con.execute("SELECT quantity FROM inventory WHERE product_id=?", (pid,)).fetchone()
                    before = inv["quantity"] if inv else 0
                    con.execute("UPDATE products SET name=?,slug=?,category_id=?,description=?,brand=?,thickness=?,dimensions=?,specifications=?,price=?,active=?,featured=?,updated_at=? WHERE id=?",
                                (name, slugify(name), category, vals["description"], vals["brand"], vals["thickness"], vals["dimensions"], vals["specifications"], price, active, featured, stamp, pid))
                    con.execute("INSERT OR IGNORE INTO inventory(product_id,quantity) VALUES(?,?)", (pid, before))
                    con.execute("UPDATE inventory SET quantity=? WHERE product_id=?", (stock, pid))
                    if stock != before:
                        con.execute("INSERT INTO inventory_history(product_id,product_name,delta,quantity_after,reason,actor,created_at) VALUES(?,?,?,?,?,?,?)",
                                    (pid, name, stock-before, stock, "Manual stock update", "Admin", stamp))
                    if photo_data is not None:
                        old_paths = images(con, pid)
                        con.execute("DELETE FROM product_images WHERE product_id=?", (pid,))
                        for idx, path in enumerate(paths):
                            con.execute("INSERT INTO product_images(product_id,path,sort_order) VALUES(?,?,?)", (pid, path, idx))
                    else: old_paths = []
                    result_id = pid
                else:
                    pid = "MB-" + datetime.now().strftime("%y%m%d") + "-" + secrets.token_hex(2).upper()
                    con.execute("INSERT INTO products(id,name,slug,category_id,description,brand,thickness,dimensions,specifications,price,active,featured,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                (pid, name, slugify(name), category, vals["description"], vals["brand"], vals["thickness"], vals["dimensions"], vals["specifications"], price, active, featured, stamp, stamp))
                    con.execute("INSERT INTO inventory(product_id,quantity) VALUES(?,?)", (pid, stock))
                    con.execute("INSERT INTO inventory_history(product_id,product_name,delta,quantity_after,reason,actor,created_at) VALUES(?,?,?,?,?,?,?)",
                                (pid, name, stock, stock, "Opening stock", "Admin", stamp))
                    for idx, path in enumerate(paths):
                        con.execute("INSERT INTO product_images(product_id,path,sort_order) VALUES(?,?,?)", (pid, path, idx))
                    old_paths = []
                    result_id = pid
        except Exception:
            clean_uploads(paths)
            raise
        clean_uploads(old_paths)
        self.json({"ok": True, "id": result_id}, 201 if not self.path.rstrip("/").endswith(result_id) else 200)

    def customer_enquiry(self):
        data = self.body()
        customer = self.customer_profile()
        name, phone, email = customer["name"], customer["phone"], customer["email"]
        address_id = data.get("address_id")
        if address_id in (None, ""):
            address_id = None
        else:
            try:
                address_id = int(address_id)
            except (ValueError, TypeError):
                self.error(400, "Choose a saved address or enter a new one.")
        location = str(data.get("delivery_location", "")).strip() if address_id is None else ""
        address_label = str(data.get("address_label", "Home")).strip() or "Home"
        message, items = str(data.get("message", "")).strip(), data.get("items")
        if address_id is None and (len(location) < 3 or len(location) > 300):
            self.error(400, "Enter a delivery/project location, or write Store pickup.")
        if len(address_label) > 50:
            self.error(400, "Address labels can be up to 50 characters.")
        if len(message) > 1200 or not isinstance(items, list) or not items or len(items) > 30:
            self.error(400, "Select at least one product and add a short message if needed.")
        voice_data = data.get("voice_note") or None
        try:
            voice_duration = float(data.get("voice_duration", 0) or 0)
        except (ValueError, TypeError):
            self.error(400, "The voice recording duration is invalid.")
        if voice_data and not 0 < voice_duration <= 90:
            self.error(400, "Voice notes must be 90 seconds or shorter.")
        quantities = {}
        for item in items:
            try:
                product_id, qty = str(item["product_id"]), int(item["quantity"])
            except (KeyError, ValueError, TypeError, AttributeError):
                self.error(400, "Check the selected products and quantities.")
            if qty < 1 or qty > 100000: self.error(400, "Each quantity must be at least one.")
            quantities[product_id] = quantities.get(product_id, 0) + qty
        enquiry_id = "ENQ-" + datetime.now().strftime("%y%m%d") + "-" + secrets.token_hex(3).upper()
        voice_path = None
        try:
            with db() as con:
                con.execute("BEGIN IMMEDIATE")
                if address_id is not None:
                    address = con.execute(
                        "SELECT id,location FROM customer_addresses WHERE id=? AND customer_id=?",
                        (address_id, customer["id"])
                    ).fetchone()
                    if not address:
                        self.error(404, "Saved address not found. Please choose another address.")
                    location = address["location"]
                products = []
                for product_id, qty in quantities.items():
                    row = con.execute("SELECT p.id,p.name,p.price,c.name category_name,COALESCE(i.quantity,0) stock FROM products p LEFT JOIN categories c ON c.id=p.category_id LEFT JOIN inventory i ON i.product_id=p.id WHERE p.id=? AND p.active=1", (product_id,)).fetchone()
                    if not row or row["stock"] < qty:
                        self.error(409, "A selected board is no longer available in that quantity. Refresh and try again.")
                    products.append((row, qty))
                if address_id is None:
                    saved = con.execute(
                        "SELECT id FROM customer_addresses WHERE customer_id=? AND location=?",
                        (customer["id"], location)
                    ).fetchone()
                    if saved:
                        address_id = saved["id"]
                    else:
                        has_address = con.execute(
                            "SELECT 1 FROM customer_addresses WHERE customer_id=? LIMIT 1", (customer["id"],)
                        ).fetchone()
                        is_default = data.get("is_default") is True or not has_address
                        if is_default:
                            con.execute("UPDATE customer_addresses SET is_default=0 WHERE customer_id=?", (customer["id"],))
                        cur = con.execute(
                            "INSERT INTO customer_addresses(customer_id,label,location,is_default,created_at) VALUES(?,?,?,?,?)",
                            (customer["id"], address_label, location, int(is_default), now())
                        )
                        address_id = cur.lastrowid
                if voice_data:
                    voice_path, voice_mime = save_voice_note(voice_data)
                stamp = now()
                con.execute(
                    "INSERT INTO enquiries(id,customer_id,customer_name,customer_email,phone,delivery_location,message,status,created_at,updated_at) "
                    "VALUES(?,?,?,?,?,?,?,'Pending',?,?)",
                    (enquiry_id, customer["id"], name, email, phone, location, message, stamp, stamp)
                )
                for row, qty in products:
                    con.execute("INSERT INTO enquiry_items(enquiry_id,product_id,product_name,category_name,quantity,price) VALUES(?,?,?,?,?,?)",
                                (enquiry_id, row["id"], row["name"], row["category_name"] or "", qty, row["price"]))
                if voice_path:
                    con.execute("INSERT INTO enquiry_audio(enquiry_id,path,mime_type,duration,created_at) VALUES(?,?,?,?,?)",
                                (enquiry_id, voice_path, voice_mime, voice_duration, stamp))
        except Exception:
            if voice_path:
                (VOICE_DIR / voice_path).unlink(missing_ok=True)
            raise
        self.json({"ok": True, "id": enquiry_id}, 201)

    def change_enquiry(self, enquiry_id):
        status = str(self.body().get("status", ""))
        if status not in ("Pending", "Confirmed", "Processing", "Completed", "Cancelled"):
            self.error(400, "Choose a valid request status.")
        with db() as con:
            con.execute("BEGIN IMMEDIATE")
            order = con.execute("SELECT * FROM enquiries WHERE id=?", (enquiry_id,)).fetchone()
            if not order: self.error(404, "Enquiry not found.")
            current_status = order["status"]
            if status == current_status:
                self.json({"ok": True, "status": status})
                return
            if current_status == "Completed":
                self.error(409, "Completed enquiries can’t be changed.")
            if current_status == "Cancelled" and status != "Confirmed":
                self.error(409, "A cancelled enquiry can only be confirmed again.")
            if status == "Pending" and current_status != "Pending":
                self.error(409, "An enquiry can’t be moved back to pending.")
            if status == "Confirmed" and current_status not in ("Pending", "Cancelled"):
                self.error(409, "Only pending or cancelled enquiries can be confirmed.")
            if status == "Processing" and current_status != "Confirmed":
                self.error(409, "Confirm the enquiry before processing it.")
            if status == "Completed" and current_status != "Processing":
                self.error(409, "Move the enquiry to processing before completing it.")
            if status == "Cancelled" and current_status not in ("Pending", "Confirmed", "Processing"):
                self.error(409, "This enquiry can’t be cancelled from its current status.")
            items = con.execute("SELECT * FROM enquiry_items WHERE enquiry_id=?", (enquiry_id,)).fetchall()
            deducted, stamp = bool(order["stock_deducted"]), now()
            if status in ("Processing", "Completed") and not deducted:
                self.error(409, "Confirm the request before moving it to processing or completed.")
            if status == "Confirmed" and not deducted:
                for item in items:
                    inv = con.execute("SELECT quantity FROM inventory WHERE product_id=?", (item["product_id"],)).fetchone() if item["product_id"] else None
                    if not inv or inv["quantity"] < item["quantity"]:
                        self.error(409, "There is not enough current stock to confirm this request.")
                for item in items:
                    inv = con.execute("SELECT quantity FROM inventory WHERE product_id=?", (item["product_id"],)).fetchone()
                    after = inv["quantity"] - item["quantity"]
                    con.execute("UPDATE inventory SET quantity=? WHERE product_id=?", (after, item["product_id"]))
                    con.execute("INSERT INTO inventory_history(product_id,product_name,delta,quantity_after,reason,actor,created_at) VALUES(?,?,?,?,?,?,?)",
                                (item["product_id"], item["product_name"], -item["quantity"], after, "Enquiry " + enquiry_id + " confirmed", "Admin", stamp))
                deducted = True
            elif status == "Cancelled" and deducted:
                for item in items:
                    if item["product_id"]:
                        inv = con.execute("SELECT quantity FROM inventory WHERE product_id=?", (item["product_id"],)).fetchone()
                        if inv:
                            after = inv["quantity"] + item["quantity"]
                            con.execute("UPDATE inventory SET quantity=? WHERE product_id=?", (after, item["product_id"]))
                            con.execute("INSERT INTO inventory_history(product_id,product_name,delta,quantity_after,reason,actor,created_at) VALUES(?,?,?,?,?,?,?)",
                                        (item["product_id"], item["product_name"], item["quantity"], after, "Enquiry " + enquiry_id + " cancelled", "Admin", stamp))
                deducted = False
            con.execute("UPDATE enquiries SET status=?,stock_deducted=?,updated_at=? WHERE id=?",
                        (status, int(deducted), stamp, enquiry_id))
        self.json({"ok": True})

    def save_settings(self):
        data = self.body()
        limits = {"shop_name": 80, "about": 1200, "phone": 30, "phone2": 30, "whatsapp": 30, "address": 300, "maps_url": 500}
        with db() as con:
            for key, limit in limits.items():
                if key in data:
                    value = str(data[key]).strip()
                    if len(value) > limit: self.error(400, key.replace("_", " ").title() + " is too long.")
                    if key == "maps_url" and value and urlparse(value).scheme not in ("http", "https"):
                        self.error(400, "Use an http or https link for the map.")
                    con.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
            for key in ("theme_pine_dark", "theme_pine", "theme_gold", "theme_wood", "theme_paper", "theme_ink"):
                if key in data:
                    value = str(data[key]).strip()
                    if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
                        self.error(400, "Choose a valid six-digit hex color for the website palette.")
                    con.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
            for key in ("show_announcement", "show_hero", "show_trust", "show_feature", "show_about", "show_contact", "show_footer", "enable_animations"):
                if key in data:
                    value = data[key]
                    enabled = value is True or str(value).strip().lower() in ("1", "true", "on", "yes")
                    con.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, "1" if enabled else "0"))
            if "show_prices" in data:
                con.execute("INSERT INTO settings(key,value) VALUES('show_prices',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                            ("1" if data["show_prices"] else "0",))
        self.json({"ok": True})

    def change_password(self):
        admin = self.need_admin()
        data = self.body()
        current, new = str(data.get("current_password", "")), str(data.get("new_password", ""))
        if len(new) < 12 or len(new) > 200: self.error(400, "Use a new password that is at least 12 characters long.")
        with db() as con:
            row = con.execute("SELECT * FROM admins WHERE id=?", (admin["id"],)).fetchone()
            if not hmac.compare_digest(digest(current, row["salt"]), row["password_hash"]):
                self.error(401, "Current password was not correct.")
            salt = secrets.token_bytes(16)
            con.execute("UPDATE admins SET salt=?,password_hash=? WHERE id=?", (salt, digest(new, salt), admin["id"]))
            con.execute("DELETE FROM sessions WHERE admin_id=?", (admin["id"],))
        self.json({"ok": True}, extra=[self.cookie()])


def main():
    init_db()
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Maruti Boards is running at http://{HOST}:{PORT}")
    print("Press Ctrl+C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Maruti Boards.")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
