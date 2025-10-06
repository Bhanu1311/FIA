# Repository Guidelines

## Project Structure & Module Organization
- `uniform-shop/` — Flask app and assets
  - `app.py` (routes, RBAC, APIs), `db.py` (SQLite helpers)
  - `templates/` (Jinja pages, partials `_header.html`, `_sidebar.html`)
  - `static/css/style.css`, `static/js/*.js`
  - `schema.sql`, `seed.sql` (init/seed); `data.db` (dev DB; can be regenerated)
- `docs/criterion-c/` — LaTeX doc; build scripts `build.sh`, `build.ps1`.

## Build, Test, and Development Commands
- Create venv + run (macOS/Linux)
  - `cd uniform-shop && python -m venv .venv && source .venv/bin/activate`
  - `pip install flask Flask-Mail && python app.py`
- Windows (PowerShell)
  - `cd uniform-shop; python -m venv .venv; . .\\.venv\\Scripts\\Activate.ps1`
  - `pip install flask Flask-Mail; python app.py`
- Port: set `PORT=5000` (default 5000). App boots DB from `schema.sql`/`seed.sql` on first run.
- Build PDF doc
  - Bash: `bash docs/criterion-c/build.sh`
  - PowerShell: `pwsh docs/criterion-c/build.ps1`

## Coding Style & Naming Conventions
- Python: 4‑space indent; prefer f‑strings; functions/vars `lower_snake_case`, classes `CapWords`, constants `UPPER_SNAKE_CASE`.
- Routes: page handlers end with `_page`; API routes live under `/api/...` and return `{ok, ...}`.
- Templates: lowercase filenames; partials prefixed with `_`.
- JS: ES6 modules, `camelCase` for functions; CSS classes `kebab-case`.
- Optional tools: `black -l 88`, `isort`, `ruff`.

## Testing Guidelines
- Framework: `pytest` with Flask’s `app.test_client()`.
- Location/naming: `uniform-shop/tests/test_*.py`.
- Examples: `pytest -q`; with coverage `pytest --cov=uniform-shop` (target ≥ 70%).

## Commit & Pull Request Guidelines
- Use Conventional Commits: `feat:`, `fix:`, `docs:`, `chore:`, `refactor:`.
- PRs include: purpose, linked issue, before/after screenshots for UI templates, test plan, and notes on DB/API changes.
- Run (if configured): `black --check . && ruff . && pytest`.

## Security & Agent Notes
- Do not ship with `app.secret_key = 'dev-change-this'`; set a strong key for deployments.
- Never commit local `.venv/` or regenerated `data.db`; to reset DB: delete `uniform-shop/data.db` and restart.
- When touching APIs or schema, update `uniform-shop/README.md` endpoints and keep templates/JS in sync.
- Prefer small, focused patches; avoid broad refactors without discussion.
