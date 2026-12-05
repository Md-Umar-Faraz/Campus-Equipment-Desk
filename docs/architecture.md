# Architecture decisions

## Application boundaries

- `accounts`: custom user model and application roles.
- `inventory`: equipment categories and individually identifiable physical assets.
- `loans`: checkout and return workflows, borrower-scoped history, overdue status, and constraints.
- `dashboard`: role-scoped summaries and filtered reports derived from the domain apps.
- `config`: settings selection, shared/development/production configuration, error handling, and project routing.

The browser UI uses Django templates and static assets. Django REST Framework is installed for later API use; no JSON API endpoints are currently implemented. Application views enforce permissions on the server and lending operations call shared transactional services.

## Physical asset and loan integrity

Each `Equipment` row identifies one physical borrowable unit with a unique asset number and a protected category relationship. A loan references one physical asset and a protected borrower. `return_date IS NULL` defines an open loan.

On PostgreSQL, a conditional unique constraint on the loan's equipment where `return_date IS NULL` ensures no asset can have two open loans, even when separate workers race. Checkout locks the equipment row with `select_for_update()` inside an atomic transaction, verifies the borrower is active and has the borrower role, checks availability and existing open loans, then creates the loan and changes availability together. The database constraint remains the final guard. Returns lock the same equipment row before locking and updating the loan, so concurrent return attempts serialize and the loan and equipment changes commit together. Overdue status is derived from active status and current time compared with the due date; it is not persisted.

## Authentication and roles

`accounts.User` extends Django's `AbstractUser`, retaining username/password authentication, active status, groups, permissions, and staff/superuser flags. Email is unique; the application role is administrator, staff, or borrower. Superusers created through the model manager default to the administrator role. Public registration exposes only account identity and password fields and forces the borrower role. Django's `UserCreationForm` applies configured password validators and uses Django's password hashing.

Reusable role decorators and a class-based-view mixin protect application endpoints; authenticated users with the wrong role receive HTTP 403, while anonymous users are redirected to login. Borrower loan queries are scoped to the signed-in user. The role service only permits active application administrators or Django superusers to change application roles. The role field does not grant `is_staff` or `is_superuser`. Django admin access remains governed by Django's active/staff checks and model permissions; only Django superusers can change staff and superuser flags through the custom `UserAdmin`. Login and registration use Django's CSRF middleware and templates, and logout is POST-only.

## Database configuration

PostgreSQL is the configured database in every environment. Local connection settings (`POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, and `POSTGRES_PORT`) come from environment variables loaded from the ignored `.env` file in development. Production requires explicit database credentials and host configuration. No SQLite fallback is configured. Local PostgreSQL runs through Docker Compose with a named data volume. Production backups should be encrypted and regularly restore-tested into a separate database.

## Production settings and deployment

`config.settings` loads the ignored local environment file, then selects `config.settings.development` or `config.settings.production` using `DJANGO_ENV`. Development has localhost host defaults and disables HTTPS redirects for the local server. Production fails closed if a strong `DJANGO_SECRET_KEY`, explicit allowed hosts, HTTPS CSRF trusted origins, or PostgreSQL credentials are missing. Production disables debug, enables HTTPS redirects, sets one-year HSTS, enables secure session and CSRF cookies, and uses WhiteNoise's compressed manifest static storage. HSTS subdomain and preload flags remain off until the operator confirms all subdomains are HTTPS-only and deliberately opts into browser preload behavior.

`DJANGO_TRUST_PROXY_SSL_HEADER` is opt-in. Set it only behind a proxy that removes incoming forwarded-protocol headers and writes `X-Forwarded-Proto`; accepting that header from untrusted clients can undermine HTTPS checks. The production Compose overlay adds a non-root Gunicorn service and leaves the PostgreSQL service and named data volume from the development Compose file intact. PostgreSQL remains bound to loopback on the host. The application does not run migrations on startup; releases should review and apply migrations as a controlled step. Static assets are collected by the application container and served through WhiteNoise. There are no user-uploaded media fields, so production media storage is not configured for public serving.

Application logs are emitted to the console with timestamp, level, and logger name. No request bodies or authentication credentials should be added to log messages. The configured generic 500 response does not include exception details; diagnostics belong in protected server logs.

## Inventory access and deletion

Inventory list and detail views allow the three application roles. Create and edit views allow administrators and staff. Deletion is administrator-only; Django's existing `PROTECT` foreign keys prevent deleting categories used by equipment and equipment referenced by loans. Views catch those protected-delete errors and return a useful message without changing the record. Equipment search and filters are combined with ORM querysets, category relations are selected/prefetched to avoid per-row lookups, and equipment listings paginate at 20 rows.

## Lending access

Staff and administrators can use the checkout and return views. Borrowers can list and view only loans that reference their own account. Loan listings use related-object joins for borrower, equipment, and category, with search, status/overdue filtering, and 20-row pagination. Checkout and return operations update equipment availability inside the corresponding loan transaction; no lending caps or notification policies are imposed.

## Dashboards and reporting

Dashboard routes require authentication and then enforce the role on the server: administrators receive system-wide totals, staff receive operational inventory and due-date summaries, and borrowers receive queries filtered to their own user ID. Summary counts use database aggregates; category and condition groupings use annotations. Operational lists use related-object joins and bounded recent/upcoming results. Loan reports are staff/admin-only, validate date, status, borrower, and equipment filters, use checkout date as the report date range, and paginate the detailed records. Overdue counts and filters use active status, an empty return date, and due date earlier than the current time; overdue is never stored.
