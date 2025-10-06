import os
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime
import json


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# Allow override for production deployments (e.g., Render persistent disk)
DB_PATH = os.environ.get('DB_PATH') or os.path.join(BASE_DIR, "data.db")
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")
SEED_PATH = os.path.join(BASE_DIR, "seed.sql")


def get_conn():
    # Enable WAL for better concurrent read/write; increase busy timeout
    conn = sqlite3.connect(DB_PATH, timeout=60.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=60000")
        conn.execute("PRAGMA synchronous=NORMAL")
    except Exception:
        pass
    return conn


def query_all(conn, sql, params=()):
    cur = conn.execute(sql, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close()
    return rows


def query_one(conn, sql, params=()):
    cur = conn.execute(sql, params)
    row = cur.fetchone()
    cur.close()
    return dict(row) if row else None


def execute(conn, sql, params=()):
    # Retry transient lock errors a few times
    attempts = 5
    delay = 0.05
    last_err = None
    for _ in range(attempts):
        try:
            cur = conn.execute(sql, params)
            conn.commit()
            lid = cur.lastrowid
            cur.close()
            return lid
        except sqlite3.OperationalError as e:
            last_err = e
            if 'database is locked' in str(e).lower():
                time.sleep(delay)
                delay *= 2
                continue
            raise
    # Final attempt or raise last encountered error
    if last_err:
        raise last_err
    return None


def executemany(conn, sql, seq_of_params):
    cur = conn.executemany(sql, seq_of_params)
    conn.commit()
    cur.close()


@contextmanager
def transaction(conn):
    cur = conn.cursor()
    try:
        yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()


def _run_sql_file(conn, path):
    with open(path, "r", encoding="utf-8") as f:
        conn.executescript(f.read())


def _is_db_empty(conn):
    row = query_one(conn, "SELECT COUNT(*) AS c FROM sqlite_master WHERE type='table'")
    if not row or row["c"] == 0:
        return True
    try:
        row2 = query_one(conn, "SELECT COUNT(*) AS c FROM customers")
        return row2 is None or row2["c"] == 0
    except Exception:
        return True


def init_db():
    first_time = not os.path.exists(DB_PATH)
    conn = get_conn()
    try:
        if first_time:
            _run_sql_file(conn, SCHEMA_PATH)
            _run_sql_file(conn, SEED_PATH)
        else:
            if _is_db_empty(conn):
                _run_sql_file(conn, SCHEMA_PATH)
                _run_sql_file(conn, SEED_PATH)
        ensure_migrations(conn)
        no_seed = os.environ.get('DISABLE_DEFAULT_SEED', '0').lower() in ('1','true','yes','on')
        if not no_seed:
            ensure_default_users(conn)
            ensure_default_gl_accounts(conn)
            ensure_default_suppliers(conn)
    finally:
        conn.close()


def ensure_migrations(conn):
    # users: add status, enabled (legacy), last_login if missing
    try:
        cols = [r["name"] for r in query_all(conn, "PRAGMA table_info(users)")]
        # Core columns: username, password
        if 'username' not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN username TEXT")
            conn.commit()
        if 'password' not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN password TEXT NOT NULL DEFAULT 'changeme'")
            conn.commit()
        # Email for OTP and contact
        if 'email' not in cols:
            try:
                conn.execute("ALTER TABLE users ADD COLUMN email TEXT")
                conn.commit()
            except Exception:
                pass
        # Ensure unique index for email if column exists
        try:
            conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_email_unique ON users(email)")
            conn.commit()
        except Exception:
            pass
        # New canonical status
        if 'status' not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN status TEXT NOT NULL DEFAULT 'Active'")
            conn.commit()
            try:
                if 'enabled' in cols:
                    conn.execute("UPDATE users SET status=CASE WHEN enabled=1 THEN 'Active' ELSE 'Disabled' END WHERE status IS NULL OR status='' ")
                    conn.commit()
            except Exception:
                pass
        # Legacy enabled for older code paths (optional)
        if 'enabled' not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1")
            conn.commit()
        if 'last_login' not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN last_login TEXT")
            conn.commit()
    except Exception:
        pass
    # finance tables (ensure exist on older DBs)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS gl_accounts (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              name TEXT UNIQUE NOT NULL,
              type TEXT NOT NULL CHECK(type IN ('Income','Expense')),
              created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS gl_entries (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              account_id INTEGER NOT NULL REFERENCES gl_accounts(id),
              amount REAL NOT NULL CHECK(amount>=0),
              entry_date TEXT NOT NULL,
              description TEXT,
              created_by INTEGER REFERENCES users(id),
              created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()
    except Exception:
        pass
    # email otps table
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS email_otps (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              email TEXT NOT NULL,
              otp_hash TEXT NOT NULL,
              salt TEXT NOT NULL,
              expires_at TEXT NOT NULL,
              used INTEGER NOT NULL DEFAULT 0,
              attempt_count INTEGER NOT NULL DEFAULT 0,
              created_at TEXT DEFAULT CURRENT_TIMESTAMP,
              sent_at TEXT
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_email_otps_email ON email_otps(email)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_email_otps_created ON email_otps(created_at)")
        conn.commit()
    except Exception:
        pass

    # inventory_items policy columns

    try:
        cols = {r["name"] for r in query_all(conn, "PRAGMA table_info(inventory_items)")}
        add_cols = []
        if 'lead_time_days' not in cols:
            add_cols.append("ALTER TABLE inventory_items ADD COLUMN lead_time_days INTEGER DEFAULT 7")
        if 'order_cost' not in cols:
            add_cols.append("ALTER TABLE inventory_items ADD COLUMN order_cost REAL DEFAULT 200.0")
        if 'holding_cost_rate' not in cols:
            add_cols.append("ALTER TABLE inventory_items ADD COLUMN holding_cost_rate REAL DEFAULT 0.20")
        if 'service_level' not in cols:
            add_cols.append("ALTER TABLE inventory_items ADD COLUMN service_level REAL DEFAULT 0.95")
        if 'demand_window_days' not in cols:
            add_cols.append("ALTER TABLE inventory_items ADD COLUMN demand_window_days INTEGER DEFAULT 90")
        for stmt in add_cols:
            try:
                conn.execute(stmt)
                conn.commit()
            except Exception:
                pass
    except Exception:
        pass
    # audit_log table (ensure minimal spec columns)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_log (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              actor_id INTEGER,
              actor_username TEXT,
              actor_role TEXT,
              action TEXT,
              entity TEXT,
              ref_id TEXT,
              details TEXT,
              ip TEXT,
              created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()
        # Add missing columns if table pre-existed with an older layout
        cols = {r["name"] for r in query_all(conn, "PRAGMA table_info(audit_log)")}
        for coldef in (
            ("actor_username", "TEXT"),
            ("actor_role", "TEXT"),
            ("entity", "TEXT"),
            ("ref_id", "TEXT"),
            ("ip", "TEXT"),
        ):
            if coldef[0] not in cols:
                try:
                    conn.execute(f"ALTER TABLE audit_log ADD COLUMN {coldef[0]} {coldef[1]}")
                    conn.commit()
                except Exception:
                    pass
    except Exception:
        pass

    # analytics tables
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS recommendations (
              sku TEXT NOT NULL,
              rec_sku TEXT NOT NULL,
              support REAL,
              lift REAL,
              count INTEGER,
              PRIMARY KEY (sku, rec_sku)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS forecast_cache (
              sku TEXT PRIMARY KEY,
              horizon_days INTEGER,
              daily_demand REAL,
              forecast_qty REAL,
              std REAL,
              generated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS customer_segments (
              customer_id INTEGER PRIMARY KEY,
              r INTEGER,
              f INTEGER,
              m REAL,
              segment TEXT,
              ltv REAL,
              updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS anomalies (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              type TEXT,
              entity TEXT,
              ref_id TEXT,
              score REAL,
              details TEXT,
              created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()
    except Exception:
        pass

    # bundles tables (custom editable bundles)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS bundles (
              key TEXT PRIMARY KEY,
              title TEXT NOT NULL,
              category TEXT NOT NULL,
              created_at TEXT DEFAULT CURRENT_TIMESTAMP,
              updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS bundle_parts (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              bundle_key TEXT NOT NULL REFERENCES bundles(key) ON DELETE CASCADE,
              kind TEXT NOT NULL CHECK(kind IN('item','bundle')),
              ref TEXT,
              name TEXT,
              qty INTEGER NOT NULL DEFAULT 1,
              position INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.commit()
    except Exception:
        pass


def log_audit(conn, actor_id, action, entity_type, entity_id=None, details=None, actor_username=None, actor_role=None, ip=None):
    try:
        payload = json.dumps(details) if isinstance(details, (dict, list)) else (details or None)
        # Backward fill: write to new columns when available
        cols = {r["name"] for r in query_all(conn, "PRAGMA table_info(audit_log)")}
        if all(k in cols for k in ("actor_username","actor_role","entity","ref_id","ip")):
            conn.execute(
                "INSERT INTO audit_log(actor_id, actor_username, actor_role, action, entity, ref_id, details, ip) VALUES(?,?,?,?,?,?,?,?)",
                (actor_id, actor_username, actor_role, action, entity_type, str(entity_id) if entity_id is not None else None, payload, ip),
            )
        else:
            conn.execute(
                "INSERT INTO audit_log(actor_id, action, entity_type, entity_id, details) VALUES(?,?,?,?,?)",
                (actor_id, action, entity_type, entity_id, payload),
            )
        conn.commit()
    except Exception:
        # Do not break main flow on audit failures
        pass


def _next_sequence(conn, prefix):
    # Find max numeric suffix for a given textual id prefix
    row = query_one(
        conn,
        """
        SELECT MAX(CAST(SUBSTR(id, LENGTH(?) + 1) AS INTEGER)) AS m
        FROM (
          SELECT order_no AS id FROM sales_orders WHERE order_no LIKE ?
          UNION ALL SELECT po_no AS id FROM purchase_orders WHERE po_no LIKE ?
          UNION ALL SELECT job_no AS id FROM tailoring_jobs WHERE job_no LIKE ?
        )
        """,
        (prefix, f"{prefix}%", f"{prefix}%", f"{prefix}%"),
    )
    m = row["m"] if row and row["m"] is not None else 0
    return int(m) + 1


def generate_order_id(conn):
    ym = datetime.utcnow().strftime("%Y%m")
    prefix = f"SO-{ym}-"
    n = _next_sequence(conn, prefix)
    return f"{prefix}{n:05d}"


def generate_po_id(conn):
    ym = datetime.utcnow().strftime("%Y%m")
    prefix = f"PO-{ym}-"
    n = _next_sequence(conn, prefix)
    return f"{prefix}{n:05d}"


def generate_job_id(conn):
    prefix = "JOB-"
    n = _next_sequence(conn, prefix)
    return f"{prefix}{n:05d}"


def generate_sku(conn, category: str = None, item_name: str = None) -> str:
    # Derive a short code from item_name (preferred) or category (first letters up to 3)
    base_src = (item_name or "").strip() or (category or "").strip()
    code = "".join([(w or "").strip()[:1] for w in base_src.split() if w])[:3].upper() or "X"
    prefix = f"SKU-{code}-"
    row = query_one(
        conn,
        "SELECT MAX(CAST(SUBSTR(sku, LENGTH(?) + 1) AS INTEGER)) AS m FROM inventory_items WHERE sku LIKE ?",
        (prefix, f"{prefix}%"),
    )
    m = row["m"] if row and row["m"] is not None else 0
    n = int(m) + 1
    return f"{prefix}{n:03d}"


def ensure_default_users(conn):
    try:
        # Ensure default three users exist (idempotent)
        rows = query_all(conn, "SELECT username FROM users") or []
        have = {r["username"] for r in rows}
        to_create = []
        defaults = [
            ("owner", "owner123", "Owner"),
            ("employee", "employee123", "Employee"),
            ("tailor", "tailor123", "Tailor"),
        ]
        for u, p, r in defaults:
            if u not in have:
                to_create.append((u, p, r))
        if to_create:
            # Insert with status if the column exists
            cols = [c["name"] for c in query_all(conn, "PRAGMA table_info(users)")]
            if 'status' in cols:
                conn.executemany("INSERT INTO users(username,password,role,status) VALUES(?,?,?,'Active')", to_create)
            else:
                conn.executemany("INSERT INTO users(username,password,role) VALUES(?,?,?)", to_create)
            conn.commit()
        # Ensure at least one Owner exists; if none, seed (owner, owner123, Owner, Active)
        cnt_owner = query_one(conn, "SELECT COUNT(*) AS c FROM users WHERE role='Owner'")
        if not cnt_owner or int(cnt_owner.get('c') or 0) == 0:
            cols = [c["name"] for c in query_all(conn, "PRAGMA table_info(users)")]
            if 'status' in cols:
                conn.execute("INSERT INTO users(username,password,role,status) VALUES(?,?,?,'Active')", ("owner", "owner123", "Owner"))
            else:
                conn.execute("INSERT INTO users(username,password,role) VALUES(?,?,?)", ("owner", "owner123", "Owner"))
            conn.commit()
    except sqlite3.OperationalError:
        try:
            _run_sql_file(conn, SCHEMA_PATH)
            cols = [c["name"] for c in query_all(conn, "PRAGMA table_info(users)")]
            if 'status' in cols:
                conn.executemany(
                    "INSERT INTO users(username,password,role,status) VALUES(?,?,?,'Active')",
                    [
                        ("owner", "owner123", "Owner"),
                        ("employee", "employee123", "Employee"),
                        ("tailor", "tailor123", "Tailor"),
                    ],
                )
            else:
                conn.executemany(
                    "INSERT INTO users(username,password,role) VALUES(?,?,?)",
                    [
                        ("owner", "owner123", "Owner"),
                        ("employee", "employee123", "Employee"),
                        ("tailor", "tailor123", "Tailor"),
                    ],
                )
            conn.commit()
        except Exception:
            pass


def ensure_default_gl_accounts(conn):
    try:
        row = query_one(conn, "SELECT COUNT(*) AS c FROM gl_accounts")
        if not row or row.get("c", 0) == 0:
            conn.executemany(
                "INSERT INTO gl_accounts(name,type) VALUES(?,?)",
                [
                    ("Sales", "Income"),
                    ("Other Income", "Income"),
                    ("Rent", "Expense"),
                    ("Supplies", "Expense"),
                    ("Refunds", "Expense"),
                ],
            )
            conn.commit()
        else:
            # Ensure essential accounts exist
            needed = {
                'Sales': 'Income',
                'Other Income': 'Income',
                'Rent': 'Expense',
                'Supplies': 'Expense',
                'Refunds': 'Expense',
            }
            have = { r['name']: r for r in query_all(conn, "SELECT name FROM gl_accounts") }
            to_add = [(n, t) for n,t in needed.items() if n not in have]
            if to_add:
                conn.executemany("INSERT INTO gl_accounts(name,type) VALUES(?,?)", to_add)
                conn.commit()
    except sqlite3.OperationalError:
        # If table missing, the schema init will create it
        pass


def ensure_default_suppliers(conn):
    try:
        row = query_one(conn, "SELECT COUNT(*) AS c FROM suppliers")
        if not row or int(row.get('c') or 0) == 0:
            conn.executemany(
                "INSERT INTO suppliers(name, contact_person, phone, email, address) VALUES(?,?,?,?,?)",
                [
                    ("Uniform Co", "Dana White", "5551230000", "dana@uniformco.com", "1 Supply Park"),
                    ("Stitch Masters", "Evan Ross", "5559870000", "evan@stitchmasters.com", "2 Tailor Lane"),
                ],
            )
            conn.commit()
    except sqlite3.OperationalError:
        pass
