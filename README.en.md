<div align="center">

# react-fastapi-admin

<p>
  <a href="./README.md">简体中文</a> · <strong>English</strong>
</p>

<p>
  <strong>A modern admin management system built with FastAPI, React, and shadcn/ui</strong>
</p>

**Go Rewrite (Go + Gin + GORM + MyGo Desktop + React + Vite + npm)**: https://github.com/ZyphrZero/react-go-admin

<p>
  Boots out of the box with SQLite and manages migrations and seed data through explicit operational CLI commands. Ships with dual-token JWT authentication and toggleable self-registration, RBAC governance, request tracing and an audit log workbench, runtime system settings, file/image uploads, and opt-in Redis / MinIO / TaskIQ extensions.
</p>

<p>
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.165+-009688?logo=fastapi&logoColor=white">
  <img alt="React" src="https://img.shields.io/badge/React-19-149ECA?logo=react&logoColor=white">
  <img alt="Vite" src="https://img.shields.io/badge/Vite-8-646CFF?logo=vite&logoColor=white">
  <img alt="License" src="https://img.shields.io/badge/License-MIT-blue">
</p>

<p>
  <a href="#highlights">Highlights</a> ·
  <a href="#features">Features</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#optional-extensions">Optional Extensions</a> ·
  <a href="#endpoints">Endpoints</a> ·
  <a href="#configuration">Configuration</a> ·
  <a href="#development-notes">Development Notes</a>
</p>

</div>

## Highlights

<table>
  <tr>
    <td width="33%">
      <strong>Explicit Operational CLI</strong><br>
      Aerich migrations, baseline seeding, and API catalog sync are executed explicitly via <code>python -m app</code>, keeping service startup clean and predictable.
    </td>
    <td width="33%">
      <strong>Auth &amp; RBAC Governance</strong><br>
      JWT Access Token + HttpOnly Refresh Cookie dual-token auth, toggleable self-registration, public short UIDs, and module-grouped menu/API permission controls.
    </td>
    <td width="33%">
      <strong>Modern Full-Stack Toolchain</strong><br>
      Backend powered by FastAPI, Granian, orjson, pure ASGI middlewares, and Ruff; frontend built with React 19, Vite 8 (Rolldown / Oxc), ky, ECharts 6, Oxlint, and Oxfmt.
    </td>
  </tr>
  <tr>
    <td width="33%">
      <strong>Tracing &amp; Audit Workbench</strong><br>
      Propagates <code>X-Request-Id</code> across logs and audit records; captures query params, request body, request/response headers, and errors separately with cursor pagination, detail inspection, and export.
    </td>
    <td width="33%">
      <strong>Polished Admin Shell</strong><br>
      Multi-tab navigation, <code>Ctrl+K</code> / <code>Cmd+K</code> command palette, resizable sidebar, light/dark/system themes, customizable login hero image, and WebP avatar cropping.
    </td>
    <td width="33%">
      <strong>Lightweight Core &amp; Opt-In Infra</strong><br>
      Minimal default dependencies with optional extras for Redis caching, MinIO object storage, and TaskIQ async/scheduled tasks, plus a switch-aware <code>/health/deps</code> probe.
    </td>
  </tr>
</table>

## Preview

![Login page light and dark diagonal preview](./docs/images/login_light_dark_diagonal_preview.png)  
![Dashboard light and dark diagonal preview](./docs/images/dashboard_light_dark_diagonal_preview.png)

## Tech Stack

| Layer | Technologies |
| --- | --- |
| Backend | FastAPI, Granian, Tortoise ORM 1.1, Aerich, Pydantic Settings, orjson, Loguru, PyJWT, bcrypt, Pillow |
| Optional Infra | Redis (`redis[hiredis]`), MinIO, TaskIQ (`taskiq-redis`) |
| Frontend | React 19, Vite 8 (Rolldown / Oxc / Lightning CSS), shadcn/ui, Tailwind CSS 4, React Router 7, ky, ECharts 6, Lucide |
| Database | SQLite by default (`aiosqlite`); switchable to MySQL (`aiomysql`) or PostgreSQL (`asyncpg`) |
| Toolchain | uv, Ruff, pytest, pnpm, Oxlint, Oxfmt |

## Features

- **Authentication & Registration**: Supports password login, dynamically toggleable self-registration (`/register`), password-strength validation, transparent JWT token refresh, customizable login page imagery, and light/dark theme switching.
- **Dashboard & Layout Shell**: ECharts-powered dashboard showing 7-day audit trends, module activity, and status distributions; modular shell with multi-tab management (close other/left/right/all), collapsible resizable sidebar, and `Ctrl+K` / `Cmd+K` command palette.
- **User & Role Management**: Users receive 10-character unambiguous public short UIDs with dual ID/UID admin search, superadmin toggle, and role assignment; role management includes a scalable module-based menu and API permission configurator.
- **API Catalog & Audit Logs**: Automatically syncs declared application routes while preserving manual edits (`is_customized`); audit logs store `request_id`, route path, query params, request body, request/response headers, response code, and error messages with multi-filter search, cursor pagination, detail drawer, and export.
- **System Settings & Profile**: System settings cover four live-editable sections—Application & Appearance (branding, toast preferences, login image), Logging, Security (registration toggle, password policy, rate limiting), and Storage (local disk / object storage); the profile page isolates internal sequential IDs and supports profile editing, password updates, and WebP avatar cropping.

## Project Structure

```text
.
├── app/                      # FastAPI backend
│   ├── api/                  # API catalog & v1 routers (base/users/roles/apis/auditlog/upload/system_settings)
│   ├── controllers/          # Controller layer
│   ├── services/             # Business services (auth, users, roles, APIs, audit, health, settings, uploads)
│   ├── repositories/         # Data access repositories
│   ├── models/               # Tortoise ORM models (sys_* prefixed tables) & SoftDeleteMixin
│   ├── schemas/              # Pydantic request/response schemas
│   ├── core/                 # Pure ASGI middlewares, auth/RBAC dependencies, transactions, exceptions, bootstrap
│   ├── settings/             # Environment validation & settings management
│   ├── taskiq/               # Optional TaskIQ broker & scheduler integration
│   ├── tasks/                # Async & scheduled tasks (e.g., MinIO tmp bucket cleanup)
│   ├── utils/                # Logging, JWT, password, JSON, Redis, and MinIO helpers
│   ├── tests/                # pytest backend test suite
│   ├── application.py        # FastAPI app factory, health probes, and SPA static hosting
│   ├── asgi.py               # ASGI entrypoint
│   └── cli.py                # Unified CLI entrypoint (serve / bootstrap / db upgrade|seed|sync)
├── migrations/               # Committed Aerich migration history
├── deploy/                   # Docker Compose, env template, and install script
├── web/                      # React + Vite frontend
│   └── src/
│       ├── api/              # API modules (ky client with explicit /api/v1 prefix)
│       ├── components/       # Layout shell (sidebar/tabs/command palette), shared components, and shadcn/ui
│       ├── pages/            # Login / Dashboard / User / Role / Api / AuditLog / SystemSettings / Profile
│       ├── router/           # Lazy-loaded routes & permission guards
│       ├── hooks/            # Custom hooks
│       ├── lib/              # Styling and shared utilities
│       └── utils/            # HTTP client, error handler, session, and permission helpers
├── Dockerfile                # Multi-stage all-in-one frontend + backend container image
├── pyproject.toml            # Python dependencies, optional extras, Ruff / pytest / Aerich config
└── .env.example              # Full documented environment variable reference
```

## Quick Start

### Prerequisites

- Python 3.11+ (`uv` recommended)
- Node.js 20.19+ / 22.12+ (required by Vite 8)
- pnpm

### 1. Clone the Repository

```bash
git clone https://github.com/ZyphrZero/react-fastapi-admin.git
cd react-fastapi-admin
```

### 2. Configure Environment Variables

Linux / macOS:

```bash
cp .env.example .env
```

PowerShell:

```powershell
Copy-Item .env.example .env
```

Review the core settings first:

```env
APP_ENV=dev
PORT=9999
DB_CONNECTION=sqlite
DB_FILE=db.sqlite3
INITIAL_ADMIN_USERNAME=admin
INITIAL_ADMIN_PASSWORD=
```

> When `INITIAL_ADMIN_PASSWORD` is left blank, the initial bootstrap automatically generates a one-time 12-character password (digits + symbols) and prints it once to the console.  
> In production (`APP_ENV=prod`), you must explicitly set a random `SECRET_KEY` of at least 32 characters (e.g. `openssl rand -hex 32`) and keep `DEBUG=false`.

### 3. Start the Backend

Using `uv` (recommended):

```bash
uv sync
uv run python -m app bootstrap
uv run python -m app serve
```

Or with an activated virtual environment:

```bash
python -m app bootstrap
python -m app serve
```

Explicit operational commands via `python -m app`:

- `python -m app db upgrade`: Apply committed Aerich database migrations
- `python -m app db seed`: Seed default roles, initial superadmin, and baseline permissions
- `python -m app db sync`: Sync the API metadata catalog from declared application routes
- `python -m app bootstrap`: Run migrations, seeding, API sync, and default role permission binding in sequence

### 4. Start the Frontend

```bash
cd web
pnpm install
pnpm dev
```

Frontend API clients explicitly use `/api/v1` as their base prefix. The Vite dev server runs at `http://127.0.0.1:5173` and proxies the following paths as-is to the backend:

- `/api` -> `http://127.0.0.1:9999/api`
- `/static` -> `http://127.0.0.1:9999/static`

## Optional Extensions

Core dependencies include only the SQLite runtime by default. External database drivers and infrastructure integrations are installed on demand via `[project.optional-dependencies]` in `pyproject.toml`. All feature flags default to disabled and clients are lazily loaded so unused services never connect on startup:

| Extra | Install Command | Purpose & Notes |
| --- | --- | --- |
| `mysql` | `uv sync --extra mysql` | MySQL driver (`tortoise-orm[aiomysql]` + `cryptography`); enforces `DB_CHARSET=utf8mb4` |
| `postgres` | `uv sync --extra postgres` | PostgreSQL driver (`tortoise-orm[asyncpg]`) |
| `redis` | `uv sync --extra redis` | Redis client (`redis[hiredis]`); enables authenticated user caching when `REDIS_ENABLED=true` |
| `minio` | `uv sync --extra minio` | MinIO object storage client; manages primary/tmp buckets when `MINIO_ENABLED=true` and degrades gracefully if unreachable at startup |
| `taskiq` | `uv sync --extra taskiq` | Native-async task queue & scheduler backed by Redis (`taskiq` + `taskiq-redis`); includes a daily 03:30 cleanup job for expired `app-tmp` objects |
| `infra` | `uv sync --extra infra` | Installs `redis`, `minio`, and `taskiq` together |

> When using TaskIQ: in development you may set `TASKIQ_AUTOSTART=true` to spawn embedded worker and scheduler processes alongside the API server. In production, keep `TASKIQ_AUTOSTART=false` and run dedicated processes/containers:
>
> ```bash
> uv run python -m taskiq worker app.taskiq.broker:broker app.tasks.cleanup_tasks
> uv run python -m taskiq scheduler app.taskiq.broker:scheduler app.tasks.cleanup_tasks
> ```

## Endpoints

| Endpoint | URL | Description |
| --- | --- | --- |
| Backend Server | `http://127.0.0.1:9999` | Redirects `/` to `/docs` in dev; serves the built frontend SPA in prod when `web/dist` exists |
| Swagger Docs | `http://127.0.0.1:9999/docs` | Swagger UI with `persistAuthorization` enabled |
| OpenAPI Schema | `http://127.0.0.1:9999/openapi.json` | OpenAPI 3 specification |
| Liveness Probe | `http://127.0.0.1:9999/health` | Returns app name, version, and environment |
| Dependency Probe | `http://127.0.0.1:9999/health/deps` | Switch-aware check for `db`, `redis`, and `minio` (`ok` / `err` / `skip`); returns HTTP 503 if any enabled dependency fails |
| Frontend Dev Server | `http://127.0.0.1:5173` | Vite 8 development server |

Default administrator credentials:

- Username defaults to `admin` (`INITIAL_ADMIN_USERNAME`)
- Password is set via `INITIAL_ADMIN_PASSWORD`; if left blank, copy the generated one-time password from the first `bootstrap` console output

## Common Commands

### Backend

```bash
uv sync
uv run python -m app bootstrap
uv run python -m app serve
uv run python -m pytest app/tests
uv run python -m pytest app/tests/test_log_system.py
uv run python -m pytest -m integration          # Run integration tests against live MySQL/PostgreSQL/Redis/MinIO
uv run ruff check .
uv run ruff format --check .
```

### Frontend

```bash
cd web
pnpm install
pnpm dev
pnpm lint
pnpm format:check
pnpm format
pnpm build
```

### Database & Migrations

```bash
uv run python -m app db upgrade
uv run python -m app db seed
uv run python -m app db sync
uv run python -m app bootstrap
uv run aerich migrate --name <change_summary>   # Generate a new migration after editing app/models/
```

## Configuration

See `.env.example` for the full commented template. The most common environment variables are listed below:

| Variable | Description | Default |
| --- | --- | --- |
| `APP_ENV` | Runtime environment (`dev` / `prod`) | `dev` |
| `HOST` | Bind address | `0.0.0.0` |
| `PORT` | Listen port | `9999` |
| `DB_CONNECTION` | Database backend (`sqlite` / `mysql` / `postgres`) | `sqlite` |
| `DB_FILE` | SQLite database file name | `db.sqlite3` |
| `DB_CHARSET` / `DB_DATABASE_SCHEMA` | MySQL charset (must be `utf8mb4`) / PostgreSQL schema | `utf8mb4` / `public` |
| `INITIAL_ADMIN_USERNAME` | Initial superadmin username | `admin` |
| `INITIAL_ADMIN_PASSWORD` | Initial superadmin password (auto-generated on first bootstrap if blank) | Empty |
| `SECRET_KEY` | Signing secret (minimum 32 chars; required in production) | Auto-generated in dev if blank |
| `REGISTRATION_ENABLED` | Enable public self-registration (also toggleable live in System Settings) | `false` |
| `RATE_LIMIT_ENABLED` | Enable request rate limiting | `true` |
| `IP_WHITELIST` | Comma-separated allowed client IPs (disabled when empty) | Empty |
| `REDIS_ENABLED` | Enable Redis integration (requires `redis` extra) | `false` |
| `MINIO_ENABLED` | Enable MinIO object storage (requires `minio` extra) | `false` |
| `TASKIQ_AUTOSTART` | Start embedded TaskIQ worker/scheduler with backend (keep `false` in prod) | `false` |

## Development Notes

### Database & Migration Conventions

- Uses `db.sqlite3` at the repository root by default; install the matching extra and configure `.env` to use MySQL or PostgreSQL.
- Built-in scaffold tables share the `sys_` prefix (`sys_user`, `sys_role`, `sys_api`, `sys_audit_log`, `sys_rate_limit_bucket`, `sys_system_setting`) to avoid SQL reserved keyword collisions and separate scaffold data from domain tables.
- Whenever you modify `app/models/`, generate and commit the corresponding Aerich migration under `migrations/models/*.py` and verify it with `uv run python -m app db upgrade`.

### Architecture & Startup Behavior

- Backend modules follow `api/v1` (routes) -> `controllers` / `services` (business orchestration) -> `repositories` (data access) -> `models` (ORM).
- Core middlewares are implemented as pure ASGI components covering `X-Request-Id` tracing, Tortoise database context activation, access logging, HTTP audit logging, and background task execution, paired with readable 422 validation error responses.
- Application startup only loads settings, initializes the database runtime, loads runtime settings, and optionally verifies MinIO buckets (degrading gracefully on failure)—it never implicitly runs migrations or seeds data.
- Local uploads are stored under `storage/` and served at `/static`.

## Docker Deployment

- `Dockerfile`: Multi-stage image bundling the frontend build (Node + pnpm) and backend runtime (Python 3.11)
- `deploy/.env.example`: Docker environment variable template
- `deploy/docker-compose.yml`: Compose stack for the application container + PostgreSQL 16
- `deploy/install.sh`: One-click installation and maintenance script (`install` / `upgrade` / `logs` / `down`)

### Deployment Model

- A single application container serves both the built frontend SPA and backend API
- PostgreSQL runs alongside it via Docker Compose with health checks
- Visit the root URL for the admin UI, while `<base_url>/docs` remains available for OpenAPI documentation

### One-Click Install

```bash
cd deploy
chmod +x install.sh
./install.sh
```

The script automatically:

- Creates `deploy/.env` from `deploy/.env.example`
- Generates random values for `SECRET_KEY`, database password, and initial admin password
- Builds and starts the containers and waits for `/health`
- Runs `python -m app bootstrap` and prints the access URL and admin credentials

Maintenance subcommands:

```bash
./install.sh upgrade   # Rebuild containers and run db upgrade
./install.sh logs      # Follow api container logs
./install.sh down      # Stop and remove containers
```

### Manual Deployment

```bash
cd deploy
cp .env.example .env
# Update SECRET_KEY, POSTGRES_PASSWORD, and other secrets in .env
docker compose --env-file .env up -d --build
```

Run initial database setup, default roles, admin account, and API catalog sync:

```bash
docker compose --env-file .env exec api python -m app bootstrap
```

Apply schema migrations on future upgrades:

```bash
docker compose --env-file .env exec api python -m app db upgrade
```

Inspect service status and logs:

```bash
docker compose --env-file .env ps
docker compose --env-file .env logs -f api
```

## License

This project is open-sourced under the [MIT](./LICENSE) License.
