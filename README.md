# Campus Equipment Lending Desk

A web application for managing campus equipment inventory and loans. The initial project foundation uses Django, Django REST Framework, and PostgreSQL for the application backend and relational data. The user interface will use Django templates, HTML, CSS, JavaScript, and Bootstrap.

## Requirements

- Python 3.11 or newer (the inspected development machine has Python 3.13)
- Docker Desktop with Docker Compose
- PostgreSQL (provided locally by Docker Compose)
- Git

The Django configuration uses PostgreSQL for all environments. Docker Compose provides the local database; SQLite is not configured as a fallback.

## Local setup

From the repository root in PowerShell:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
$secret = python -c "import secrets; print(secrets.token_urlsafe(50))"
$dbPassword = python -c "import secrets; print(secrets.token_urlsafe(32))"
$envText = (Get-Content .env -Raw).Replace("DJANGO_SECRET_KEY=", "DJANGO_SECRET_KEY=$secret").Replace("POSTGRES_PASSWORD=", "POSTGRES_PASSWORD=$dbPassword")
Set-Content -Path .env -Value $envText -NoNewline
```

The generated secrets are written only to the ignored local `.env` file; do not paste them into source files or commit them. Settings load `.env` automatically without overriding variables already set in the process environment. Debug mode requires both `DJANGO_ENV=development` and `DJANGO_DEBUG=1`; with the default production environment, debug remains disabled. Compose and Django read the same `POSTGRES_*` variables from `.env`.

Start the database and verify it is healthy:

```powershell
docker compose up -d db
docker compose ps
```

Then check Django and test a real database connection:

```powershell
python manage.py check
python manage.py shell -c "from django.db import connection; connection.ensure_connection(); print('Connected to PostgreSQL:', connection.vendor)"
```

Apply the initial schema after PostgreSQL is healthy. The custom user model is configured before the first migration:

```powershell
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Authentication routes are `/accounts/register/`, `/accounts/login/`, `/accounts/logout/` (POST only), and `/accounts/profile/`. Public registration always creates a borrower and Django's password validators and password hashing are used. The profile requires an authenticated session. APIs and application dashboards are later work.

The inventory module is available under `/inventory/`. Categories can be listed and viewed by any authenticated role; administrators and staff can create and edit them, while only administrators can delete unused categories. Equipment listing supports `search`, `category`, `availability_status`, and `condition` query parameters and is paginated at 20 items per page. All authenticated roles can browse equipment; administrators and staff can create and edit it, and only administrators can delete assets not referenced by a loan. Database `PROTECT` relationships prevent unsafe deletion.

Lending pages are under `/loans/`: staff and administrators can issue equipment at `/loans/checkout/` and process returns from a loan detail page. Borrowers see only their own loan history. Loan listings support search and `status=ACTIVE`, `status=RETURNED`, or `status=OVERDUE`, and paginate at 20 records. Overdue status is derived from the current time and due date; it is not stored on the loan.

Role-based dashboards are under `/dashboard/`. That route redirects signed-in users to the dashboard for their role. Administrators see system totals and equipment/lending summaries; staff see operational counts, recent activity, and upcoming due dates; borrowers see only their own loans and account information. Staff and administrators can open `/dashboard/reports/loans/` to filter and paginate loan records by checkout date range, status (including overdue), borrower, and equipment.

## Project layout

```text
config/                 Django project settings, URL routing, ASGI and WSGI
apps/accounts/          Custom Django user model and roles
apps/inventory/         Equipment categories and physical assets
apps/loans/               Foundational loan records and constraints
apps/dashboard/         Role-specific summaries and statistics
templates/              Shared Django templates (to be added with UI milestone)
static/                 CSS, JavaScript, and static assets (to be added with UI milestone)
docs/                   Architecture decisions and operational notes
```

## Architecture and integrity decisions

The Django project is split into small domain apps. Django authentication owns identity through `accounts.User`, which retains Django's username/password and permission behavior while adding unique email and an administrator, staff, or borrower role. Server-side role decorators, a class-based-view mixin, and a role assignment service provide reusable authorization. The `ADMIN` application role does not set Django's `is_staff` or `is_superuser` flags; Django admin continues to require an active staff account and model permissions. Role changes through the account service or Django admin are restricted to application administrators, and only Django superusers can change Django staff/superuser flags. DRF is installed for later API use; no API endpoints are implemented yet.

Each `Equipment` row identifies an individual physical asset and belongs to a protected `EquipmentCategory`. A `Loan` references a protected borrower and asset, records checkout, due, and return timestamps, and has active/returned status. Database checks require a due date on or after checkout and keep status consistent with the return date. A conditional unique constraint on equipment where `return_date IS NULL` allows at most one open loan per physical asset. Checkout and return workflows will be implemented later.

## Development milestones

1. Project architecture and environment setup (current)
2. Django backend foundation and PostgreSQL integration
3. Database models and migrations
4. Authentication and role-based permissions
5. Equipment inventory management
6. Equipment checkout and returns
7. Concurrent checkout protection and PostgreSQL integration tests
8. Frontend dashboards and integration
9. Testing, validation, and bug fixing
10. Deployment, documentation, and GitHub publication

## Tests

Run the Django test suite against PostgreSQL with `python manage.py test`. Model constraints and authentication/RBAC behavior have automated tests. PostgreSQL-backed integration tests are still required for the concurrent checkout guarantee in its later milestone.
