"""
README (How to run)

python -m venv .venv && . .venv/bin/activate  # or .\\.venv\\Scripts\\activate on Windows
pip install flask
python app.py

Open http://localhost:5000/login
Sign in with one of:
 - owner / owner123 (Owner)
 - employee / employee123 (Employee)
 - tailor / tailor123 (Tailor)
"""

import os
import logging
import requests
import time
try:
    import resend  # Official Resend SDK
except Exception:  # pragma: no cover
    resend = None
import smtplib
import ssl
from datetime import datetime, date
import math
from flask import Flask, jsonify, render_template, request, redirect, url_for, session, Response
from werkzeug.middleware.proxy_fix import ProxyFix
import json as _json
from flask_mail import Mail, Message

from db import (
    init_db,
    get_conn,
    query_all,
    query_one,
    execute,
    executemany,
    transaction,
    generate_order_id,
    generate_po_id,
    generate_job_id,
    log_audit,
    generate_sku,
    ensure_migrations,
)


def _load_env_from_dotenv():
    try:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        env_path = os.path.join(base_dir, '.env')
        if os.path.exists(env_path):
            with open(env_path, 'r', encoding='utf-8') as f:
                for line in f:
                    s = line.strip()
                    if not s or s.startswith('#'):
                        continue
                    if '=' in s:
                        k, v = s.split('=', 1)
                        k = k.strip()
                        v = v.strip().strip('"').strip("'")
                        if k and (k not in os.environ):
                            os.environ[k] = v
    except Exception:
        # Do not fail app startup on dotenv load issues
        pass


_load_env_from_dotenv()

def _load_resend_from_keyfiles():
    """Auto-load Resend config from simple key files if env vars are unset.
    - RESEND_API_KEY from 'resend.key' (or path in RESEND_API_KEY_FILE)
    - RESEND_FROM from 'resend_from.txt' (or path in RESEND_FROM_FILE)
    These files live in the app directory (uniform-shop/) by default.
    """
    try:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        # API key
        if not os.environ.get('RESEND_API_KEY'):
            kpath = os.environ.get('RESEND_API_KEY_FILE') or os.path.join(base_dir, 'resend.key')
            if os.path.exists(kpath):
                try:
                    with open(kpath, 'r', encoding='utf-8') as f:
                        key = f.read().strip()
                        if key:
                            os.environ['RESEND_API_KEY'] = key
                except Exception:
                    pass
        # From/sender
        if not os.environ.get('RESEND_FROM'):
            fpath = os.environ.get('RESEND_FROM_FILE') or os.path.join(base_dir, 'resend_from.txt')
            if os.path.exists(fpath):
                try:
                    with open(fpath, 'r', encoding='utf-8') as f:
                        sender = f.read().strip()
                        if sender:
                            os.environ['RESEND_FROM'] = sender
                except Exception:
                    pass
    except Exception:
        # Never fail boot due to helper
        pass

_load_resend_from_keyfiles()

app = Flask(__name__, template_folder="templates", static_folder="static")
# Production-ready secret: use env var, fallback to random (per process)
app.secret_key = os.environ.get('SECRET_KEY') or os.urandom(24).hex()
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = os.environ.get('SESSION_COOKIE_SAMESITE', 'Lax')
# Default to non-secure cookies for local HTTP; enable in prod via env
app.config['SESSION_COOKIE_SECURE'] = (os.environ.get('SESSION_COOKIE_SECURE', '0').lower() in ('1','true','yes','on'))
app.config['PREFERRED_URL_SCHEME'] = os.environ.get('URL_SCHEME', 'https')
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = int(os.environ.get('STATIC_MAX_AGE', str(60*60*24*7)))

# Behind reverse proxies
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1)

# Logging
_lvl = os.environ.get('LOG_LEVEL', 'INFO').upper()
logging.basicConfig(level=getattr(logging, _lvl, logging.INFO))
logger = logging.getLogger(__name__)
# Simple build/version for cache-busting static assets in dev
app.config['APP_BUILD'] = os.environ.get('APP_BUILD') or str(int(time.time()))

@app.context_processor
def _inject_asset_ver():
    return {'asset_ver': app.config.get('APP_BUILD')}

# Email (Flask-Mail) configuration — defaults to Gmail SMTP
app.config['MAIL_SERVER'] = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
app.config['MAIL_PORT'] = int(os.environ.get('MAIL_PORT', '587'))
app.config['MAIL_USE_TLS'] = (os.environ.get('MAIL_USE_TLS', '1').lower() in ('1', 'true', 'yes'))
app.config['MAIL_USE_SSL'] = (os.environ.get('MAIL_USE_SSL', '0').lower() in ('1', 'true', 'yes'))
app.config['MAIL_USERNAME'] = os.environ.get('MAIL_USERNAME')  # your Gmail address
app.config['MAIL_PASSWORD'] = os.environ.get('MAIL_PASSWORD')  # your Gmail App Password
app.config['MAIL_DEFAULT_SENDER'] = os.environ.get('MAIL_DEFAULT_SENDER') or os.environ.get('MAIL_USERNAME')
app.config['MAIL_SUPPRESS_SEND'] = (os.environ.get('MAIL_SUPPRESS_SEND', '0').lower() in ('1','true','yes','on'))

# OTP dev mode: if true, include dev_code in responses and log code when email fails
app.config['OTP_DEV_MODE'] = (
    os.environ.get('OTP_DEV_MODE', '').lower() in ('1','true','yes','on')
)

# OTP exemptions: comma-separated usernames that should bypass OTP even if email exists
_ex = os.environ.get('OTP_EXEMPT_USERS', '')
app.config['OTP_EXEMPT_USERS'] = {u.strip().lower() for u in _ex.split(',') if u.strip()}

mail = Mail(app)


# Ensure DB ready at startup
init_db()

# Serve favicon from PNG brand asset
@app.route('/favicon.ico')
def favicon():
    return redirect(url_for('static', filename='img/logo.png'))

# ---------- Auth Helpers ----------

EXEMPT_PATHS = {"/login", "/signup", "/api/auth/login", "/api/auth/signup", "/api/otp/request", "/api/otp/verify"}
VALID_ROLES = {"Owner", "Employee", "Tailor"}


@app.before_request
def require_login():
    p = request.path
    if p.startswith("/static/") or p == "/favicon.ico":
        return
    if p in EXEMPT_PATHS:
        return
    uid = session.get("user_id")
    if uid:
        # If legacy session missing role, hydrate from DB
        if not session.get('role'):
            try:
                conn = get_conn()
                row = query_one(conn, "SELECT role, username FROM users WHERE id=?", (uid,))
                if row:
                    session['role'] = row.get('role')
                    if not session.get('username'):
                        session['username'] = row.get('username')
                else:
                    session.clear()
            except Exception:
                pass
        # If role invalid (e.g., legacy 'manager'), clear and force login
        role = session.get('role')
        if role and role not in VALID_ROLES:
            session.clear()
            if p.startswith('/api/'):
                return jsonify({"ok": False, "error": "Unauthorized"}), 401
            return redirect(url_for('login'))
        return
    # Unauthenticated
    if p.startswith("/api/"):
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    return redirect(url_for("login"))


def login_required(fn):
    # Redundant with before_request; used for clarity
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            if request.path.startswith('/api/'):
                return jsonify({"ok": False, "error": "Unauthorized"}), 401
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    wrapper.__name__ = fn.__name__
    return wrapper


def roles_required(*allowed):
    def decorator(fn):
        def wrapper(*args, **kwargs):
            role = session.get('role')
            if role == 'Owner' or (role in allowed):
                return fn(*args, **kwargs)
            # Forbidden
            if request.path.startswith('/api/'):
                return jsonify({"ok": False, "error": "forbidden"}), 403
            # Redirect to role home if possible; otherwise to login
            def role_home(r):
                if r == 'Employee':
                    return url_for('billing_page')
                if r == 'Tailor':
                    return url_for('tailoring_page')
                return url_for('dashboard')
            if role in VALID_ROLES:
                return redirect(role_home(role))
            session.clear()
            return redirect(url_for('login'))
        wrapper.__name__ = fn.__name__
        return wrapper
    return decorator


# ---------- Page Routes ----------


@app.route("/")
def index():
    return redirect(url_for("dashboard"))


@app.route("/dashboard")
@login_required
@roles_required('Owner','Employee','Tailor')
def dashboard():
    return render_template("dashboard.html", title="Dashboard", active_page="Dashboard")


@app.route("/customers")
@login_required
@roles_required('Owner')
def customers_page():
    return render_template("customers.html", title="Customers", active_page="Customers")


@app.route("/inventory")
@login_required
@roles_required('Owner','Employee')
def inventory_page():
    return render_template("inventory.html", title="Inventory", active_page="Inventory")


@app.route("/suppliers")
@login_required
@roles_required('Owner')
def suppliers_page():
    return render_template("suppliers.html", title="Suppliers", active_page="Suppliers")


@app.route("/orders")
@login_required
@roles_required('Owner','Employee')
def orders_page():
    return render_template("orders.html", title="Orders", active_page="Orders")


@app.route("/billing")
@login_required
@roles_required('Owner','Employee')
def billing_page():
    return render_template("billing.html", title="Billing", active_page="Billing")


@app.route("/tailoring")
@login_required
@roles_required('Owner','Tailor')
def tailoring_page():
    return render_template("tailoring.html", title="Tailoring", active_page="Tailoring")


@app.route("/refunds")
@login_required
@roles_required('Owner','Employee')
def refunds_page():
    return render_template("refunds.html", title="Refunds", active_page="Refunds")


@app.route("/reports")
@login_required
@roles_required('Owner')
def reports_page():
    return render_template("reports.html", title="Reports", active_page="Reports")

@app.route("/finance")
@login_required
@roles_required('Owner')
def finance_page():
    return render_template("finance.html", title="Income & Expense", active_page="Finance")


@app.get("/login")
def login():
    # If already logged in, go to dashboard
    if session.get("user_id") and session.get("role"):
        role = session.get('role')
        if role == 'Employee':
            return redirect(url_for('billing_page'))
        if role == 'Tailor':
            return redirect(url_for('tailoring_page'))
        return redirect(url_for("dashboard"))
    return render_template("login.html", title="Login", is_login=True)


@app.get("/signup")
def signup_page():
    # If already logged in, redirect
    if session.get("user_id"):
        return redirect(url_for('dashboard'))
    return render_template("signup.html", title="Sign Up", is_login=True)


@app.post("/api/auth/login")
def api_login():
    data = request.json or {}
    username = (data.get("username") or "").strip()
    password = (data.get("password") or "").strip()
    if not username or not password:
        return jsonify({"ok": False, "error": "Missing credentials"}), 400
    conn = get_conn()
    row = None
    try:
        row = query_one(
            conn,
            "SELECT id, username, email, role, status FROM users WHERE username=? AND password=?",
            (username, password),
        )
    except Exception as e:
        if 'no such column: email' in str(e):
            try:
                ensure_migrations(conn)
                row = query_one(
                    conn,
                    "SELECT id, username, email, role, status FROM users WHERE username=? AND password=?",
                    (username, password),
                )
            except Exception:
                row = query_one(
                    conn,
                    "SELECT id, username, role, status FROM users WHERE username=? AND password=?",
                    (username, password),
                )
        else:
            raise
    if not row:
        return jsonify({"ok": False, "error": "Invalid credentials"}), 401
    if (row.get('status') or 'Active') != 'Active':
        return jsonify({"ok": False, "error": "account disabled"}), 403
    # If user has email, require OTP verification unless exempted
    email = (row.get('email') or '').strip() if isinstance(row, dict) else ''
    username_l = (row.get('username') or '').strip().lower()
    otp_exempt = username_l in app.config.get('OTP_EXEMPT_USERS', set())
    if email and not otp_exempt:
        # Stash pending login in session
        session['pending_user_id'] = row['id']
        session['pending_username'] = row['username']
        session['pending_role'] = row['role']
        session['pending_email'] = email
        # Respond that OTP is required; client will trigger /api/otp/request
        return jsonify({"ok": True, "otp_required": True, "email": email})
    # No email set → bypass OTP
    session["user_id"] = row["id"]
    session["username"] = row["username"]
    session["role"] = row["role"]
    try:
        execute(conn, "UPDATE users SET last_login=CURRENT_TIMESTAMP WHERE id=?", (row["id"],))
        record_action('USER_LOGIN','User', ref_id=row["id"], details={"username": row["username"]})
    except Exception:
        pass
    return jsonify({"ok": True, "role": row["role"]})


@app.get('/healthz')
def healthz():
    try:
        c = get_conn()
        _ = query_one(c, "SELECT 1 AS ok")
        return jsonify({"ok": True}), 200
    except Exception:
        return jsonify({"ok": False}), 500


@app.errorhandler(404)
def err_404(e):
    if request.path.startswith('/api/'):
        return jsonify({"ok": False, "error": "Not found"}), 404
    return render_template('404.html'), 404


@app.errorhandler(500)
def err_500(e):
    try:
        logger.exception("Unhandled error: %s", e)
    except Exception:
        pass
    if request.path.startswith('/api/'):
        return jsonify({"ok": False, "error": "Server error"}), 500
    return render_template('500.html'), 500


@app.after_request
def add_security_headers(resp):
    resp.headers.setdefault('X-Content-Type-Options', 'nosniff')
    resp.headers.setdefault('X-Frame-Options', 'DENY')
    return resp


@app.post("/api/auth/signup")
def api_signup():
    data = request.json or {}
    username = (data.get('username') or '').strip()
    email = (data.get('email') or '').strip()
    password = (data.get('password') or '').strip()
    if not username or not password:
        return jsonify({"ok": False, "error": "username and password are required"}), 400
    if len(password) < 6:
        return jsonify({"ok": False, "error": "password must be at least 6 characters"}), 422
    conn = get_conn()
    try:
        ensure_migrations(conn)
        # Unique checks
        if query_one(conn, "SELECT id FROM users WHERE LOWER(username)=LOWER(?)", (username,)):
            return jsonify({"ok": False, "error": "username already exists"}), 409
        if email and query_one(conn, "SELECT id FROM users WHERE LOWER(email)=LOWER(?)", (email,)):
            return jsonify({"ok": False, "error": "email already exists"}), 409
        # Bootstrapping: if no Owner exists, first signup becomes Owner (Active)
        owners = query_one(conn, "SELECT COUNT(*) AS c FROM users WHERE role='Owner'")
        if not owners or int(owners.get('c') or 0) == 0:
            uid = execute(conn, "INSERT INTO users(username,email,password,role,status) VALUES(?,?,?,?,?)", (username, (email or None), password, 'Owner', 'Active'))
        else:
            # Otherwise default to Employee, Disabled until approved by Owner
            uid = execute(conn, "INSERT INTO users(username,email,password,role,status) VALUES(?,?,?,?,?)", (username, (email or None), password, 'Employee', 'Disabled'))
        try:
            log_audit(conn, None, 'USER_SIGNUP', 'User', uid, {"username": username, "email": email})
        except Exception:
            pass
        # Optional: send a welcome/notification email if configured
        if email:
            _send_email(email, 'Welcome to Sales Support', 'Your account was created and awaits approval by an Owner.')
        return jsonify({"ok": True, "pending": True, "message": "Account created. Awaiting approval."})
    except Exception:
        return jsonify({"ok": False, "error": "failed to create account"}), 500


@app.post("/api/auth/logout")
def api_logout():
    session.clear()
    return jsonify({"ok": True})


# ---------- Helpers ----------


def json_ok(data=None):
    out = {"ok": True}
    if data is not None:
        out.update(data if isinstance(data, dict) else {"data": data})
    return jsonify(out)


def json_err(msg, code=400):
    return jsonify({"ok": False, "error": msg}), code


# ---------- Dashboard API ----------
def _client_ip():
    xff = request.headers.get('X-Forwarded-For')
    if xff:
        return xff.split(',')[0].strip()
    return request.remote_addr


def record_action(action, entity, ref_id=None, details=None):
    conn = None
    try:
        conn = get_conn()
        actor_id = session.get('user_id')
        actor_username = session.get('username')
        actor_role = session.get('role')
        log_audit(conn, actor_id, action, entity, ref_id, details, actor_username=actor_username, actor_role=actor_role, ip=_client_ip())
    except Exception:
        pass
    finally:
        try:
            if conn: conn.close()
        except Exception:
            pass


# ---------- Bundles (domain model) ----------

class _KitPart:
    def expand(self, conn, bundles_by_key):
        raise NotImplementedError


class _ItemPart(_KitPart):
    def __init__(self, sku=None, name=None, qty=1):
        self.sku = (sku or '').strip() or None
        self.name = (name or '').strip() or None
        self.qty = max(1, int(qty or 1))

    def expand(self, conn, bundles_by_key):
        q = None
        params = []
        if self.sku:
            q = "SELECT id, sku, item_name FROM inventory_items WHERE LOWER(sku)=LOWER(?)"
            params = [self.sku]
        elif self.name:
            q = "SELECT id, sku, item_name FROM inventory_items WHERE LOWER(item_name)=LOWER(?)"
            params = [self.name]
        else:
            return []
        row = query_one(conn, q, tuple(params))
        if not row:
            return []
        return [{
            'item_id': row['id'],
            'sku': row.get('sku'),
            'item_name': row.get('item_name'),
            'qty': self.qty,
        }]


class _BundlePart(_KitPart):
    def __init__(self, key, qty=1):
        self.key = (key or '').strip()
        self.qty = max(1, int(qty or 1))

    def expand(self, conn, bundles_by_key):
        b = bundles_by_key.get(self.key)
        if not b:
            return []
        nested = b.expand(conn, bundles_by_key)
        # scale quantities by requested qty
        for it in nested:
            it['qty'] = int(it.get('qty') or 1) * self.qty
        return nested


class Bundle:
    def __init__(self, key, title, category, parts):
        self.key = key
        self.title = title
        self.category = category
        self.parts = parts or []

    def expand(self, conn, bundles_by_key):
        flat = []
        for part in self.parts:
            flat.extend(part.expand(conn, bundles_by_key))
        # aggregate by item_id
        agg = {}
        for it in flat:
            iid = it['item_id']
            agg.setdefault(iid, {**it, 'qty': 0})
            agg[iid]['qty'] += int(it.get('qty') or 0)
        return list(agg.values())


def _bundles_registry():
    # Define bundles with recursion and polymorphic parts
    return [
        Bundle('school-kit', 'School Kit', 'Uniform', [
            _ItemPart(name='School Shirt White', qty=1),
            _ItemPart(name='School Pants Grey', qty=1),
            _ItemPart(name='School Tie Navy', qty=1),
            _ItemPart(name='Socks (Pack)', qty=1),
        ]),
        Bundle('sports-kit', 'Sports Kit', 'Uniform', [
            _ItemPart(name='Sports Tee', qty=1),
            _ItemPart(name='Sports Shorts', qty=1),
            _ItemPart(name='Socks (Pack)', qty=1),
        ]),
        Bundle('winter-kit', 'Winter Kit', 'Uniform', [
            _BundlePart('school-kit', qty=1),
            _ItemPart(name='Blazer Navy', qty=1),
        ]),
        Bundle('books-g8', 'Grade 8 Pack', 'Books', [
            _ItemPart(name='Textbook Math G8', qty=1),
            _ItemPart(name='Textbook Science G8', qty=1),
            _ItemPart(name='Workbook English G8', qty=1),
            _ItemPart(name='Notebook (5-Pack)', qty=1),
        ]),
        Bundle('reading-pack', 'Reading Pack', 'Books', [
            _ItemPart(name='Story Book Classic', qty=1),
            _ItemPart(name='English Dictionary', qty=1),
        ]),
    ]


def _load_custom_bundles(conn):
    try:
        rows = query_all(conn, "SELECT key, title, category FROM bundles ORDER BY updated_at DESC")
    except Exception:
        rows = []
    out = []
    for r in rows:
        parts = []
        for p in query_all(conn, "SELECT kind, ref, name, qty, position FROM bundle_parts WHERE bundle_key=? ORDER BY position, id", (r['key'],)):
            kind = (p.get('kind') or '').lower()
            qty = int(p.get('qty') or 1)
            if kind == 'bundle':
                parts.append(_BundlePart(p.get('ref') or '', qty=qty))
            else:
                name = p.get('name') or None
                ref = p.get('ref') or None
                # prefer name match; fallback to sku (ref)
                parts.append(_ItemPart(sku=ref if (ref and not name) else None, name=name, qty=qty))
        out.append(Bundle(r['key'], r['title'], r['category'], parts))
    return out


def _bundle_map(conn=None):
    if conn is None:
        conn = get_conn()
    builtins = _bundles_registry()
    customs = _load_custom_bundles(conn)
    all_bundles = builtins + customs
    return {b.key: b for b in all_bundles}


def _bundle_popularity(conn, bundles):
    # Score bundles by occurrences of their items in recent orders
    try:
        # last 60 days
        rows = query_all(conn, """
          SELECT l.item_id, SUM(l.qty) AS u
          FROM sales_order_lines l
          JOIN sales_orders o ON o.id=l.order_id
          WHERE DATE(o.created_at) >= DATE('now','-60 day')
          GROUP BY l.item_id
        """)
    except Exception:
        rows = []
    usage = {int(r['item_id']): int(r.get('u') or 0) for r in rows}
    scores = {}
    bm = _bundle_map()
    for b in bundles:
        items = b.expand(get_conn(), bm)
        score = sum(usage.get(int(it['item_id']), 0) for it in items)
        scores[b.key] = score
    return scores


def _bundle_price(conn, items):
    total = 0.0
    for it in items:
        row = query_one(conn, "SELECT selling_price FROM inventory_items WHERE id=?", (it['item_id'],))
        p = float(row.get('selling_price') or 0.0) if row else 0.0
        total += p * int(it.get('qty') or 0)
    return round(total, 2)


@app.get('/api/bundles')
@login_required
@roles_required('Owner','Employee','Tailor')
def api_bundles_list():
    q = (request.args.get('q') or '').strip().lower()
    limit = int(request.args.get('limit') or 10)
    sort = (request.args.get('sort') or 'popularity').lower()
    conn = get_conn()
    bundles = list(_bundle_map(conn).values())
    if q:
        bundles = [b for b in bundles if q in (b.title or '').lower() or q in (b.category or '').lower()]
    # sorting strategy
    if sort == 'alpha':
        bundles.sort(key=lambda b: (b.category, b.title))
    else:
        scores = _bundle_popularity(conn, bundles)
        bundles.sort(key=lambda b: scores.get(b.key, 0), reverse=True)
    # shape response
    detailed = (request.args.get('detailed') in ('1','true','yes'))
    bm = _bundle_map(conn)
    out = []
    for b in bundles[:limit]:
        item_list = b.expand(conn, bm) if detailed else []
        price = _bundle_price(conn, item_list) if detailed else None
        out.append({
            'key': b.key,
            'title': b.title,
            'category': b.category,
            'items': item_list,
            'price_total': price,
        })
    return json_ok({'bundles': out})


@app.post('/api/bundles/expand')
@login_required
@roles_required('Owner','Employee','Tailor')
def api_bundle_expand():
    data = request.json or {}
    key = (data.get('key') or '').strip()
    if not key:
        return json_err('key is required', 422)
    conn = get_conn()
    bm = _bundle_map(conn)
    b = bm.get(key)
    if not b:
        return json_err('bundle not found', 404)
    items = b.expand(conn, bm)
    price = _bundle_price(conn, items)
    # sort items by name for consistency
    items_sorted = sorted(items, key=lambda it: (it.get('item_name') or '').lower())
    return json_ok({'key': key, 'title': b.title, 'items': items_sorted, 'price_total': price})


@app.get('/api/bundles/custom')
@login_required
@roles_required('Owner','Employee')
def api_bundles_custom_list():
    conn = get_conn()
    detailed = (request.args.get('detailed') in ('1','true','yes'))
    bundles = _load_custom_bundles(conn)
    out = []
    bm = _bundle_map(conn)
    for b in bundles:
        entry = {'key': b.key, 'title': b.title, 'category': b.category}
        if detailed:
            its = b.expand(conn, bm)
            entry['items'] = its
            entry['price_total'] = _bundle_price(conn, its)
        out.append(entry)
    return json_ok({'bundles': out})


@app.post('/api/bundles/custom')
@login_required
@roles_required('Owner','Employee')
def api_bundles_custom_upsert():
    data = request.json or {}
    key = (data.get('key') or '').strip()
    title = (data.get('title') or '').strip()
    category = (data.get('category') or 'Custom').strip() or 'Custom'
    parts = data.get('parts') or []
    if not key or not title:
        return json_err('key and title are required', 422)
    # avoid overriding built-ins
    if key in {b.key for b in _bundles_registry()}:
        return json_err('cannot modify built-in bundle', 409)
    conn = get_conn()
    # upsert bundle
    try:
        exists = query_one(conn, "SELECT key FROM bundles WHERE key=?", (key,))
        if exists:
            execute(conn, "UPDATE bundles SET title=?, category=?, updated_at=CURRENT_TIMESTAMP WHERE key=?", (title, category, key))
            execute(conn, "DELETE FROM bundle_parts WHERE bundle_key=?", (key,))
        else:
            execute(conn, "INSERT INTO bundles(key,title,category) VALUES(?,?,?)", (key, title, category))
        pos = 0
        for p in parts:
            kind = (p.get('kind') or '').lower()
            qty = int(p.get('qty') or 1)
            name = p.get('name')
            ref = p.get('ref') or p.get('key') or p.get('sku')
            if kind not in ('item','bundle'):
                continue
            execute(conn, "INSERT INTO bundle_parts(bundle_key,kind,ref,name,qty,position) VALUES(?,?,?,?,?,?)", (key, kind, ref, name, qty, pos))
            pos += 1
        return json_ok({'key': key})
    except Exception:
        return json_err('failed to save bundle')


@app.delete('/api/bundles/custom/<key>')
@login_required
@roles_required('Owner','Employee')
def api_bundles_custom_delete(key):
    k = (key or '').strip()
    if k in {b.key for b in _bundles_registry()}:
        return json_err('cannot delete built-in bundle', 409)
    conn = get_conn()
    execute(conn, "DELETE FROM bundle_parts WHERE bundle_key=?", (k,))
    execute(conn, "DELETE FROM bundles WHERE key=?", (k,))
    return json_ok()


# ---------- Admin Utilities ----------

@app.post('/api/admin/wipe-data')
@login_required
@roles_required('Owner')
def api_admin_wipe_data():
    # Danger: deletes most app data, leaves users intact for access
    conn = get_conn()
    tables = [
        'customers','suppliers','inventory_items','stock_movements',
        'sales_order_lines','sales_orders','purchase_order_lines','purchase_orders',
        'refunds','tailoring_jobs','gl_entries','gl_accounts','email_otps','audit_log',
        'bundle_parts','bundles'
    ]
    counts = {}
    try:
        for t in tables:
            try:
                c = query_one(conn, f'SELECT COUNT(*) AS c FROM {t}')
                counts[t] = int(c.get('c') or 0) if c else 0
                execute(conn, f'DELETE FROM {t}')
            except Exception:
                counts[t] = 'n/a'
        try:
            execute(conn, 'VACUUM')
        except Exception:
            pass
        return json_ok({'deleted': counts})
    except Exception as e:
        return json_err('failed to wipe data'), 500


# ---------- Analytics (Phase 1) ----------

def _compute_recommendations(conn):
    try:
        rows = query_all(conn, "SELECT id, order_id, item_id FROM sales_order_lines ORDER BY order_id")
        if not rows:
            return 0
        # map item_id -> sku
        items = {r['id']: r for r in query_all(conn, "SELECT id, sku FROM inventory_items")}
        # build per-order item sku sets
        from collections import defaultdict
        orders = defaultdict(list)
        for r in rows:
            iid = int(r['item_id']);
            sku = query_one(conn, "SELECT sku FROM inventory_items WHERE id=?", (iid,))
            if sku and sku.get('sku'):
                orders[int(r['order_id'])].append(sku['sku'])
        pair_counts = {}
        item_counts = {}
        total_orders = len(orders)
        for o, skus in orders.items():
            uniq = sorted(set([s for s in skus if s]))
            for s in uniq:
                item_counts[s] = item_counts.get(s, 0) + 1
            n = len(uniq)
            for i in range(n):
                for j in range(i+1, n):
                    a, b = uniq[i], uniq[j]
                    pair_counts[(a,b)] = pair_counts.get((a,b), 0) + 1
                    pair_counts[(b,a)] = pair_counts.get((b,a), 0) + 1
        # store top 5 recs per sku
        to_upsert = []
        for (a,b), cnt in pair_counts.items():
            supp = cnt / max(1, total_orders)
            lift = (cnt / max(1, item_counts.get(a,1))) / max(1e-6, (item_counts.get(b,0) / max(1,total_orders)))
            to_upsert.append((a,b, supp, lift, cnt))
        # clear then insert
        conn.execute("DELETE FROM recommendations")
        if to_upsert:
            conn.executemany("INSERT OR REPLACE INTO recommendations(sku, rec_sku, support, lift, count) VALUES(?,?,?,?,?)", to_upsert)
            conn.commit()
        return len(to_upsert)
    except Exception:
        return 0


def _compute_forecast(conn, horizon_days=30):
    try:
        # aggregate daily qty per sku over last 90 days
        rows = query_all(conn, """
            SELECT ii.sku, DATE(so.created_at) AS d, SUM(sol.qty) AS q
            FROM sales_order_lines sol
            JOIN sales_orders so ON so.id=sol.order_id
            JOIN inventory_items ii ON ii.id=sol.item_id
            WHERE DATE(so.created_at) >= DATE('now','-90 day')
            GROUP BY ii.sku, DATE(so.created_at)
        """)
        from collections import defaultdict
        per_sku = defaultdict(list)
        for r in rows:
            per_sku[r['sku']].append(int(r['q'] or 0))
        up = []
        for sku, qs in per_sku.items():
            if not qs: continue
            days = max(1, len(qs))
            total = sum(qs)
            mu = total / days
            # Poisson-ish variance approximation
            std = max(0.0, mu ** 0.5)
            forecast = mu * horizon_days
            up.append((sku, horizon_days, mu, forecast, std))
        conn.execute("DELETE FROM forecast_cache")
        if up:
            conn.executemany("INSERT OR REPLACE INTO forecast_cache(sku, horizon_days, daily_demand, forecast_qty, std) VALUES(?,?,?,?,?)", up)
            conn.commit()
        return len(up)
    except Exception:
        return 0


def _compute_segments(conn):
    try:
        # RFM per customer from sales_orders
        rows = query_all(conn, "SELECT id, customer_id, subtotal, DATE(created_at) AS d FROM sales_orders")
        from collections import defaultdict
        import datetime as _dt
        today = _dt.date.today()
        agg = defaultdict(lambda: { 'freq':0, 'monetary':0.0, 'last': None })
        for r in rows:
            cid = int(r['customer_id']) if r.get('customer_id') is not None else None
            if not cid: continue
            agg[cid]['freq'] += 1
            agg[cid]['monetary'] += float(r.get('subtotal') or 0.0)
            try:
                d = _dt.date.fromisoformat(r['d'])
            except Exception:
                d = today
            if not agg[cid]['last'] or d > agg[cid]['last']:
                agg[cid]['last'] = d
        up = []
        for cid, v in agg.items():
            r_days = (today - (v['last'] or today)).days
            f = v['freq']
            m = v['monetary']
            # naive segmentation
            if f >= 5 and r_days <= 30:
                seg = 'Champion'
            elif f >= 3 and r_days <= 90:
                seg = 'Loyal'
            elif r_days > 120:
                seg = 'At Risk'
            else:
                seg = 'Regular'
            ltv = round(m * 0.6, 2)
            up.append((cid, r_days, f, m, seg, ltv))
        conn.execute("DELETE FROM customer_segments")
        if up:
            conn.executemany("INSERT OR REPLACE INTO customer_segments(customer_id, r, f, m, segment, ltv) VALUES(?,?,?,?,?,?)", up)
            conn.commit()
        return len(up)
    except Exception:
        return 0


def compute_analytics():
    conn = get_conn()
    try:
        ensure_migrations(conn)
        n1 = _compute_recommendations(conn)
        n2 = _compute_forecast(conn, horizon_days=30)
        n3 = _compute_segments(conn)
        return { 'recs': n1, 'forecast': n2, 'segments': n3 }
    finally:
        try:
            conn.close()
        except Exception:
            pass


@app.post('/api/analytics/refresh')
@login_required
@roles_required('Owner','Employee')
def api_analytics_refresh():
    res = compute_analytics()
    return json_ok(res)


@app.get('/api/analytics/recommendations')
@login_required
@roles_required('Owner','Employee')
def api_analytics_recs():
    sku = (request.args.get('sku') or '').strip()
    if not sku:
        return json_err('sku required', 422)
    conn = get_conn()
    rows = query_all(conn, "SELECT rec_sku, support, lift, count FROM recommendations WHERE sku=? ORDER BY lift DESC, count DESC LIMIT 8", (sku,))
    # Join to item names/prices
    out = []
    for r in rows:
        it = query_one(conn, "SELECT id, item_name, selling_price, on_hand FROM inventory_items WHERE sku=?", (r['rec_sku'],))
        if it:
            out.append({
                'sku': r['rec_sku'],
                'item_id': it['id'],
                'item_name': it['item_name'],
                'price': it['selling_price'],
                'on_hand': it['on_hand'],
                'lift': r['lift'], 'support': r['support'], 'count': r['count']
            })
    return json_ok({'recs': out})


@app.get('/api/analytics/forecast')
@login_required
@roles_required('Owner','Employee')
def api_analytics_forecast():
    limit = int(request.args.get('limit') or 20)
    conn = get_conn()
    # join forecast with inventory to compute suggested
    rows = query_all(conn, """
        SELECT fc.sku, fc.daily_demand, fc.forecast_qty, fc.std, ii.id AS item_id, ii.item_name, ii.on_hand, 
               COALESCE(ii.lead_time_days,7) AS ltd
        FROM forecast_cache fc JOIN inventory_items ii ON ii.sku=fc.sku
        WHERE ii.status='Active'
    """)
    out = []
    import math
    for r in rows:
        ltd = int(r.get('ltd') or 7)
        mu = float(r.get('daily_demand') or 0.0)
        std = float(r.get('std') or 0.0)
        safety = 1.65 * std * math.sqrt(max(1, ltd))
        need = mu * ltd + safety
        suggested = max(0.0, need - float(r.get('on_hand') or 0.0))
        r['suggested'] = round(suggested, 2)
        out.append(r)
    out = sorted(out, key=lambda x: x['suggested'], reverse=True)[:limit]
    return json_ok({'items': out})


@app.get("/api/metrics")
@login_required
@roles_required('Owner','Employee','Tailor')
def api_metrics():
    conn = get_conn()
    total_skus_active = query_one(
        conn, "SELECT COUNT(*) AS c FROM inventory_items WHERE status='Active'"
    )["c"]

    low_stock = query_all(
        conn,
        """
        SELECT id, sku, item_name, on_hand, min_level
        FROM inventory_items
        WHERE status='Active' AND on_hand <= min_level
        ORDER BY on_hand ASC, item_name ASC
        LIMIT 10
        """,
    )

    low_stock_count = query_one(
        conn,
        "SELECT COUNT(*) AS c FROM inventory_items WHERE status='Active' AND on_hand <= min_level",
    )["c"]

    totals = query_one(
        conn,
        "SELECT IFNULL(SUM(on_hand*cost_price),0) AS value_cost, IFNULL(SUM(on_hand),0) AS units FROM inventory_items",
    )
    inventory_value_cost = float(totals["value_cost"]) if totals["value_cost"] is not None else 0.0
    total_units = int(totals["units"]) if totals["units"] is not None else 0

    today = date.today().isoformat()
    tailoring_in_progress = query_one(
        conn, "SELECT COUNT(*) AS c FROM tailoring_jobs WHERE status='In Progress'"
    )["c"]
    tailoring_due_today = query_one(
        conn,
        "SELECT COUNT(*) AS c FROM tailoring_jobs WHERE due_date = ? AND status != 'Delivered'",
        (today,),
    )["c"]
    tailoring_overdue = query_one(
        conn,
        "SELECT COUNT(*) AS c FROM tailoring_jobs WHERE due_date < ? AND status != 'Delivered'",
        (today,),
    )["c"]
    tailoring_delivered_today = query_one(
        conn,
        "SELECT COUNT(*) AS c FROM tailoring_jobs WHERE status='Delivered' AND DATE(updated_at)=DATE('now')",
    )["c"]

    recent_orders = query_all(
        conn,
        """
        SELECT so.order_no, c.name AS customer, so.created_at, so.subtotal
        FROM sales_orders so
        JOIN customers c ON c.id = so.customer_id
        ORDER BY so.created_at DESC
        LIMIT 10
        """,
    )

    return json_ok(
        {
            "total_skus_active": total_skus_active,
            "low_stock_count": low_stock_count,
            "inventory_value_cost": round(inventory_value_cost, 2),
            "total_units": total_units,
            "tailoring_in_progress": tailoring_in_progress,
            "tailoring_due_today": tailoring_due_today,
            "tailoring_overdue": tailoring_overdue,
            "tailoring_delivered_today": tailoring_delivered_today,
            "low_stock": low_stock,
            "recent_orders": recent_orders,
        }
    )


# ---------- Customers API ----------


@app.get("/api/customers")
@login_required
@roles_required('Owner','Employee')
def api_customers_list():
    q = (request.args.get("q") or "").strip()
    conn = get_conn()
    base = (
        "SELECT c.*, cs.segment, cs.ltv FROM customers c "
        "LEFT JOIN customer_segments cs ON cs.customer_id=c.id"
    )
    if q:
        like = f"%{q}%"
        rows = query_all(
            conn,
            base + " WHERE c.name LIKE ? OR c.email LIKE ? OR c.phone LIKE ? ORDER BY c.created_at DESC",
            (like, like, like),
        )
    else:
        rows = query_all(conn, base + " ORDER BY c.created_at DESC")
    return json_ok({"customers": rows})


@app.post("/api/customers")
@login_required
@roles_required('Owner','Employee')
def api_customers_create():
    data = request.json or {}
    name = (data.get("name") or "").strip()
    if not name:
        return json_err("Name is required")
    try:
        conn = get_conn()
        cid = execute(
            conn,
            """
            INSERT INTO customers(name, email, phone, address)
            VALUES(?,?,?,?)
            """,
            (
                name,
                (data.get("email") or None),
                (data.get("phone") or None),
                (data.get("address") or None),
            ),
        )
        return json_ok({"id": cid})
    except Exception as e:
        msg = str(e)
        if "UNIQUE constraint failed: customers.email" in msg:
            return json_err("Email already exists")
        if "UNIQUE constraint failed: customers.phone" in msg:
            return json_err("Phone already exists")
        return json_err("Failed to create customer")


@app.put("/api/customers/<int:customer_id>")
@login_required
@roles_required('Owner')
def api_customers_update(customer_id):
    data = request.json or {}
    name = (data.get("name") or "").strip()
    if not name:
        return json_err("Name is required")
    try:
        conn = get_conn()
        execute(
            conn,
            """
            UPDATE customers
            SET name=?, email=?, phone=?, address=?, updated_at=CURRENT_TIMESTAMP
            WHERE id=?
            """,
            (
                name,
                (data.get("email") or None),
                (data.get("phone") or None),
                (data.get("address") or None),
                customer_id,
            ),
        )
        return json_ok()
    except Exception as e:
        msg = str(e)
        if "UNIQUE constraint failed: customers.email" in msg:
            return json_err("Email already exists")
        if "UNIQUE constraint failed: customers.phone" in msg:
            return json_err("Phone already exists")
        return json_err("Failed to update customer")


# ---------- Suppliers API ----------


@app.get("/api/suppliers")
@login_required
@roles_required('Owner')
def api_suppliers_list():
    q = (request.args.get("q") or "").strip()
    conn = get_conn()
    if q:
        like = f"%{q}%"
        rows = query_all(
            conn,
            """
            SELECT * FROM suppliers
            WHERE name LIKE ? OR contact_person LIKE ? OR email LIKE ?
            ORDER BY created_at DESC
            """,
            (like, like, like),
        )
    else:
        rows = query_all(conn, "SELECT * FROM suppliers ORDER BY created_at DESC")
    return json_ok({"suppliers": rows})


@app.post("/api/suppliers")
@login_required
@roles_required('Owner')
def api_suppliers_create():
    data = request.json or {}
    name = (data.get("name") or "").strip()
    if not name:
        return json_err("Name is required")
    conn = get_conn()
    sid = execute(
        conn,
        """
        INSERT INTO suppliers(name, contact_person, phone, email, address)
        VALUES(?,?,?,?,?)
        """,
        (
            name,
            (data.get("contact_person") or None),
            (data.get("phone") or None),
            (data.get("email") or None),
            (data.get("address") or None),
        ),
    )
    return json_ok({"id": sid})


@app.put("/api/suppliers/<int:supplier_id>")
@login_required
@roles_required('Owner')
def api_suppliers_update(supplier_id):
    data = request.json or {}
    name = (data.get("name") or "").strip()
    if not name:
        return json_err("Name is required")
    conn = get_conn()
    execute(
        conn,
        """
        UPDATE suppliers
        SET name=?, contact_person=?, phone=?, email=?, address=?
        WHERE id=?
        """,
        (
            name,
            (data.get("contact_person") or None),
            (data.get("phone") or None),
            (data.get("email") or None),
            (data.get("address") or None),
            supplier_id,
        ),
    )
    return json_ok()


# ---------- Inventory API ----------


@app.get("/api/inventory")
@login_required
@roles_required('Owner','Employee')
def api_inventory_list():
    q = (request.args.get("q") or "").strip()
    status = (request.args.get("status") or "Active").title()
    low_stock_only = (request.args.get("low_stock") or "false").lower() == "true"

    conn = get_conn()
    sql = "SELECT * FROM inventory_items WHERE 1=1"
    params = []
    if status in ("Active", "Inactive"):
        sql += " AND status=?"
        params.append(status)
    if q:
        like = f"%{q}%"
        sql += " AND (sku LIKE ? OR item_name LIKE ? OR category LIKE ? OR use_case LIKE ? OR supplier LIKE ?)"
        params.extend([like, like, like, like, like])
    if low_stock_only:
        sql += " AND on_hand <= min_level"
    sql += " ORDER BY created_at DESC"
    rows = query_all(conn, sql, tuple(params))
    return json_ok({"items": rows})


@app.get("/api/inventory/<int:item_id>")
@login_required
@roles_required('Owner','Employee')
def api_inventory_get(item_id):
    conn = get_conn()
    row = query_one(conn, "SELECT * FROM inventory_items WHERE id=?", (item_id,))
    if not row:
        return json_err("Not found", 404)
    return json_ok({"item": row})


@app.post("/api/inventory")
@login_required
@roles_required('Owner','Employee')
def api_inventory_create():
    data = request.json or {}
    required = ["item_name", "category", "use_case"]
    for r in required:
        if not (data.get(r) or "").strip():
            return json_err(f"{r} is required")
    try:
        conn = get_conn()
        sku = (data.get("sku") or "").strip()
        if not sku:
            sku = generate_sku(conn, data.get("category"), data.get("item_name"))
        else:
            # normalize SKU formatting
            sku = sku.strip()
        iid = execute(
            conn,
            """
            INSERT INTO inventory_items
              (sku, item_name, category, use_case, supplier, size, on_hand, min_level, cost_price, selling_price, status,
               lead_time_days, order_cost, holding_cost_rate, service_level, demand_window_days)
            VALUES (?,?,?,?,?,?,?,?,?,?,?, ?,?,?,?,?)
            """,
            (
                sku,
                data.get("item_name").strip(),
                data.get("category").strip(),
                data.get("use_case").strip(),
                (data.get("supplier") or None),
                (data.get("size") or None),
                int(data.get("on_hand") or 0),
                int(data.get("min_level") or 0),
                float(data.get("cost_price") or 0.0),
                float(data.get("selling_price") or 0.0),
                (data.get("status") or "Active"),
                int(data.get("lead_time_days") or 7),
                float(data.get("order_cost") or 200.0),
                float(data.get("holding_cost_rate") or 0.20),
                float(data.get("service_level") or 0.95),
                int(data.get("demand_window_days") or 90),
            ),
        )
        return json_ok({"id": iid, "sku": sku})
    except Exception as e:
        if "UNIQUE constraint failed: inventory_items.sku" in str(e):
            return json_err("SKU already exists")
        return json_err("Failed to create item")


@app.put("/api/inventory/<int:item_id>")
@login_required
@roles_required('Owner','Employee')
def api_inventory_update(item_id):
    data = request.json or {}
    conn = get_conn()
    # Do not allow direct negative on_hand
    on_hand = int(data.get("on_hand") or 0)
    if on_hand < 0:
        return json_err("on_hand cannot be negative")
    try:
        execute(
            conn,
            """
            UPDATE inventory_items
            SET sku=?, item_name=?, category=?, use_case=?, supplier=?, size=?, on_hand=?, min_level=?, cost_price=?, selling_price=?, status=?,
                lead_time_days=?, order_cost=?, holding_cost_rate=?, service_level=?, demand_window_days=?,
                updated_at=CURRENT_TIMESTAMP
            WHERE id=?
            """,
            (
                data.get("sku").strip(),
                data.get("item_name").strip(),
                data.get("category").strip(),
                data.get("use_case").strip(),
                (data.get("supplier") or None),
                (data.get("size") or None),
                on_hand,
                int(data.get("min_level") or 0),
                float(data.get("cost_price") or 0.0),
                float(data.get("selling_price") or 0.0),
                (data.get("status") or "Active"),
                int(data.get("lead_time_days") or 7),
                float(data.get("order_cost") or 200.0),
                float(data.get("holding_cost_rate") or 0.20),
                float(data.get("service_level") or 0.95),
                int(data.get("demand_window_days") or 90),
                item_id,
            ),
        )
        return json_ok()
    except Exception as e:
        if "UNIQUE constraint failed: inventory_items.sku" in str(e):
            return json_err("SKU already exists")
        return json_err("Failed to update item")


@app.patch("/api/inventory/<int:item_id>/status")
@login_required
@roles_required('Owner','Employee')
def api_inventory_status(item_id):
    data = request.json or {}
    status = (data.get("status") or "").title()
    if status not in ("Active", "Inactive"):
        return json_err("Invalid status")
    conn = get_conn()
    execute(
        conn,
        "UPDATE inventory_items SET status=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
        (status, item_id),
    )
    return json_ok()


def _z_from_service_level(sl: float) -> float:
    # Piecewise mapping; default to 95% (1.65)
    try:
        slv = float(sl)
    except Exception:
        return 1.65
    if slv >= 0.99:
        return 2.33
    if slv >= 0.97:
        return 1.88
    if slv >= 0.95:
        return 1.65
    if slv >= 0.90:
        return 1.28
    return 1.65


@app.get('/api/inventory/optimization')
@login_required
@roles_required('Owner','Employee')
def api_inventory_optimization():
    conn = get_conn()
    window_override = request.args.get('window_days')
    try:
        window_override = int(window_override) if window_override is not None else None
        if window_override is not None and window_override <= 0:
            window_override = None
    except Exception:
        window_override = None
    items = query_all(conn, "SELECT id, sku, item_name, supplier, on_hand, cost_price, selling_price, lead_time_days, order_cost, holding_cost_rate, service_level, demand_window_days FROM inventory_items WHERE status='Active' ORDER BY sku")
    rows = []
    today = date.today()
    for it in items:
        item_id = it['id']
        window = int(it.get('demand_window_days') or 90)
        if window_override:
            window = window_override
        if window <= 0:
            window = 90
        start = (today.toordinal() - window + 1)
        # daily sums
        window_str = f"-{window}"
        drows = query_all(
            conn,
            """
            SELECT date(o.created_at) AS d, COALESCE(SUM(l.qty),0) AS u
            FROM sales_orders o
            JOIN sales_order_lines l ON l.order_id=o.id
            WHERE l.item_id=? AND date(o.created_at) BETWEEN date('now', ? || ' days') AND date('now')
            GROUP BY d
            ORDER BY d
            """,
            (item_id, window_str)
        )
        # Zero-fill missing days
        daily_map = { r['d']: int(r['u']) for r in drows }
        total_units = 0
        sumsq = 0
        from datetime import timedelta
        cur = date.fromordinal(start)
        for _ in range(window):
            key = cur.isoformat()
            q = int(daily_map.get(key, 0))
            total_units += q
            sumsq += (q*q)
            cur += timedelta(days=1)
        avg_daily = total_units / float(window)
        var_daily = max((sumsq/float(window)) - (avg_daily**2), 0.0)
        sigma_daily = math.sqrt(var_daily)
        lt = max(0, int(it.get('lead_time_days') or 0))
        z = _z_from_service_level(it.get('service_level'))
        sigma_lt = sigma_daily * math.sqrt(max(lt, 0))
        safety_stock = z * sigma_lt
        # Annualized demand for EOQ
        annual_demand = avg_daily * 365.0
        S = float(it.get('order_cost') or 0.0)
        H = float(it.get('holding_cost_rate') or 0.0) * float(it.get('cost_price') or 0.0)
        H_eff = H if H > 0 else 0.0001
        eoq = 0.0
        if annual_demand > 0 and S > 0:
            eoq = math.sqrt(2.0 * annual_demand * S / H_eff)
        rop = avg_daily * lt + safety_stock
        on_hand = int(it.get('on_hand') or 0)
        suggested = 0
        # If no sales in window, force zeros
        if total_units == 0:
            avg_daily = 0.0
            sigma_daily = 0.0
            safety_stock = 0.0
            eoq = 0.0
            rop = 0.0
            suggested = 0
        else:
            if on_hand <= rop:
                suggested = int(math.ceil(max(eoq, rop - on_hand + safety_stock)))
        rows.append({
            'item_id': item_id,
            'sku': it['sku'],
            'item_name': it['item_name'],
            'supplier': it.get('supplier'),
            'avg_daily': round(avg_daily, 3),
            'demand_daily': round(avg_daily, 3),
            'demand_annual': int(round(annual_demand)),
            'sigma_daily': round(sigma_daily, 3),
            'lead_time_days': lt,
            'Z': round(z, 2),
            'eoq': int(round(eoq)) if eoq>0 else 0,
            'EOQ': int(round(eoq)) if eoq>0 else 0,
            'safety_stock': int(round(safety_stock)) if safety_stock>0 else 0,
            'reorder_point': int(round(rop)) if rop>0 else 0,
            'rop': int(round(rop)) if rop>0 else 0,
            'on_hand': on_hand,
            'suggested': suggested,
            'suggested_order': suggested,
            'window_days': window,
            'cost_price': round(float(it.get('cost_price') or 0.0), 2),
            'order_cost': round(float(it.get('order_cost') or 0.0), 2),
            'holding_cost_rate': float(it.get('holding_cost_rate') or 0.0),
            'service_level': float(it.get('service_level') or 0.0),
            'demand_window_days': int(it.get('demand_window_days') or window),
        })
    return json_ok({'rows': rows, 'data': {'rows': rows}})


@app.get('/api/inventory/<int:item_id>/sales')
@login_required
@roles_required('Owner','Employee')
def api_inventory_item_sales(item_id):
    conn = get_conn()
    try:
        window = int(request.args.get('window_days') or 90)
    except Exception:
        window = 90
    if window <= 0:
        window = 90
    window_str = f"-{window}"
    rows = query_all(
        conn,
        """
        SELECT date(o.created_at) AS d, COALESCE(SUM(l.qty),0) AS q
        FROM sales_orders o JOIN sales_order_lines l ON l.order_id=o.id
        WHERE l.item_id=? AND date(o.created_at) BETWEEN date('now', ? || ' days') AND date('now')
        GROUP BY d
        ORDER BY d
        """,
        (item_id, window_str)
    )
    # zero fill
    from datetime import timedelta
    today = date.today()
    start = today.toordinal() - window + 1
    cur = date.fromordinal(start)
    by_date = { r['d']: int(r['q']) for r in rows }
    days = []
    total = 0
    for _ in range(window):
        key = cur.isoformat(); q = int(by_date.get(key,0)); total += q
        days.append({'date': key, 'qty': q})
        cur += timedelta(days=1)
    return json_ok({'data': {'days': days, 'total': total, 'window_days': window}})


def _update_policy_common(item_id, data):
    data = request.json or {}
    fields = {}
    def _num(name, typ, default=None):
        if name in data:
            try:
                v = typ(data.get(name))
                fields[name] = v
            except Exception:
                pass
    _num('lead_time_days', int)
    _num('order_cost', float)
    _num('holding_cost_rate', float)
    _num('service_level', float)
    _num('demand_window_days', int)
    if not fields:
        return None, ('no policy fields provided', 422)
    # Basic clamps
    if 'service_level' in fields:
        sl = fields['service_level']
        # 0.8 .. 0.999
        fields['service_level'] = min(0.999, max(0.8, sl))
    if 'holding_cost_rate' in fields:
        # (0, 1]
        hr = fields['holding_cost_rate']
        if hr <= 0:
            hr = 0.0001
        fields['holding_cost_rate'] = min(1.0, hr)
    if 'order_cost' in fields:
        fields['order_cost'] = max(0.0, fields['order_cost'])
    if 'lead_time_days' in fields:
        fields['lead_time_days'] = max(1, fields['lead_time_days'])
    if 'demand_window_days' in fields:
        fields['demand_window_days'] = max(14, min(365, fields['demand_window_days']))
    sets = ", ".join([f"{k}=?" for k in fields.keys()])
    params = list(fields.values()) + [item_id]
    conn = get_conn()
    execute(conn, f"UPDATE inventory_items SET {sets}, updated_at=CURRENT_TIMESTAMP WHERE id=?", tuple(params))
    try:
        record_action('POLICY_UPDATE','Item', ref_id=item_id, details=list(fields.keys()))
    except Exception:
        pass
    row = query_one(conn, "SELECT id, sku, item_name, supplier, lead_time_days, order_cost, holding_cost_rate, service_level, demand_window_days FROM inventory_items WHERE id=?", (item_id,))
    return row, None


@app.patch('/api/inventory/<int:item_id>/policy')
@login_required
@roles_required('Owner')
def api_inventory_update_policy(item_id):
    data = request.json or {}
    row, err = _update_policy_common(item_id, data)
    if err:
        msg, code = err
        return json_err(msg, code)
    return json_ok({'data': row})


@app.patch('/api/inventory/policy/<int:item_id>')
@login_required
@roles_required('Owner')
def api_inventory_update_policy_v2(item_id):
    data = request.json or {}
    row, err = _update_policy_common(item_id, data)
    if err:
        msg, code = err
        return json_err(msg, code)
    return json_ok({'data': row})


@app.post('/api/inventory/optimization/reorder')
@login_required
@roles_required('Owner','Employee')
def api_inventory_reorder():
    data = request.json or {}
    items = data.get('items') or []
    if not items or not isinstance(items, list):
        return json_err('items array required', 422)
    conn = get_conn()
    # Load item details
    by_supplier = {}
    for entry in items:
        try:
            iid = int(entry.get('id'))
            qty = int(entry.get('qty'))
            if qty <= 0:
                return json_err('qty must be > 0', 422)
        except Exception:
            return json_err('invalid item payload', 422)
        row = query_one(conn, "SELECT id, supplier, cost_price FROM inventory_items WHERE id=?", (iid,))
        if not row:
            return json_err(f'item {iid} not found', 404)
        unit_cost = entry.get('unit_cost')
        try:
            unit_cost = float(unit_cost) if unit_cost is not None else float(row['cost_price'] or 0)
        except Exception:
            unit_cost = float(row['cost_price'] or 0)
        supplier_name = row.get('supplier') or ''
        key = supplier_name.strip().lower()
        if key not in by_supplier:
            by_supplier[key] = { 'supplier_name': supplier_name, 'lines': [] }
        by_supplier[key]['lines'].append({ 'item_id': iid, 'qty': qty, 'unit_cost': unit_cost })
    po_nos = []
    with transaction(conn) as cur:
        for grp in by_supplier.values():
            # resolve supplier_id if exists
            sup_id = None
            if grp['supplier_name']:
                sup = query_one(conn, "SELECT id FROM suppliers WHERE name=?", (grp['supplier_name'],))
                if sup:
                    sup_id = sup['id']
            # compute total
            total = sum(float(l['qty']) * float(l['unit_cost']) for l in grp['lines'])
            po_no = generate_po_id(conn)
            cur.execute("INSERT INTO purchase_orders(po_no, supplier_id, status, total) VALUES(?,?,?,?)", (po_no, sup_id, 'Draft', float(total)))
            po_id = cur.lastrowid
            for l in grp['lines']:
                line_total = float(l['qty']) * float(l['unit_cost'])
                cur.execute("INSERT INTO purchase_order_lines(po_id, item_id, qty, unit_cost, line_total) VALUES(?,?,?,?,?)", (po_id, l['item_id'], int(l['qty']), float(l['unit_cost']), float(line_total)))
            po_nos.append(po_no)
    try:
        for po in po_nos:
            record_action('PO_DRAFT_CREATE','PO', ref_id=po)
    except Exception:
        pass
    return json_ok({'data': {'po_nos': po_nos, 'count': len(po_nos)}})


@app.post("/api/inventory/<int:item_id>/adjust")
@login_required
@roles_required('Owner','Employee')
def api_inventory_adjust(item_id):
    data = request.json or {}
    try:
        delta = int(data.get("delta"))
    except Exception:
        return json_err("delta must be an integer")
    reason = (data.get("reason") or "ADJUST").upper()
    note = data.get("note")
    conn = get_conn()
    with transaction(conn) as cur:
        row = query_one(conn, "SELECT on_hand FROM inventory_items WHERE id=?", (item_id,))
        if not row:
            return json_err("Item not found", 404)
        new_qty = int(row["on_hand"]) + delta
        if new_qty < 0:
            return json_err("Resulting stock cannot be negative")
        cur.execute("UPDATE inventory_items SET on_hand=?, updated_at=CURRENT_TIMESTAMP WHERE id=?", (new_qty, item_id))
        cur.execute(
            """
            INSERT INTO stock_movements(item_id, delta, reason, ref_id, note)
            VALUES(?,?,?,?,?)
            """,
            (item_id, delta, reason, None, note),
        )
    return json_ok({"new_on_hand": new_qty})


# ---------- Orders API (Sales + Purchase) ----------


@app.get("/api/orders/sales")
@login_required
@roles_required('Owner','Employee')
def api_sales_orders_list():
    q = (request.args.get("q") or "").strip()
    status = (request.args.get("status") or "").strip()
    conn = get_conn()
    sql = (
        "SELECT so.id, so.order_no, so.customer_id, c.name AS customer, so.created_at, so.status, so.subtotal "
        "FROM sales_orders so JOIN customers c ON c.id = so.customer_id WHERE 1=1"
    )
    params = []
    if q:
        sql += " AND (c.name LIKE ? OR so.order_no LIKE ?)"
        params.extend([f"%{q}%", f"%{q}%"])
    if status:
        sql += " AND so.status = ?"
        params.append(status)
    sql += " ORDER BY so.created_at DESC"
    rows = query_all(conn, sql, tuple(params))
    return json_ok({"orders": rows})


# removed duplicate unguarded sales order detail route; guarded version exists below

@app.post("/api/orders/sales/checkout")
@login_required
@roles_required('Owner','Employee')
def api_sales_checkout():
    data = request.json or {}
    customer_id = data.get("customer_id")
    lines = data.get("lines") or []
    if not customer_id or not lines:
        return json_err("customer_id and lines are required")
    conn = get_conn()

    # Validate items
    item_ids = [int(l["item_id"]) for l in lines]
    ph = ','.join(['?'] * len(item_ids))
    items = {row["id"]: row for row in query_all(conn, f"SELECT * FROM inventory_items WHERE id IN ({ph})", tuple(item_ids))}
    for line in lines:
        iid = int(line["item_id"])
        qty = int(line["qty"]) if line.get("qty") is not None else 0
        if iid not in items:
            return json_err("Item not found")
        if items[iid]["status"] != "Active":
            return json_err("Item must be Active for sale")
        if qty <= 0:
            return json_err("Invalid quantity")
        if qty > int(items[iid]["on_hand"]):
            return json_err("Insufficient stock for one or more items")

    order_no = generate_order_id(conn)
    subtotal = 0.0
    line_prices = {}
    for l in lines:
        iid = int(l["item_id"])
        qty = int(l["qty"])
        unit_price = float(items[iid]["selling_price"] or 0.0)
        line_prices[iid] = unit_price
        subtotal += qty * unit_price

    with transaction(conn) as cur:
        cur.execute(
            "INSERT INTO sales_orders(order_no, customer_id, status, subtotal) VALUES(?,?,?,?)",
            (order_no, customer_id, "Closed", float(subtotal)),
        )
        order_id = cur.lastrowid
        for l in lines:
            iid = int(l["item_id"])
            qty = int(l["qty"])
            unit_price = float(line_prices.get(iid, items[iid]["selling_price"] or 0.0))
            line_total = qty * unit_price
            cur.execute(
                "INSERT INTO sales_order_lines(order_id, item_id, size, qty, unit_price, line_total) VALUES(?,?,?,?,?,?)",
                (order_id, iid, items[iid]["size"], qty, unit_price, line_total),
            )
            # Decrement stock; validate again inside transaction
            cur.execute("SELECT on_hand FROM inventory_items WHERE id=?", (iid,))
            on_hand = int(cur.fetchone()[0])
            if on_hand < qty:
                raise Exception("Insufficient stock during checkout")
            cur.execute(
                "UPDATE inventory_items SET on_hand=on_hand-?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (qty, iid),
            )
            cur.execute(
                "INSERT INTO stock_movements(item_id, delta, reason, ref_id, note) VALUES(?,?,?,?,?)",
                (iid, -qty, "SO_DISPATCH", order_no, data.get("note")),
            )
    # Finance entry: record income under Sales
    try:
        acc = query_one(conn, "SELECT id FROM gl_accounts WHERE name='Sales' LIMIT 1")
        if not acc:
            aid = execute(conn, "INSERT INTO gl_accounts(name,type) VALUES(?,?)", ("Sales","Income"))
        else:
            aid = acc['id']
        execute(conn, "INSERT INTO gl_entries(account_id, amount, entry_date, description, created_by) VALUES(?,?,?,?,?)",
                (aid, float(subtotal), date.today().isoformat(), f"Sales {order_no}", session.get('user_id')))
    except Exception:
        pass
    return json_ok({"order_no": order_no, "order_id": order_id})


@app.get("/api/orders/sales/<int:order_id>")
@login_required
@roles_required('Owner','Employee')
def api_sales_order_detail_v2(order_id):
    conn = get_conn()
    order = query_one(
        conn,
        """
        SELECT so.id, so.order_no, so.customer_id, c.name AS customer, so.created_at, so.status, so.subtotal
        FROM sales_orders so JOIN customers c ON c.id = so.customer_id
        WHERE so.id=?
        """,
        (order_id,),
    )
    if not order:
        return json_err("Order not found", 404)
    lines = query_all(
        conn,
        """
        SELECT sol.id, sol.item_id, ii.sku, ii.item_name, sol.size, sol.qty, sol.unit_price, sol.line_total
        FROM sales_order_lines sol JOIN inventory_items ii ON ii.id=sol.item_id
        WHERE sol.order_id=?
        ORDER BY sol.id ASC
        """,
        (order_id,),
    )
    order["lines"] = lines
    return json_ok({"order": order})


@app.get('/receipt/<int:order_id>')
@login_required
@roles_required('Owner','Employee')
def receipt_page(order_id):
    conn = get_conn()
    order = query_one(
        conn,
        """
        SELECT so.id, so.order_no, so.customer_id, c.name AS customer, so.created_at, so.status, so.subtotal
        FROM sales_orders so JOIN customers c ON c.id = so.customer_id
        WHERE so.id=?
        """,
        (order_id,),
    )
    if not order:
        return render_template('404.html'), 404
    lines = query_all(
        conn,
        """
        SELECT ii.sku, ii.item_name, sol.qty, sol.unit_price, sol.line_total
        FROM sales_order_lines sol JOIN inventory_items ii ON ii.id=sol.item_id
        WHERE sol.order_id=? ORDER BY sol.id ASC
        """,
        (order_id,),
    )
    return render_template('receipt.html', title=f"Receipt {order.get('order_no')}", order=order, lines=lines, active_page='Billing')


@app.get("/api/orders/purchase")
@login_required
@roles_required('Owner','Employee')
def api_purchase_orders_list():
    q = (request.args.get("q") or "").strip()
    status = (request.args.get("status") or "").strip()
    conn = get_conn()
    sql = (
        "SELECT po.id, po.po_no, po.supplier_id, s.name AS supplier, po.created_at, po.status, po.total "
        "FROM purchase_orders po LEFT JOIN suppliers s ON s.id = po.supplier_id WHERE 1=1"
    )
    params = []
    if q:
        sql += " AND s.name LIKE ?"
        params.append(f"%{q}%")
    if status:
        sql += " AND po.status = ?"
        params.append(status)
    sql += " ORDER BY po.created_at DESC"
    rows = query_all(conn, sql, tuple(params))
    return json_ok({"orders": rows})


@app.post("/api/orders/purchase/receive")
@login_required
@roles_required('Owner','Employee')
def api_purchase_receive():
    data = request.json or {}
    supplier_id = data.get("supplier_id")
    lines = data.get("lines") or []
    if not lines:
        return json_err("lines are required")
    conn = get_conn()
    po_no = generate_po_id(conn)
    total = sum(int(l["qty"]) * float(l["unit_cost"]) for l in lines)
    with transaction(conn) as cur:
        cur.execute(
            "INSERT INTO purchase_orders(po_no, supplier_id, status, total) VALUES(?,?,?,?)",
            (po_no, supplier_id, "Received", float(total)),
        )
        po_id = cur.lastrowid
        for l in lines:
            iid = int(l["item_id"])
            qty = int(l["qty"])
            unit_cost = float(l["unit_cost"])
            line_total = qty * unit_cost
            cur.execute(
                "INSERT INTO purchase_order_lines(po_id, item_id, qty, unit_cost, line_total) VALUES(?,?,?,?,?)",
                (po_id, iid, qty, unit_cost, line_total),
            )
            cur.execute(
                "UPDATE inventory_items SET on_hand=on_hand+?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (qty, iid),
            )
            cur.execute(
                "INSERT INTO stock_movements(item_id, delta, reason, ref_id, note) VALUES(?,?,?,?,?)",
                (iid, qty, "PO_RECEIVE", po_no, data.get("note")),
            )
    return json_ok({"po_no": po_no})


@app.post('/api/orders/purchase/<int:po_id>/receive')
@login_required
@roles_required('Owner','Employee')
def api_purchase_receive_draft(po_id):
    conn = get_conn()
    po = query_one(conn, "SELECT id, po_no, status FROM purchase_orders WHERE id=?", (po_id,))
    if not po:
        return json_err('PO not found', 404)
    if (po.get('status') or '').title() == 'Received':
        return json_err('PO already received', 409)
    lines = query_all(conn, "SELECT item_id, qty, unit_cost FROM purchase_order_lines WHERE po_id=?", (po_id,))
    if not lines:
        return json_err('PO has no lines', 422)
    with transaction(conn) as cur:
        for l in lines:
            try:
                iid = int(l.get('item_id'))
                qty = int(l.get('qty') or 0)
            except Exception:
                qty = 0
            if qty <= 0:
                continue
            cur.execute("UPDATE inventory_items SET on_hand=on_hand+?, updated_at=CURRENT_TIMESTAMP WHERE id=?", (qty, iid))
            cur.execute(
                "INSERT INTO stock_movements(item_id, delta, reason, ref_id, note) VALUES(?,?,?,?,?)",
                (iid, qty, 'PO_RECEIVE', po['po_no'], 'Draft received')
            )
        cur.execute("UPDATE purchase_orders SET status='Received' WHERE id=?", (po_id,))
    try:
        record_action('PO_RECEIVE','PO', ref_id=po_id, details=po['po_no'])
    except Exception:
        pass
    return json_ok({'po_no': po['po_no']})


# ---------- Refunds API ----------


@app.get("/api/refunds")
@login_required
@roles_required('Owner','Employee')
def api_refunds_list():
    start = (request.args.get("from") or "").strip()
    end = (request.args.get("to") or "").strip()
    conn = get_conn()
    sql = (
        "SELECT r.id, r.order_id, r.amount, r.reason, r.created_at, so.order_no, c.name AS customer "
        "FROM refunds r JOIN sales_orders so ON so.id=r.order_id JOIN customers c ON c.id=so.customer_id WHERE 1=1"
    )
    params = []
    if start:
        sql += " AND DATE(r.created_at) >= DATE(?)"
        params.append(start)
    if end:
        sql += " AND DATE(r.created_at) <= DATE(?)"
        params.append(end)
    sql += " ORDER BY r.created_at DESC"
    rows = query_all(conn, sql, tuple(params))
    return json_ok({"refunds": rows})


@app.post("/api/refunds")
@login_required
@roles_required('Owner','Employee')
def api_refunds_create():
    data = request.json or {}
    order_id = data.get("order_id")
    lines = data.get("lines") or []
    restock = bool(data.get("restock"))
    if not order_id or not lines:
        return json_err("order_id and lines are required")
    # Validate lines exist on order and quantities are not above sold qty
    conn = get_conn()
    db_lines = query_all(
        conn,
        "SELECT item_id, qty, unit_price FROM sales_order_lines WHERE order_id=?",
        (order_id,),
    )
    if not db_lines:
        return json_err("Order has no lines or does not exist", 404)
    sold_map = { (int(r["item_id"])): {"qty": int(r["qty"]), "unit_price": float(r["unit_price"]) } for r in db_lines }
    # Normalize and validate
    norm_lines = []
    for l in lines:
        try:
            iid = int(l["item_id"]) ; qty = int(l["qty"]) ; unit_price = float(sold_map.get(iid,{}).get("unit_price", 0))
        except Exception:
            return json_err("Invalid line data")
        if iid not in sold_map:
            return json_err("Item not in order")
        if qty <= 0:
            continue
        if qty > sold_map[iid]["qty"]:
            return json_err("Refund quantity cannot exceed sold quantity")
        norm_lines.append({"item_id": iid, "qty": qty, "unit_price": unit_price})
    if not norm_lines:
        return json_err("No valid refund quantities provided")
    amount = sum(l["qty"] * l["unit_price"] for l in norm_lines)
    with transaction(conn) as cur:
        cur.execute(
            "INSERT INTO refunds(order_id, amount, reason) VALUES(?,?,?)",
            (order_id, float(amount), (data.get("reason") or None)),
        )
        refund_id = cur.lastrowid
        if restock:
            # Add stock back and record return movements
            for l in norm_lines:
                iid = int(l["item_id"])
                qty = int(l["qty"]) if l.get("qty") is not None else 0
                if qty <= 0:
                    continue
                cur.execute(
                    "UPDATE inventory_items SET on_hand=on_hand+?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (qty, iid),
                )
                cur.execute(
                    "INSERT INTO stock_movements(item_id, delta, reason, ref_id, note) VALUES(?,?,?,?,?)",
                    (iid, qty, "SO_RETURN", str(refund_id), data.get("reason")),
                )
    # Finance entry: record refund as Expense under 'Refunds'
    try:
        acc = query_one(conn, "SELECT id FROM gl_accounts WHERE name='Refunds' LIMIT 1")
        if not acc:
            aid = execute(conn, "INSERT INTO gl_accounts(name,type) VALUES(?,?)", ("Refunds","Expense"))
        else:
            aid = acc['id']
        execute(conn, "INSERT INTO gl_entries(account_id, amount, entry_date, description, created_by) VALUES(?,?,?,?,?)",
                (aid, float(amount), date.today().isoformat(), f"Refund {refund_id}", session.get('user_id')))
    except Exception:
        pass
    return json_ok({"refund_id": refund_id, "amount": round(float(amount), 2)})


# ---------- Tailoring API ----------


@app.get("/api/tailoring/jobs")
@login_required
@roles_required('Owner','Tailor')
def api_tailoring_jobs():
    status = (request.args.get("status") or "").strip()
    conn = get_conn()
    sql = (
        "SELECT t.*, c.name AS customer FROM tailoring_jobs t JOIN customers c ON c.id=t.customer_id WHERE 1=1"
    )
    params = []
    if status:
        sql += " AND t.status = ?"
        params.append(status)
    sql += " ORDER BY t.created_at DESC"
    rows = query_all(conn, sql, tuple(params))
    return json_ok({"jobs": rows})


@app.post("/api/tailoring/jobs")
@login_required
@roles_required('Owner','Tailor')
def api_tailoring_create():
    data = request.json or {}
    customer_id = data.get("customer_id")
    if not customer_id:
        return json_err("customer_id is required")
    status = data.get("status") or "Requested"
    priority = data.get("priority") or "Normal"
    job_no = generate_job_id(get_conn())
    conn = get_conn()
    jid = execute(
        conn,
        """
        INSERT INTO tailoring_jobs(job_no, customer_id, order_id, status, priority, due_date, notes)
        VALUES(?,?,?,?,?,?,?)
        """,
        (
            job_no,
            int(customer_id),
            (data.get("order_id") or None),
            status,
            priority,
            (data.get("due_date") or None),
            (data.get("notes") or None),
        ),
    )
    return json_ok({"job_no": job_no, "id": jid})


@app.patch("/api/tailoring/jobs/<int:job_id>/status")
@login_required
@roles_required('Owner','Tailor')
def api_tailoring_update_status(job_id):
    data = request.json or {}
    status = (data.get("status") or "").strip()
    if not status:
        return json_err("status is required")
    conn = get_conn()
    execute(
        conn,
        "UPDATE tailoring_jobs SET status=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
        (status, job_id),
    )
    return json_ok()


@app.get("/api/tailoring/stats")
@login_required
@roles_required('Owner','Tailor')
def api_tailoring_stats():
    conn = get_conn()
    def count(where):
        return query_one(conn, f"SELECT COUNT(*) AS c FROM tailoring_jobs WHERE {where}")["c"]

    today = date.today().isoformat()
    return json_ok(
        {
            "pending": count("status='Requested'"),
            "in_progress": count("status='In Progress'"),
            "ready": count("status='Ready'"),
            "due_today": query_one(
                conn, "SELECT COUNT(*) AS c FROM tailoring_jobs WHERE due_date = ?", (today,)
            )["c"],
        }
    )


# ---------- Reports API ----------


def _date_range_defaults():
    # last 30 days default
    today = date.today()
    # compute from 30 days ago
    from datetime import timedelta
    start = today - timedelta(days=30)
    return start.isoformat(), today.isoformat()


@app.get("/api/reports/overview")
@login_required
@roles_required('Owner')
def api_reports_overview():
    conn = get_conn()
    start = (request.args.get("from") or "").strip()
    end = (request.args.get("to") or "").strip()
    if not start or not end:
        start, end = _date_range_defaults()
    orders = query_one(
        conn,
        "SELECT COUNT(*) AS c FROM sales_orders WHERE DATE(created_at) BETWEEN DATE(?) AND DATE(?)",
        (start, end),
    )["c"]
    units = query_one(
        conn,
        """
        SELECT COALESCE(SUM(l.qty),0) AS u
        FROM sales_order_lines l JOIN sales_orders o ON o.id=l.order_id
        WHERE DATE(o.created_at) BETWEEN DATE(?) AND DATE(?)
        """,
        (start, end),
    )["u"]
    gross = query_one(
        conn,
        """
        SELECT COALESCE(SUM(l.line_total),0) AS g
        FROM sales_order_lines l JOIN sales_orders o ON o.id=l.order_id
        WHERE DATE(o.created_at) BETWEEN DATE(?) AND DATE(?)
        """,
        (start, end),
    )["g"]
    refunds = query_one(
        conn,
        "SELECT COALESCE(SUM(amount),0) AS r FROM refunds WHERE DATE(created_at) BETWEEN DATE(?) AND DATE(?)",
        (start, end),
    )["r"]
    net = float(gross) - float(refunds)
    aov = float(gross) / max(1, int(orders))
    return json_ok({
        "orders": int(orders),
        "units": int(units),
        "gross": round(float(gross),2),
        "refunds": round(float(refunds),2),
        "net": round(net,2),
        "aov": round(aov,2),
    })


@app.get("/api/reports/top-items")
@login_required
@roles_required('Owner')
def api_reports_top_items():
    conn = get_conn()
    start = (request.args.get("from") or "").strip()
    end = (request.args.get("to") or "").strip()
    limit = int(request.args.get("limit") or 5)
    if not start or not end:
        start, end = _date_range_defaults()
    rows = query_all(
        conn,
        """
        SELECT i.sku,i.item_name, SUM(l.qty) AS qty, SUM(l.line_total) AS sales
        FROM sales_order_lines l
        JOIN sales_orders o ON o.id=l.order_id
        JOIN inventory_items i ON i.id=l.item_id
        WHERE DATE(o.created_at) BETWEEN DATE(?) AND DATE(?)
        GROUP BY i.id
        ORDER BY qty DESC
        LIMIT ?
        """,
        (start, end, limit),
    )
    return json_ok({"items": rows})


@app.get("/api/reports/sales-trend")
@login_required
@roles_required('Owner')
def api_reports_trend():
    conn = get_conn()
    start = (request.args.get("from") or "").strip()
    end = (request.args.get("to") or "").strip()
    if not start or not end:
        start, end = _date_range_defaults()
    rows = query_all(
        conn,
        """
        SELECT DATE(o.created_at) AS d, COALESCE(SUM(l.line_total),0) AS total
        FROM sales_order_lines l JOIN sales_orders o ON o.id=l.order_id
        WHERE DATE(o.created_at) BETWEEN DATE(?) AND DATE(?)
        GROUP BY DATE(o.created_at)
        ORDER BY d
        """,
        (start, end),
    )
    return json_ok({"points": rows})


@app.get("/api/reports/inventory-breakdown")
@login_required
@roles_required('Owner')
def api_reports_inventory_breakdown():
    conn = get_conn()
    rows = query_all(
        conn,
        """
        SELECT category, SUM(on_hand) AS units,
               SUM(on_hand*cost_price) AS cost_value,
               SUM(on_hand*selling_price) AS retail_value
        FROM inventory_items
        GROUP BY category
        ORDER BY category
        """,
    )
    return json_ok({"rows": rows})


@app.get("/api/reports/seasonality")
@login_required
@roles_required('Owner')
def api_reports_seasonality():
    conn = get_conn()
    start = (request.args.get("from") or "").strip()
    end = (request.args.get("to") or "").strip()
    if not start or not end:
        start, end = _date_range_defaults()
    # Weekday: 0=Sunday .. 6=Saturday
    by_w = query_all(
        conn,
        """
        SELECT strftime('%w', o.created_at) AS d,
               COALESCE(SUM(l.line_total),0) AS total_sales,
               COALESCE(SUM(l.qty),0) AS units
        FROM sales_order_lines l
        JOIN sales_orders o ON o.id=l.order_id
        WHERE DATE(o.created_at) BETWEEN DATE(?) AND DATE(?)
        GROUP BY d
        ORDER BY d
        """,
        (start, end),
    )
    # Fill missing weekdays
    wk_map = {int(r['d']): {"day": int(r['d']), "total_sales": float(r['total_sales']), "units": int(r['units'])} for r in (by_w or [])}
    by_weekday = [wk_map.get(d, {"day": d, "total_sales": 0.0, "units": 0}) for d in range(0,7)]

    # Month: 01..12
    by_m = query_all(
        conn,
        """
        SELECT strftime('%m', o.created_at) AS m,
               COALESCE(SUM(l.line_total),0) AS total_sales,
               COALESCE(SUM(l.qty),0) AS units
        FROM sales_order_lines l
        JOIN sales_orders o ON o.id=l.order_id
        WHERE DATE(o.created_at) BETWEEN DATE(?) AND DATE(?)
        GROUP BY m
        ORDER BY m
        """,
        (start, end),
    )
    mo_map = {int(r['m']): {"month": int(r['m']), "total_sales": float(r['total_sales']), "units": int(r['units'])} for r in (by_m or [])}
    by_month = [mo_map.get(m, {"month": m, "total_sales": 0.0, "units": 0}) for m in range(1,13)]

    return json_ok({"by_weekday": by_weekday, "by_month": by_month})


@app.get("/api/reports/sku-profit")
@login_required
@roles_required('Owner')
def api_reports_sku_profit():
    conn = get_conn()
    start = (request.args.get("from") or "").strip()
    end = (request.args.get("to") or "").strip()
    try:
        limit = int(request.args.get("limit") or 10)
    except Exception:
        limit = 10
    if not start or not end:
        start, end = _date_range_defaults()
    rows = query_all(
        conn,
        """
        SELECT i.sku,
               i.item_name,
               SUM(l.qty) AS units,
               SUM(l.qty) * i.selling_price AS revenue,
               SUM(l.qty) * i.cost_price AS cost,
               (SUM(l.qty) * i.selling_price - SUM(l.qty) * i.cost_price) AS profit
        FROM sales_order_lines l
        JOIN sales_orders o ON o.id = l.order_id
        JOIN inventory_items i ON i.id = l.item_id
        WHERE DATE(o.created_at) BETWEEN DATE(?) AND DATE(?)
        GROUP BY i.id
        ORDER BY profit DESC
        LIMIT ?
        """,
        (start, end, limit),
    )
    # Normalize numbers
    for r in rows:
        r["units"] = int(r.get("units") or 0)
        r["revenue"] = round(float(r.get("revenue") or 0), 2)
        r["cost"] = round(float(r.get("cost") or 0), 2)
        r["profit"] = round(float(r.get("profit") or 0), 2)
    return json_ok({"rows": rows})


@app.get("/api/reports/profitability")
@login_required
@roles_required('Owner')
def api_reports_profitability():
    conn = get_conn()
    start = (request.args.get("from") or "").strip()
    end = (request.args.get("to") or "").strip()
    try:
        limit = int(request.args.get("limit") or 10)
    except Exception:
        limit = 10
    if not start or not end:
        start, end = _date_range_defaults()
    all_rows = query_all(
        conn,
        """
        SELECT i.sku,
               i.item_name,
               SUM(l.qty) AS units_sold,
               (SUM(l.qty) * i.selling_price) AS gross,
               (SUM(l.qty) * (i.selling_price - i.cost_price)) AS profit
        FROM sales_order_lines l
        JOIN sales_orders o ON o.id = l.order_id
        JOIN inventory_items i ON i.id = l.item_id
        WHERE DATE(o.created_at) BETWEEN DATE(?) AND DATE(?)
        GROUP BY i.id
        """,
        (start, end),
    )
    # Normalize, compute margin
    for r in all_rows:
        g = float(r.get('gross') or 0)
        p = float(r.get('profit') or 0)
        r['units_sold'] = int(r.get('units_sold') or 0)
        r['gross'] = round(g, 2)
        r['profit'] = round(p, 2)
        r['margin_pct'] = round((p / g * 100.0) if g else 0.0, 2)
    # Sort by profit desc for Pareto
    sorted_rows = sorted(all_rows, key=lambda x: x.get('profit') or 0, reverse=True)
    total_positive = sum(max(0.0, float(r.get('profit') or 0)) for r in sorted_rows) or 1.0
    cum = 0.0
    cum_points = []
    pareto_cut_idx = 0
    for idx, r in enumerate(sorted_rows, start=1):
        p = max(0.0, float(r.get('profit') or 0))
        cum += p
        share = cum / total_positive
        if pareto_cut_idx == 0 and share >= 0.8:
            pareto_cut_idx = idx
        r['pareto_top'] = (share <= 0.8)
        cum_points.append({"x": idx, "share": round(share, 4)})
    # Top contributors limited
    top = sorted_rows[:limit]
    # Loss leaders: negative or low margin (<= 5%)
    loss = [r for r in all_rows if (float(r.get('profit') or 0) < 0) or (float(r.get('margin_pct') or 0) <= 5.0)]
    loss = sorted(loss, key=lambda x: (float(x.get('profit') or 0)))[:limit]
    # Also expose as `rows` to match simple API shape
    return json_ok({"rows": top, "top": top, "loss_leaders": loss, "cum_points": cum_points, "pareto_cut": pareto_cut_idx})


# ---------- Finance APIs (Owner only) ----------

@app.get('/api/finance/accounts')
@login_required
@roles_required('Owner')
def api_fin_accounts():
    q = (request.args.get('q') or '').strip()
    conn = get_conn()
    if q:
        rows = query_all(conn, "SELECT * FROM gl_accounts WHERE name LIKE ? ORDER BY name", (f"%{q}%",))
    else:
        rows = query_all(conn, "SELECT * FROM gl_accounts ORDER BY name")
    return json_ok({"accounts": rows})


@app.post('/api/finance/accounts')
@login_required
@roles_required('Owner')
def api_fin_create_account():
    data = request.json or {}
    name = (data.get('name') or '').strip()
    typ = ((data.get('type') or '').strip().title())
    if not name or typ not in ('Income','Expense'):
        return json_err('Invalid account')
    try:
        conn = get_conn()
        # case-insensitive uniqueness check
        exists = query_one(conn, "SELECT id FROM gl_accounts WHERE LOWER(name)=LOWER(?)", (name,))
        if exists:
            return json_err('Account name already exists', 409)
        aid = execute(conn, "INSERT INTO gl_accounts(name,type) VALUES(?,?)", (name, typ))
        return json_ok({"id": aid})
    except Exception as e:
        if 'UNIQUE constraint failed' in str(e):
            return json_err('Account name already exists', 409)
        return json_err('Failed to create account')



@app.get('/api/finance/entries')
@login_required
@roles_required('Owner')
def api_fin_entries():
    start = (request.args.get('from') or '').strip()
    end = (request.args.get('to') or '').strip()
    acc = request.args.get('account_id')
    conn = get_conn()
    sql = (
        "SELECT e.id, e.entry_date, e.amount, e.description, a.name AS account_name, a.type, e.created_at "
        "FROM gl_entries e JOIN gl_accounts a ON a.id=e.account_id WHERE 1=1"
    )
    params = []
    if start:
        sql += " AND DATE(e.entry_date) >= DATE(?)"; params.append(start)
    if end:
        sql += " AND DATE(e.entry_date) <= DATE(?)"; params.append(end)
    if acc:
        sql += " AND e.account_id = ?"; params.append(int(acc))
    sql += " ORDER BY e.entry_date DESC, e.id DESC"
    rows = query_all(conn, sql, tuple(params))
    return json_ok({"entries": rows})


@app.post('/api/finance/entries')
@login_required
@roles_required('Owner')
def api_fin_add_entry():
    data = request.json or {}
    try:
        account_id = int(data.get('account_id'))
        amount = float(data.get('amount'))
        entry_date = (data.get('entry_date') or '').strip()
    except Exception:
        return json_err('Invalid payload')
    if amount < 0 or not entry_date:
        return json_err('Invalid amount/date')
    conn = get_conn()
    eid = execute(conn, "INSERT INTO gl_entries(account_id,amount,entry_date,description,created_by) VALUES(?,?,?,?,?)",
                  (account_id, amount, entry_date, (data.get('description') or None), session.get('user_id')))
    return json_ok({"id": eid})


@app.delete('/api/finance/entries/<int:entry_id>')
@login_required
@roles_required('Owner')
def api_fin_delete_entry(entry_id):
    conn = get_conn()
    execute(conn, "DELETE FROM gl_entries WHERE id=?", (entry_id,))
    return json_ok()


@app.get('/api/finance/summary')
@login_required
@roles_required('Owner')
def api_fin_summary():
    start = (request.args.get('from') or '').strip()
    end = (request.args.get('to') or '').strip()
    conn = get_conn()
    where = []
    params = []
    if start:
        where.append("DATE(e.entry_date) >= DATE(?)"); params.append(start)
    if end:
        where.append("DATE(e.entry_date) <= DATE(?)"); params.append(end)
    wh = (" WHERE "+" AND ".join(where)) if where else ""
    inc = query_one(conn, f"SELECT COALESCE(SUM(e.amount),0) AS t FROM gl_entries e JOIN gl_accounts a ON a.id=e.account_id{wh} AND a.type='Income'", tuple(params))
    exp = query_one(conn, f"SELECT COALESCE(SUM(e.amount),0) AS t FROM gl_entries e JOIN gl_accounts a ON a.id=e.account_id{wh} AND a.type='Expense'", tuple(params))
    by = query_all(conn, f"SELECT a.name AS account, COALESCE(SUM(e.amount),0) AS total FROM gl_entries e JOIN gl_accounts a ON a.id=e.account_id{wh} GROUP BY a.id ORDER BY total DESC", tuple(params))
    income_total = float(inc['t'] if inc else 0)
    expense_total = float(exp['t'] if exp else 0)
    return json_ok({
        'income_total': round(income_total,2),
        'expense_total': round(expense_total,2),
        'net': round(income_total - expense_total, 2),
        'by_account': by,
    })


@app.get('/api/users/export.csv')
@login_required
@roles_required('Owner')
def api_users_export_csv():
    # Reuse filters; no pagination
    q = (request.args.get("q") or "").strip()
    role = (request.args.get("role") or "All").title()
    status = (request.args.get("status") or "All").title()
    conn = get_conn()
    sql_base = "FROM users WHERE 1=1"
    params = []
    if q:
        like = f"%{q}%"; sql_base += " AND (username LIKE ? OR role LIKE ?)"; params.extend([like, like])
    if role in ("Owner","Employee","Tailor"):
        sql_base += " AND role=?"; params.append(role)
    if status in ("Active","Disabled"):
        sql_base += " AND status=?"; params.append(status)
    rows = query_all(conn, "SELECT id, username, email, role, status, last_login, created_at " + sql_base + " ORDER BY username", tuple(params))
    cols = ['id','username','email','role','status','last_login','created_at']
    def esc(v):
        s = '' if v is None else str(v)
        return '"'+ s.replace('"','""') + '"'
    data = [','.join(cols)] + [','.join(esc(r.get(c)) for c in cols) for r in rows]
    csv = '\n'.join(data)
    record_action('USER_EXPORT','User', details=f"count={len(rows)}")
    return Response(csv, mimetype='text/csv', headers={'Content-Disposition': 'attachment; filename=users.csv'})


# ---------- Users Management (Owner only) ----------


def _count_active_owners(conn, exclude_user_id=None):
    if exclude_user_id:
        row = query_one(conn, "SELECT COUNT(*) AS c FROM users WHERE role='Owner' AND status='Active' AND id!=?", (exclude_user_id,))
    else:
        row = query_one(conn, "SELECT COUNT(*) AS c FROM users WHERE role='Owner' AND status='Active'")
    return int(row["c"] if row and row.get("c") is not None else 0)


@app.route("/users")
@login_required
@roles_required('Owner')
def users_page():
    return render_template("users.html", title="Users", active_page="Users")


@app.get("/api/users")
@login_required
@roles_required('Owner')
def api_users_list():
    q = (request.args.get("q") or "").strip()
    role = (request.args.get("role") or "All").title()
    status = (request.args.get("status") or "All").title()
    try:
        page = max(1, int(request.args.get('page') or 1))
        limit = max(1, min(200, int(request.args.get('limit') or 50)))
    except Exception:
        page, limit = 1, 50
    conn = get_conn()
    try:
        ensure_migrations(conn)
    except Exception:
        pass
    # ensure email column exists on older DBs
    try:
        ensure_migrations(conn)
    except Exception:
        pass
    sql_base = "FROM users WHERE 1=1"
    params = []
    if q:
        like = f"%{q}%"
        sql_base += " AND (username LIKE ? OR role LIKE ?)"; params.extend([like, like])
    if role in ("Owner","Employee","Tailor"):
        sql_base += " AND role=?"; params.append(role)
    if status in ("Active","Disabled"):
        sql_base += " AND status=?"; params.append(status)
    total = query_one(conn, f"SELECT COUNT(*) AS c {sql_base}", tuple(params))
    total = int(total['c']) if total and total.get('c') is not None else 0
    offset = (page-1)*limit
    rows = query_all(conn, "SELECT id, username, email, role, status, last_login, created_at " + sql_base + " ORDER BY username LIMIT ? OFFSET ?", tuple(params+[limit, offset]))
    return json_ok({"users": rows, "page": page, "limit": limit, "total": total})


@app.post("/api/users")
@login_required
@roles_required('Owner')
def api_users_create():
    data = request.json or {}
    username = (data.get('username') or '').strip()
    password = (data.get('password') or '').strip()
    role = (data.get('role') or '').strip().title()
    email = (data.get('email') or '').strip()
    if not username or not password or role not in VALID_ROLES:
        return json_err('username, password, and valid role are required', 422)
    if len(password) < 6:
        return json_err('password must be at least 6 characters', 422)
    conn = get_conn()
    try:
        ensure_migrations(conn)
    except Exception:
        pass
    try:
        # case-insensitive uniqueness check
        exists = query_one(conn, "SELECT id FROM users WHERE LOWER(username)=LOWER(?)", (username,))
        if exists:
            return json_err('username already exists', 409)
        # email uniqueness if provided
        if email:
            dup = query_one(conn, "SELECT id FROM users WHERE LOWER(email)=LOWER(?)", (email,))
            if dup:
                return json_err('email already exists', 409)
        uid = execute(conn, "INSERT INTO users(username,email,password,role,status) VALUES(?,?,?,?, 'Active')", (username, email or None, password, role))
        record_action('USER_CREATE','User', ref_id=uid, details=role)
        return json_ok({"id": uid})
    except Exception as e:
        if 'UNIQUE constraint failed: users.username' in str(e):
            return json_err('username already exists', 409)
        if 'UNIQUE constraint failed: users.email' in str(e):
            return json_err('email already exists', 409)
        return json_err('failed to create user')


@app.put("/api/users/<int:user_id>")
@login_required
@roles_required('Owner')
def api_users_update(user_id):
    data = request.json or {}
    username = (data.get('username').strip() if data.get('username') is not None else None)
    email = (data.get('email').strip() if data.get('email') is not None else None)
    role = (data.get('role').strip().title() if data.get('role') is not None else None)
    if (username is None and role is None and email is None):
        return json_err('no fields to update', 422)
    conn = get_conn()
    try:
        ensure_migrations(conn)
    except Exception:
        pass
    # Check role change safety
    current = query_one(conn, "SELECT id, username, role, status FROM users WHERE id=?", (user_id,))
    if not current:
        return json_err('user not found', 404)
    if role is not None and user_id == session.get('user_id') and role != 'Owner' and current['role'] == 'Owner':
        return json_err('cannot change your own role away from Owner', 422)
    if role is not None and role not in VALID_ROLES:
        return json_err('invalid role', 422)
    if current['role'] == 'Owner' and role is not None and role != 'Owner' and (current.get('status')=='Active'):
        if _count_active_owners(conn, exclude_user_id=user_id) == 0:
            return json_err('Cannot demote the last enabled Owner', 422)
    try:
        sets = []
        params = []
        if username is not None:
            # case-insensitive uniqueness check excluding self
            exists = query_one(conn, "SELECT id FROM users WHERE LOWER(username)=LOWER(?) AND id<>?", (username, user_id))
            if exists:
                return json_err('username already exists', 409)
            sets.append("username=?"); params.append(username)
        if email is not None:
            if email:
                exists = query_one(conn, "SELECT id FROM users WHERE LOWER(email)=LOWER(?) AND id<>?", (email, user_id))
                if exists:
                    return json_err('email already exists', 409)
            sets.append("email=?"); params.append(email if email else None)
        if role is not None:
            sets.append("role=?"); params.append(role)
        if not sets:
            return json_err('no fields to update', 422)
        params.append(user_id)
        execute(conn, f"UPDATE users SET {', '.join(sets)} WHERE id=?", tuple(params))
        record_action('USER_UPDATE','User', ref_id=user_id, details='username/role change')
        return json_ok()
    except Exception as e:
        if 'UNIQUE constraint failed: users.username' in str(e):
            return json_err('username already exists', 409)
        return json_err('failed to update user')


@app.patch("/api/users/<int:user_id>/password")
@login_required
@roles_required('Owner')
def api_users_reset_password(user_id):
    data = request.json or {}
    pwd = (data.get('password') or '').strip()
    if len(pwd) < 6:
        return json_err('password must be at least 6 characters', 422)
    conn = get_conn()
    if not query_one(conn, "SELECT id FROM users WHERE id=?", (user_id,)):
        return json_err('user not found', 404)
    execute(conn, "UPDATE users SET password=? WHERE id=?", (pwd, user_id))
    record_action('USER_PASSWORD_RESET','User', ref_id=user_id)
    return json_ok()


@app.patch("/api/users/<int:user_id>/status")
@login_required
@roles_required('Owner')
def api_users_toggle_status(user_id):
    data = request.json or {}
    # Accept either explicit status or boolean enabled
    new_status = data.get('status')
    if new_status not in ('Active','Disabled'):
        enabled = data.get('enabled')
        enabled = bool(enabled) if enabled is not None else None
        if enabled is None:
            return json_err('status or enabled required')
        new_status = 'Active' if enabled else 'Disabled'
    conn = get_conn()
    user = query_one(conn, "SELECT id, role, status FROM users WHERE id=?", (user_id,))
    if not user:
        return json_err('User not found', 404)
    if user_id == session.get('user_id') and new_status != 'Active':
        return json_err('You cannot disable your own account', 422)
    if user['role'] == 'Owner' and new_status != 'Active':
        if _count_active_owners(conn, exclude_user_id=user_id) == 0:
            return json_err('Cannot disable the last enabled Owner', 422)
    execute(conn, "UPDATE users SET status=? WHERE id=?", (new_status, user_id))
    try:
        # keep legacy enabled in sync if present
        execute(conn, "UPDATE users SET enabled=CASE WHEN status='Active' THEN 1 ELSE 0 END WHERE id=?", (user_id,))
    except Exception:
        pass
    record_action('USER_STATUS','User', ref_id=user_id, details=new_status)
    return json_ok()


@app.delete("/api/users/<int:user_id>")
@login_required
@roles_required('Owner')
def api_users_delete(user_id):
    if user_id == session.get('user_id'):
        return json_err('You cannot delete your own account', 422)
    conn = get_conn()
    user = query_one(conn, "SELECT id, role, status FROM users WHERE id=?", (user_id,))
    if not user:
        return json_err('User not found', 404)
    if user['role'] == 'Owner' and (user.get('status')=='Active'):
        if _count_active_owners(conn, exclude_user_id=user_id) == 0:
            return json_err('Cannot delete the last enabled Owner', 422)
    execute(conn, "DELETE FROM users WHERE id=?", (user_id,))
    record_action('USER_DELETE','User', ref_id=user_id)
    return json_ok()


# ---------- OTP Helpers ----------
import re, hashlib, secrets, base64
from datetime import timedelta

def _hash_otp(code: str, salt: str) -> str:
    try:
        m = hashlib.sha256()
        m.update((salt + ':' + code).encode('utf-8'))
        return m.hexdigest()
    except Exception:
        return ''


def _send_email(to_addr: str, subject: str, body: str) -> bool:
    """Send OTP emails via Flask-Mail (Gmail-compatible SMTP).
    Requires MAIL_USERNAME and MAIL_PASSWORD (Gmail address + App Password).
    Optional: MAIL_SERVER, MAIL_PORT, MAIL_USE_TLS/SSL, MAIL_DEFAULT_SENDER.
    """
    try:
        # Prefer Resend HTTP API if configured (works on Vercel/serverless)
        if os.environ.get('RESEND_API_KEY'):
            if _send_via_resend(to_addr, subject, body):
                return True
        # If suppressed (dev/testing), don't actually send but treat as success
        if app.config.get('MAIL_SUPPRESS_SEND'):
            logger.info("MAIL_SUPPRESS_SEND active: to=%s subject=%s", to_addr, subject)
            return True
        if not app.config.get('MAIL_USERNAME') or not app.config.get('MAIL_PASSWORD'):
            logger.warning('Email not configured: set MAIL_USERNAME and MAIL_PASSWORD env vars')
            return False
        msg = Message(subject=subject, recipients=[to_addr], body=body)
        # Ensure sender defaults
        if not msg.sender:
            msg.sender = app.config.get('MAIL_DEFAULT_SENDER') or app.config.get('MAIL_USERNAME')
        # Log config basics to help debug
        try:
            logger.info(
                "MAIL config server=%s port=%s tls=%s ssl=%s",
                app.config.get('MAIL_SERVER'), app.config.get('MAIL_PORT'), app.config.get('MAIL_USE_TLS'), app.config.get('MAIL_USE_SSL')
            )
        except Exception:
            pass
        # Send
        try:
            mail.send(msg)
            return True
        except Exception as e:
            logger.warning("Flask-Mail send failed, attempting raw SMTP fallback: %s", e)
            # Fallback 1: TLS 587
            if _smtp_fallback(to_addr, subject, body, use_tls=True):
                return True
            # Fallback 2: SSL 465
            if _smtp_fallback(to_addr, subject, body, use_tls=False):
                return True
            return False
    except Exception as e:
        logger.exception('Mail send failed: %s', e)
        return False


def _smtp_fallback(to_addr: str, subject: str, body: str, use_tls: bool = True) -> bool:
    """Raw SMTP fallback path. Tries TLS:587 or SSL:465 using configured creds.
    Returns True on success, False otherwise.
    """
    server = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
    port = 587 if use_tls else 465
    user = os.environ.get('MAIL_USERNAME')
    pwd = os.environ.get('MAIL_PASSWORD')
    sender = os.environ.get('MAIL_DEFAULT_SENDER') or user
    timeout = float(os.environ.get('SMTP_TIMEOUT', '12'))
    if not user or not pwd or not sender:
        logger.warning("SMTP fallback missing config (user/sender)")
        return False
    try:
        if use_tls:
            logger.info("SMTP fallback: TLS %s:%s", server, port)
            with smtplib.SMTP(server, port, timeout=timeout) as s:
                s.ehlo()
                s.starttls(context=ssl.create_default_context())
                s.ehlo()
                s.login(user, pwd)
                msg = f"From: {sender}\r\nTo: {to_addr}\r\nSubject: {subject}\r\n\r\n{body}"
                s.sendmail(sender, [to_addr], msg.encode('utf-8'))
                return True
        else:
            logger.info("SMTP fallback: SSL %s:%s", server, port)
            ctx = ssl.create_default_context()
            with smtplib.SMTP_SSL(server, port, timeout=timeout, context=ctx) as s:
                s.login(user, pwd)
                msg = f"From: {sender}\r\nTo: {to_addr}\r\nSubject: {subject}\r\n\r\n{body}"
                s.sendmail(sender, [to_addr], msg.encode('utf-8'))
                return True
    except Exception as e:
        logger.warning("SMTP fallback (%s) failed: %s", 'TLS' if use_tls else 'SSL', e)
        return False


def _send_via_resend(to_addr: str, subject: str, body: str) -> bool:
    """Send an email using the Resend API (SDK preferred, HTTP fallback).
    Env: RESEND_API_KEY (required), RESEND_FROM (recommended)
    """
    api_key = os.environ.get('RESEND_API_KEY')
    sender = os.environ.get('RESEND_FROM') or os.environ.get('MAIL_DEFAULT_SENDER') or os.environ.get('MAIL_USERNAME')
    if not api_key or not sender:
        logger.warning('Resend missing API key or sender')
        return False
    # Preferred: SDK path if installed
    if resend is not None:
        try:
            # Match Resend docs style (KeyError if missing)
            resend.api_key = os.environ["RESEND_API_KEY"]
            data = {
                "from": sender,
                "to": [to_addr],
                "subject": subject,
                # Provide both HTML and text; Resend SDK supports either
                "html": f"<p>{body}</p>",
                "text": body,
            }
            resp = resend.Emails.send(data)
            # SDK returns dict-like with 'id' on success
            if isinstance(resp, dict) and resp.get('id'):
                logger.info('Resend delivered (SDK): id=%s', resp['id'])
                return True
        except Exception as e:
            logger.warning('Resend SDK failed: %s', e)
            # fallthrough to HTTP
    # HTTP fallback
    url = 'https://api.resend.com/emails'
    headers = {
        'Authorization': f'Bearer {api_key}',
        'Content-Type': 'application/json'
    }
    payload = {
        'from': sender,
        'to': [to_addr],
        'subject': subject,
        'html': f"<p>{body}</p>",
        'text': body
    }
    try:
        r = requests.post(url, json=payload, headers=headers, timeout=float(os.environ.get('RESEND_TIMEOUT', '12')))
        if 200 <= r.status_code < 300:
            logger.info('Resend delivered (HTTP): id=%s', (r.json() or {}).get('id'))
            return True
        logger.warning('Resend HTTP failed: status=%s body=%s', r.status_code, r.text)
        return False
    except Exception as e:
        logger.warning('Resend HTTP exception: %s', e)
        return False


# ---------- OTP APIs ----------
@app.post('/api/otp/request')
def api_otp_request():
    data = request.json or {}
    email = (data.get('email') or '').strip()
    if not email or ('@' not in email):
        return json_err('invalid email', 422)
    conn = get_conn()
    from datetime import datetime, timezone
    recent = query_one(conn, "SELECT created_at FROM email_otps WHERE email=? AND used=0 ORDER BY created_at DESC LIMIT 1", (email,))
    def _parse(ts):
        try:
            # created_at is stored as SQLite CURRENT_TIMESTAMP (UTC, naive). Assume UTC.
            dt = datetime.fromisoformat(ts.replace(' ', 'T'))
            return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
        except Exception:
            return None
    if recent:
        last = _parse(recent.get('created_at'))
        now_utc = datetime.now(timezone.utc)
        if last and (now_utc - last).total_seconds() < 60:
            # Be lenient: acknowledge without error to avoid UX friction
            return json_ok({'message': 'code already sent, please wait a moment'})
    cnt10 = query_one(conn, "SELECT COUNT(*) AS c FROM email_otps WHERE email=? AND created_at >= datetime('now','-10 minutes')", (email,))
    if int(cnt10.get('c') or 0) >= 3:
        # Be lenient in dev: acknowledge without creating more traffic
        return json_ok({'message': 'code already sent recently'})
    code = ''.join(secrets.choice('0123456789') for _ in range(6))
    salt = secrets.token_hex(8)
    otp_hash = _hash_otp(code, salt)
    from datetime import timedelta
    now_utc = datetime.now(timezone.utc)
    exp = (now_utc + timedelta(minutes=10)).strftime('%Y-%m-%d %H:%M:%S')
    execute(conn, "INSERT INTO email_otps(email, otp_hash, salt, expires_at, used, attempt_count, sent_at) VALUES(?,?,?,?,0,0,datetime('now'))", (email, otp_hash, salt, exp))
    body = f"Your verification code is {code}. It expires in 10 minutes."
    sent = _send_email(email, 'Your Verification Code', body)
    if not sent:
        # Dev fallback: if in dev mode or clearly running in dev, expose code in response/log
        dev_mode = bool(app.config.get('OTP_DEV_MODE')) or (app.secret_key == 'dev-change-this') or bool(app.config.get('MAIL_SUPPRESS_SEND'))
        if dev_mode:
            print(f"[DEV OTP] {email} -> {code}")
            try:
                record_action('OTP_REQUEST','OTP', details={'email': email, 'dev_mode': True})
            except Exception:
                pass
            return json_ok({'message': 'code generated (dev mode)', 'dev_code': code})
        return json_err('failed to send email', 500)
    try:
        record_action('OTP_REQUEST','OTP', details={'email': email})
    except Exception:
        pass
    # In dev mode, optionally include code for convenience
    if app.config.get('OTP_DEV_MODE') or (app.secret_key == 'dev-change-this'):
        print(f"[DEV OTP] {email} -> {code}")
        return json_ok({'message': 'code sent', 'dev_code': code})
    return json_ok({'message': 'code sent'})


@app.post('/api/otp/verify')
def api_otp_verify():
    data = request.json or {}
    email = (data.get('email') or '').strip()
    code = (data.get('code') or '').strip()
    if not email or not code:
        return json_err('email and code are required', 422)
    conn = get_conn()
    row = query_one(conn, "SELECT * FROM email_otps WHERE email=? AND used=0 AND datetime(expires_at) >= datetime('now') ORDER BY created_at DESC LIMIT 1", (email,))
    if not row:
        return json_err('no valid code found', 404)
    salt = row.get('salt') or ''
    if _hash_otp(code, salt) == (row.get('otp_hash') or ''):
        execute(conn, "UPDATE email_otps SET used=1 WHERE id=?", (row['id'],))
        # If this is part of a pending login, finalize session
        pending_id = session.get('pending_user_id')
        pending_email = (session.get('pending_email') or '').strip()
        if pending_id and (pending_email.lower() == email.lower()):
            # Load user to confirm and set session
            u = query_one(conn, "SELECT id, username, role FROM users WHERE id=?", (pending_id,))
            if u:
                session['user_id'] = u['id']
                session['username'] = u['username']
                session['role'] = u['role']
            session.pop('pending_user_id', None)
            session.pop('pending_username', None)
            session.pop('pending_role', None)
            session.pop('pending_email', None)
            try:
                record_action('USER_LOGIN','User', ref_id=u['id'] if u else None, details={'otp': True})
            except Exception:
                pass
            return json_ok({'verified': True, 'role': (u.get('role') if u else None)})
        try:
            record_action('OTP_VERIFY','OTP', details={'email': email, 'ok': True})
        except Exception:
            pass
        return json_ok({'verified': True})
    att = int(row.get('attempt_count') or 0) + 1
    execute(conn, "UPDATE email_otps SET attempt_count=? WHERE id=?", (att, row['id']))
    if att >= 5:
        execute(conn, "UPDATE email_otps SET used=1 WHERE id=?", (row['id'],))
    try:
        record_action('OTP_VERIFY','OTP', details={'email': email, 'ok': False})
    except Exception:
        pass
    return json_err('invalid code', 400)


 
@app.post('/api/mail/test')
@login_required
@roles_required('Owner')
def api_mail_test():
    data = request.json or {}
    to_addr = (data.get('to') or app.config.get('MAIL_USERNAME') or '').strip()
    if not to_addr:
        return json_err('Provide a recipient email via {to} or configure MAIL_USERNAME')
    ok = _send_email(to_addr, 'Sales Support: Test Email', 'This is a test email from Sales Support.')
    if not ok:
        return json_err('Failed to send; check .env and network')
    return json_ok({'message': 'Email sent (or suppressed)', 'to': to_addr})
@app.get('/bundles')
@login_required
@roles_required('Owner','Employee')
def bundles_page():
    return render_template('bundles.html', title='Bundles', active_page='Bundles')

# Friendly aliases to avoid 404 on trailing slash or singular path
@app.get('/bundles/')
@login_required
@roles_required('Owner','Employee')
def bundles_page_slash():
    return render_template('bundles.html', title='Bundles', active_page='Bundles')

@app.get('/bundle')
@login_required
@roles_required('Owner','Employee')
def bundle_alias():
    return render_template('bundles.html', title='Bundles', active_page='Bundles')

# Case-insensitive aliases
@app.get('/Bundles')
@login_required
@roles_required('Owner','Employee')
def Bundles_cap():
    return render_template('bundles.html', title='Bundles', active_page='Bundles')

@app.get('/Bundles/')
@login_required
@roles_required('Owner','Employee')
def Bundles_cap_slash():
    return render_template('bundles.html', title='Bundles', active_page='Bundles')

# Support deployments served under a '/uniform-shop' prefix
@app.get('/uniform-shop/bundles')
@login_required
@roles_required('Owner','Employee')
def bundles_prefixed():
    return render_template('bundles.html', title='Bundles', active_page='Bundles')

@app.get('/uniform-shop/bundles/')
@login_required
@roles_required('Owner','Employee')
def bundles_prefixed_slash():
    return render_template('bundles.html', title='Bundles', active_page='Bundles')

# Bundles Editor pages (full-page editor; integrated UI)
@app.get('/bundles/new')
@login_required
@roles_required('Owner','Employee')
def bundles_new_page():
    return render_template('bundle_edit.html', title='New Bundle', active_page='Bundles')

@app.get('/bundles/edit/<key>')
@login_required
@roles_required('Owner','Employee')
def bundles_edit_page(key):
    # Render editor; client JS will load bundle details by key
    return render_template('bundle_edit.html', title='Edit Bundle', active_page='Bundles')

# --- Debug helper: list registered routes (Owner only) ---
@app.get('/debug/routes')
@login_required
@roles_required('Owner')
def debug_routes():
    try:
        rules = []
        for r in app.url_map.iter_rules():
            rules.append({
                'rule': str(r),
                'methods': sorted(m for m in r.methods if m not in ('HEAD','OPTIONS')),
                'endpoint': r.endpoint,
            })
        rules.sort(key=lambda x: x['rule'])
        return json_ok({'routes': rules})
    except Exception as e:
        return json_err(f'debug error: {e}')

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    debug = (os.environ.get('FLASK_DEBUG') == '1')
    app.run(host="0.0.0.0", port=port, debug=debug)
