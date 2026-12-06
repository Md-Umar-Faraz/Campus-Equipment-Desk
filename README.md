# Campus Equipment Lending Desk

A Django application for campus equipment inventory, checkout, returns, role-based dashboards, and loan reports. PostgreSQL is used in development and production; the browser interface uses Django templates and static CSS/JavaScript.

## Requirements

- Python 3.13 (the current container image and project environment use 3.13)
- PostgreSQL 17 through Docker Compose for local development, or a PostgreSQL service
- Docker Desktop with Compose for the containerized workflows
- Git

## Local development (Windows PowerShell)

Create the virtual environment and install the project dependencies:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Generate local credentials directly into the ignored `.env` file without printing the values:

```powershell
$secret = python -c "import secrets; print(secrets.token_urlsafe(50))"
$dbPassword = python -c "import secrets; print(secrets.token_urlsafe(32))"
$envText = (Get-Content .env -Raw).Replace("DJANGO_SECRET_KEY=", "DJANGO_SECRET_KEY=$secret").Replace("POSTGRES_PASSWORD=", "POSTGRES_PASSWORD=$dbPassword")
Set-Content -Path .env -Value $envText -NoNewline
Remove-Variable secret, dbPassword, envText
```

`.env` is ignored by Git and excluded from Docker build context. Do not copy real values into source files, support tickets, or committed configuration.

Start the local database and apply schema migrations:

```powershell
docker compose up -d db
docker compose ps
python manage.py check
python manage.py migrate
python manage.py runserver
```

The development settings module is selected by `DJANGO_ENV=development`. `DEBUG` only becomes true when `DJANGO_DEBUG` is explicitly enabled; it defaults off. Local-only host defaults are `localhost,127.0.0.1`. PostgreSQL connection values are read from the `POSTGRES_*` variables.

To confirm the configured database connection:

```powershell
python manage.py shell -c "from django.db import connection; connection.ensure_connection(); print('Database vendor:', connection.vendor)"
```

## Environment variables

| Variable | Development | Production |
| --- | --- | --- |
| `DJANGO_ENV` | `development` | `production` |
| `DJANGO_DEBUG` | `1` for local debugging, otherwise `0` | Must be `0` |
| `DJANGO_SECRET_KEY` | Required; generate a random value | Required; unique random value of at least 50 characters |
| `DJANGO_ALLOWED_HOSTS` | Defaults to localhost addresses | Required explicit hostnames; `*` is rejected |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Optional; empty by default | Required HTTPS origins, comma-separated |
| `DJANGO_TRUST_PROXY_SSL_HEADER` | Defaults off | Enable only behind a trusted proxy that sets `X-Forwarded-Proto` |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Local Compose database credentials | Required production database credentials |
| `POSTGRES_HOST`, `POSTGRES_PORT` | Defaults to `127.0.0.1:5432` | Required host; Compose overlay uses `db:5432` internally |
| `POSTGRES_CONN_MAX_AGE` | Defaults to 60 seconds | Defaults to 60 seconds; tune for the selected database/proxy |

Settings load an ignored local `.env` file for development but never override process-provided variables. If no environment is selected after optional local `.env` loading, settings default to production and fail closed. Production settings fail closed when required credentials, hostnames, HTTPS origins, or a sufficiently long secret are missing. Production database credentials should come from the hosting platform's secret manager or an ignored deployment environment file.

## Production settings and deployment preparation

`config.settings` selects one of two settings modules: `config.settings.development` and `config.settings.production`. Production settings force `DEBUG=False`, HTTPS redirects, secure session and CSRF cookies, one-year HSTS, explicit hosts/origins, and WhiteNoise manifest storage. Set `DJANGO_TRUST_PROXY_SSL_HEADER=1` only if a trusted reverse proxy strips incoming forwarded headers and supplies `X-Forwarded-Proto` itself.

Create the local, Git-ignored `.env.production` from the safe template. The command below refuses to overwrite an existing file, generates the Django key and database password locally, and writes them directly into `.env.production` without displaying either secret. Enter your actual hostname, database name, and database username when prompted:

```powershell
if (Test-Path -LiteralPath .env.production) { throw ".env.production already exists; leaving it unchanged." }
Copy-Item .env.production.example .env.production
$secret = python -c "import secrets; print(secrets.token_urlsafe(64))"
$dbPassword = python -c "import secrets; print(secrets.token_urlsafe(32))"
$hostname = Read-Host "Production hostname (without https://)"
$databaseName = Read-Host "Production PostgreSQL database name"
$databaseUser = Read-Host "Production PostgreSQL username"
$envText = (Get-Content .env.production -Raw).Replace("REPLACE_WITH_GENERATED_SECRET_KEY", $secret).Replace("REPLACE_WITH_GENERATED_DATABASE_PASSWORD", $dbPassword).Replace("REPLACE_WITH_DEPLOYMENT_HOSTNAME", $hostname).Replace("REPLACE_WITH_DATABASE_NAME", $databaseName).Replace("REPLACE_WITH_DATABASE_USERNAME", $databaseUser)
Set-Content -Path .env.production -Value $envText -NoNewline
Remove-Variable secret, dbPassword, hostname, databaseName, databaseUser, envText
```

Set `DJANGO_TRUST_PROXY_SSL_HEADER=1` only if your trusted TLS reverse proxy supplies the forwarded protocol header. The template's `POSTGRES_HOST=db` is the internal Compose service hostname. Before validation, replace all placeholders and confirm the host and HTTPS CSRF origin are the real deployment values. Compose requires nonempty `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `POSTGRES_DB`, `POSTGRES_USER`, and `POSTGRES_PASSWORD`; production Django also requires `POSTGRES_HOST`, which the Compose application service sets to `db`. Optional `POSTGRES_PORT`, `POSTGRES_CONN_MAX_AGE`, `WEB_PORT`, `WEB_CONCURRENCY`, and `DJANGO_TRUST_PROXY_SSL_HEADER` have defaults in the template. The actual `.env.production` is ignored by Git; do not commit or share it. The included production overlay retains the existing PostgreSQL service and named data volume, adds a non-root Gunicorn application service, and binds the app to loopback for a separate TLS reverse proxy:

```powershell
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.production.yml config --quiet
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.production.yml up -d --build
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.production.yml ps
```

The app container collects static files at startup and serves them through WhiteNoise. Its Docker health check calls `/health/` over HTTP; that endpoint verifies the Django request path and PostgreSQL connection without exposing diagnostics. The app port is bound to host loopback, and only this status endpoint bypasses Django's HTTPS redirect; normal application routes continue to redirect to HTTPS. This container does not terminate TLS, so use a trusted TLS reverse proxy or managed platform for browser access to the production application. It does not run migrations automatically. Review the migration plan and apply migrations explicitly before directing traffic:

```powershell
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.production.yml run --rm web python manage.py migrate --plan
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.production.yml run --rm web python manage.py migrate
```

For a non-container production host, install `requirements.txt`, provide the same production variables through the platform's secret manager, run `python manage.py collectstatic --noinput`, apply migrations during a controlled release, then start `gunicorn config.wsgi:application`. Terminate public HTTPS at a trusted reverse proxy or managed platform; this repository does not configure or provision one.

The development Compose workflow remains `docker compose up -d db` and `python manage.py runserver`. The production overlay is opt-in and does not publish PostgreSQL beyond the existing loopback-only development mapping. Do not use `docker compose down -v` on a database containing data.

## Migrations and database backup/restore

Review migrations before applying them:

```powershell
python manage.py makemigrations --check --dry-run
python manage.py migrate --plan
python manage.py migrate
python manage.py showmigrations
```

For a custom-format backup, write the dump inside the database container, then copy it out as a binary file (avoid PowerShell text redirection for custom-format dumps):

```powershell
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$dump = "campus-equipment-$stamp.dump"
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f "/tmp/$1"' sh $dump
docker compose cp "db:/tmp/$dump" ".\$dump"
Remove-Variable stamp, dump
```

Keep backups encrypted and outside the repository. Periodically verify restore into a separate empty database, never over the live database as a routine check. To restore into a new database using the dev Compose service, first copy a reviewed backup into the container and create a new target database:

```powershell
docker compose cp .\campus-equipment-backup.dump db:/tmp/restore.dump
docker compose exec -T db sh -c 'createdb -U "$POSTGRES_USER" --owner="$POSTGRES_USER" campus_equipment_restore'
docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d campus_equipment_restore /tmp/restore.dump'
```

Adapt the Compose file arguments to the production overlay when appropriate. Protect the restored database with the same access controls as production and remove temporary copies only after confirming the verified backup is retained.

## Security and operations

- Public registration always creates a borrower; role and Django admin privileges are server-side controlled.
- Staff and administrators may perform lending operations; borrowers can only access their own loan records.
- Checkout and return changes are transactional, protected by row locks and a conditional unique database constraint.
- Production cookies are secure-only; logout remains POST/CSRF protected.
- Django and application logs go to stderr with timestamps and levels. Do not add request-body or credential logging.
- No media upload fields currently exist. If uploads are introduced later, configure private media storage and access controls before accepting production uploads.
- PostgreSQL host ports in the development Compose file bind to `127.0.0.1`; do not change this to a public bind without a network/security review.

## Troubleshooting

| Symptom | Checks |
| --- | --- |
| `docker` is not recognized | Install/start Docker Desktop, open a new PowerShell session, then check `docker --version` and `docker compose version`. |
| Django says a secret is missing | Confirm `.env` exists for local development and `DJANGO_ENV=development`; confirm the secret variable is nonempty without printing it. Production must receive environment variables from the deployment environment. |
| PostgreSQL connection refused | Run `docker compose ps` and `docker compose logs db`; confirm `POSTGRES_HOST=127.0.0.1` and the configured host port for local development. In the Compose application service, the database host must be `db`. |
| Invalid host or CSRF origin | Set `DJANGO_ALLOWED_HOSTS` to hostnames only and `DJANGO_CSRF_TRUSTED_ORIGINS` to full HTTPS origins in production. Do not add `*` to production allowed hosts. |
| Static asset missing | Run `python manage.py collectstatic --noinput`; check that `STATIC_ROOT` is writable and that production starts with the manifest generated by collectstatic. |
| HTTPS redirect loop behind a proxy | Set `DJANGO_TRUST_PROXY_SSL_HEADER=1` only after confirming the trusted proxy removes client-supplied forwarded-protocol headers and sets `X-Forwarded-Proto`. |
| Production deployment check reports HSTS warnings | HSTS subdomain and preload flags are intentionally off until every relevant subdomain is HTTPS-only and the operator explicitly accepts browser preload implications. |

## Validation

Activate `.venv`, then run:

```powershell
python manage.py check
python manage.py check --deploy
python manage.py makemigrations --check --dry-run
python manage.py test
python manage.py showmigrations
python manage.py collectstatic --noinput
```

`check --deploy` must use `DJANGO_ENV=production` and complete production environment variables. HSTS subdomain and preload flags are intentionally not enabled because doing so affects every subdomain and browser preload behavior; evaluate those only for a domain whose complete HTTPS behavior is controlled by the operator.

## Project layout

```text
config/settings/         Shared, development, and production Django settings
apps/accounts/           Custom user, authentication, and role permissions
apps/inventory/          Equipment categories and individual assets
apps/loans/              Transaction-safe checkout, returns, and history
apps/dashboard/          Role-scoped dashboards, reports, and static UI assets
templates/               Shared shell and generic production error page
docker-compose.yml       Local PostgreSQL service
docker-compose.production.yml  Opt-in application service overlay
Dockerfile               Non-root Gunicorn production image
docs/                    Architecture and operations notes
```
