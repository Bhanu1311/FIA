# Sales Support — Documentation

Sales Support is a small-footprint, production-lean retail dashboard built with Flask + SQLite and vanilla HTML/CSS/JS. It powers inventory, cash billing, orders, customers, suppliers, tailoring workflows, refunds, owner reports, and an Owner-only Income & Expense module. The app is RBAC-protected with three roles: Owner, Employee, Tailor.

## Quick Start

- Python 3 required
- macOS/Linux
  - `cd uniform-shop`
  - `python -m venv .venv && source .venv/bin/activate`
  - `pip install -r ../requirements.txt`  # includes Flask, Flask-Mail, requests, resend
  - `python app.py`
- Windows (PowerShell)
  - `cd uniform-shop`
  - `python -m venv .venv`
  - `. .\\.venv\\Scripts\\Activate.ps1`
  - `pip install -r ..\\requirements.txt`
  - `python app.py`
- Open `http://localhost:5000/login`
- Default users (auto‑ensured on startup):
  - Owner: `owner / owner123`
  - Employee: `employee / employee123`
- Tailor: `tailor / tailor123`

## Email OTP (Gmail via Flask-Mail)

The login flow supports optional email OTP when a user has an email set. Emails are sent via Flask-Mail configured for Gmail SMTP. Use a Gmail App Password (recommended) — not your regular password.

Environment variables (examples for Gmail):

- `MAIL_SERVER=smtp.gmail.com`
- `MAIL_PORT=587`
- `MAIL_USE_TLS=1`
- `MAIL_USERNAME=your_gmail_address@gmail.com`
- `MAIL_PASSWORD=your_16_char_app_password`
- `MAIL_DEFAULT_SENDER=your_gmail_address@gmail.com` (optional)

Create an App Password in Google Account:
- Enable 2‑Step Verification on your Google account
- Security → App passwords → Select app “Mail”, device “Other”, generate
- Use the generated 16‑character password for `MAIL_PASSWORD`

Windows (PowerShell) example:

```
$env:MAIL_SERVER='smtp.gmail.com'
$env:MAIL_PORT='587'
$env:MAIL_USE_TLS='1'
$env:MAIL_USERNAME='your_gmail_address@gmail.com'
$env:MAIL_PASSWORD='your_16_char_app_password'
$env:MAIL_DEFAULT_SENDER=$env:MAIL_USERNAME
```

macOS/Linux example:

```
export MAIL_SERVER=smtp.gmail.com
export MAIL_PORT=587
export MAIL_USE_TLS=1
export MAIL_USERNAME=your_gmail_address@gmail.com
export MAIL_PASSWORD=your_16_char_app_password
export MAIL_DEFAULT_SENDER=$MAIL_USERNAME
```

Notes:
- Gmail blocks basic passwords; App Passwords are required.
- If `MAIL_USERNAME`/`MAIL_PASSWORD` are not set, OTP sending will fail with a clear log message.

## Email via Resend (API)

For serverless deployments (e.g., Vercel) or when SMTP is blocked, the app can send emails via the Resend API. The app will automatically prefer Resend when `RESEND_API_KEY` is present; it falls back to Flask‑Mail (SMTP) otherwise.

Environment variables:

- `RESEND_API_KEY=...` — required
- `RESEND_FROM=Your App <no-reply@yourdomain.com>` — recommended sender address

Windows (PowerShell):

```
$env:RESEND_API_KEY = 'your_resend_api_key'
$env:RESEND_FROM = 'Sales Support <onboarding@resend.dev>'
```

macOS/Linux (bash):

```
export RESEND_API_KEY=your_resend_api_key
export RESEND_FROM='Sales Support <onboarding@resend.dev>'
```

Install the SDK (already listed in `requirements.txt`): handled by `pip install -r requirements.txt` above.

File-based setup (no env editing):

- Create `uniform-shop/resend.key` containing only your API key. The app auto-loads it at startup.
- Optionally create `uniform-shop/resend_from.txt` with a sender, e.g. `Sales Support <no-reply@yourdomain.com>`.
- Examples are provided: `resend.key.example`, `resend_from.txt.example`.
- These files are git-ignored (`uniform-shop/.gitignore`).

Test endpoint (Owner only):

- POST `/api/mail/test` with JSON `{ "to": "you@example.com" }`
- Success returns `{ok:true, message:"Email sent (or suppressed)"}`

Notes:
- The implementation lives in `uniform-shop/app.py` (`_send_via_resend` and `_send_email`). If `RESEND_API_KEY` is set, the app uses the Resend SDK first and falls back to a direct HTTPS call.
- If `MAIL_SUPPRESS_SEND=1` is set, emails are not delivered but the endpoint returns success (useful for local testing).

### Dev/Test Options

- `MAIL_SUPPRESS_SEND=1` — do not actually send emails; OTP requests succeed and the message is printed to server logs. Useful offline.
- `OTP_DEV_MODE=1` — include `dev_code` in the JSON response to `/api/otp/request` and auto-fill on the login page for local testing. The server also logs `[DEV OTP] <email> -> <code>`.
  - When the secret key is the default (`dev-change-this`), the app treats it as dev mode and may include `dev_code` even if `OTP_DEV_MODE` is unset.
  - Do not enable `OTP_DEV_MODE` in production.

## Architecture

- Backend: Flask (+ Flask-Mail), stdlib `sqlite3` (no ORM). Single app process serving HTML + JSON APIs.
- Templates: Jinja2 pages composed from a base with header/sidebar includes.
- Frontend: Vanilla JavaScript modules per page; simple fetch() JSON calls; toasts for feedback.
- Styles: Single CSS with variables and a boxy indigo theme; collapsible sidebar with localStorage state.
- Database: SQLite file `data.db` created at first run from `schema.sql`. `seed.sql` adds demo rows. Additional seeding/ensuring happens at startup (default users, default finance accounts).

## Directory Structure

- `app.py` — Flask app, routes, JSON APIs, session auth, RBAC, reports + finance endpoints
- `db.py` — SQLite helpers, transactions, init, seeding, ID generators
- `schema.sql` — All DDL (users, retail, tailoring, finance)
- `seed.sql` — Example customers/suppliers/inventory, one sales order, stock movements
- `templates/` — Pages and partials
  - `base.html`, `_header.html`, `_sidebar.html`, `login.html`
  - `dashboard.html`, `customers.html`, `inventory.html`, `suppliers.html`, `orders.html`, `billing.html`, `tailoring.html`, `reports.html`, `refunds.html`, `finance.html`
- `static/css/style.css` — Theme variables, layout, components, sidebar behavior
- `static/js/` — Page scripts: `dashboard.js`, `customers.js`, `inventory.js`, `suppliers.js`, `orders.js`, `billing.js`, `tailoring.js`, `reports.js`, `refunds.js`, `finance.js`

## Auth & RBAC

- Session-based login; plaintext passwords for student-level security.
- Roles: `Owner`, `Employee`, `Tailor`. Startup ensures three defaults: owner/owner123, employee/employee123, tailor/tailor123.
- Guards:
  - `before_request` blocks everything except `/login`, `/api/auth/login`, static; hydrates legacy sessions (adds role) and clears invalid roles.
  - `login_required` 401 JSON for APIs, redirect `/login` for pages.
  - `roles_required(*roles)` allows Owner everywhere; else only allowed roles. API → 403 JSON; pages → redirect to role home.
- Role homes: Owner → `/dashboard`; Employee → `/billing`; Tailor → `/tailoring`.

### RBAC Matrix

- Dashboard: Owner, Employee, Tailor
- Customers: Owner
- Inventory: Owner, Employee
- Suppliers: Owner
- Orders: Owner, Employee
- Billing: Owner, Employee
- Tailoring: Owner, Tailor
- Reports: Owner
- Finance (Income & Expense): Owner
- Refunds: Owner, Employee

## Business Rules

- Inventory
  - `on_hand` may never go negative.
  - Only `Active` items are sellable/visible in Billing.
  - Low stock when `on_hand <= min_level`.
- Sales (cash only, no tax)
  - All sale lines must be `Active` with `qty <= on_hand`.
  - Completing a sale: insert `sales_orders` (Closed) + `sales_order_lines`, decrement stock, record `stock_movements` with reason `SO_DISPATCH`.
- Purchase Receiving
  - Insert `purchase_orders` (Received) + lines; increment stock; record reason `PO_RECEIVE`.
- Refunds
  - Validate each refund line qty ≤ sold qty.
  - Amount computed from lines; if `restock=true` increment stock and record `SO_RETURN`.
- Tailoring
  - Jobs: Requested → In Progress → Ready → Delivered. Dashboard tiles derive counts; board columns reflect status.

## Database Schema (Highlights)

- users(id, username UNIQUE, password, role CHECK('Owner','Employee','Tailor'), created_at)
- customers(id, name, email UNIQUE, phone UNIQUE, address, created_at, updated_at)
- suppliers(id, name, contact_person, phone, email, address, created_at)
- inventory_items(id, sku UNIQUE, item_name, category, use_case, supplier, size, on_hand, min_level, cost_price, selling_price, status CHECK('Active','Inactive'), created_at, updated_at)
- stock_movements(id, item_id FK, delta, reason, ref_id, note, created_at)
- sales_orders(id, order_no UNIQUE, customer_id FK, status, created_at, subtotal)
- sales_order_lines(id, order_id FK, item_id FK, size, qty, unit_price, line_total)
- purchase_orders(id, po_no UNIQUE, supplier_id FK, status, created_at, total)
- purchase_order_lines(id, po_id FK, item_id FK, qty, unit_cost, line_total)
- refunds(id, order_id FK, amount, reason, created_at)
- tailoring_jobs(id, job_no UNIQUE, customer_id FK, order_id FK, status, priority, due_date, notes, created_at, updated_at)
- gl_accounts(id, name UNIQUE, type CHECK('Income','Expense'), created_at)
- gl_entries(id, account_id FK, amount>=0, entry_date TEXT, description, created_by FK users, created_at)

## ID Generators

- Sales Order: `SO-YYYYMM-#####`
- Purchase Order: `PO-YYYYMM-#####`
- Tailoring Job: `JOB-#####`

## Endpoints (Summary)

- Auth
  - POST `/api/auth/login` → `{ok, role}`
  - POST `/api/auth/logout` → `{ok}`
- Dashboard (all roles)
  - GET `/api/metrics` → inventory + tailoring KPIs, low stock, recent orders
- Customers (Owner)
  - GET `/api/customers?q=`
  - POST `/api/customers`
  - PUT `/api/customers/<id>`
- Suppliers (Owner)
  - GET `/api/suppliers?q=`
  - POST `/api/suppliers`
  - PUT `/api/suppliers/<id>`
- Inventory (Owner/Employee)
  - GET `/api/inventory?q=&status=Active|Inactive|All&low_stock=true|false`
  - GET `/api/inventory/<id>`
  - POST `/api/inventory`
  - PUT `/api/inventory/<id>`
  - PATCH `/api/inventory/<id>/status`
  - POST `/api/inventory/<id>/adjust` `{delta, reason, note?}`
- Orders (Owner/Employee)
  - Sales: GET `/api/orders/sales?q=&status=`, GET `/api/orders/sales/<id>`, POST `/api/orders/sales/checkout`
  - Purchase: GET `/api/orders/purchase?q=&status=`, POST `/api/orders/purchase/receive`
- Refunds (Owner/Employee)
  - GET `/api/refunds?from=&to=`
  - POST `/api/refunds` `{order_id, lines:[{item_id,qty,unit_price}], restock, reason?}`
- Tailoring (Owner/Tailor)
  - GET `/api/tailoring/jobs?status=`
  - POST `/api/tailoring/jobs`
  - PATCH `/api/tailoring/jobs/<id>/status`
  - GET `/api/tailoring/stats`
- Reports (Owner)
  - GET `/api/reports/overview?from=&to=`
  - GET `/api/reports/top-items?limit=&from=&to=`
  - GET `/api/reports/sales-trend?from=&to=&granularity=daily`
  - GET `/api/reports/inventory-breakdown`
- Finance (Owner)
  - Accounts: GET `/api/finance/accounts?q=`, POST `/api/finance/accounts`
  - Entries: GET `/api/finance/entries?from=&to=&account_id=`, POST `/api/finance/entries`, DELETE `/api/finance/entries/<id>`
  - Summary: GET `/api/finance/summary?from=&to=`

## Frontend Pages

- Login: `/login` — session login, redirects by role.
- Dashboard: `/dashboard` — KPIs, low stock, recent orders.
- Customers (Owner): `/customers` — manage customers.
- Inventory (Owner/Employee): `/inventory` — manage items, adjust stock, toggle status.
- Suppliers (Owner): `/suppliers` — manage suppliers.
- Orders (Owner/Employee): `/orders` — lists Sales & Purchase orders.
- Billing (Owner/Employee): `/billing` — catalog + cart + checkout.
- Tailoring (Owner/Tailor): `/tailoring` — KPIs + Job board/list.
- Reports (Owner): `/reports` — KPIs, top items, trend chart, inventory breakdown, low stock.
- Finance (Owner): `/finance` — create accounts, add entries, filter, KPIs, entries table, by-account totals.
- Refunds (Owner/Employee): `/refunds` — process refunds (auto-load lines), list/filter.

## UI/Theme Notes

- Sidebar: brand chip “SS”, collapsible (toggle in header, state saved in `localStorage('ss_sidebar_collapsed')`). Active link shows a left accent bar.
- Header: breadcrumb “Sales Support / Page”, username + role, Logout.
- Components: boxy cards (`border-radius: 14px`, light shadow), primary buttons use `--brand` color.
- Badges: `badge-low` for low stock; KPIs color code Overdue (danger) and Delivered (success).

## Seeding & Init

- On first run: executes `schema.sql`, `seed.sql`.
- Ensures default users exist at every startup.
- Ensures finance default accounts exist at every startup.

## Validation & Errors

- APIs return `{ok:true}` on success; `{ok:false,error:'...'}` on failure with suitable HTTP codes.
- Frontend shows toasts; disables submit buttons during requests; debounced search fields.

## Extending

- New Role: add to `VALID_ROLES`, schema check, RBAC mappings, nav conditions.
- New Page: add template + js; add route guarded with `login_required` + `roles_required`; add sidebar link per role; add APIs.
- New Metric: extend `/api/metrics` and page JS.

## Limitations

- Plain text passwords; no CSRF tokens (AJAX JSON only).
- Dev server; no production WSGI config.
- Lists unpaginated; intended for small datasets.

## Known Notes

- If an old session cookie exists with an outdated role, guards hydrate or clear it to prevent redirect loops. If you ever see “Too many redirects”, visit `/login` or clear the cookie.

---

This README captures architecture, roles, schema, endpoints, and UI layout to accelerate future edits. Refer to the section names when requesting changes (e.g., “Finance APIs” or “Inventory Business Rules”).
