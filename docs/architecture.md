# Architecture decisions

## Application boundaries

- `accounts`: custom user model and application roles.
- `inventory`: equipment categories and individually identifiable physical assets.
- `loans`: foundational borrowing records; checkout and return workflows are later work.
- `dashboard`: role-scoped summaries derived from the domain apps.
- `config`: Django settings and project-level routing.

The browser UI will use Django templates and static assets. Django REST Framework will provide JSON endpoints where useful. Both entry points must call shared domain services and enforce permissions on the server.

## Physical asset and loan integrity

Each `Equipment` row identifies one physical borrowable unit with a unique asset number and a protected category relationship. A loan references one physical asset and a protected borrower. `return_date IS NULL` defines an open loan.

On PostgreSQL, a conditional unique constraint on the loan's equipment where `return_date IS NULL` ensures no asset can have two open loans, even when separate workers race. The loan model also checks that due date is not before checkout and that returned status agrees with a populated return date. Checkout workflows and concurrent integration tests are future work.

## Authentication and roles

`accounts.User` extends Django's `AbstractUser`, retaining username/password authentication, active status, groups, permissions, and staff/superuser flags. Email is unique; the application role is administrator, staff, or borrower. Superusers created through the model manager default to the administrator role. Public registration exposes only account identity and password fields and forces the borrower role. Django's `UserCreationForm` applies configured password validators and uses Django's password hashing.

Reusable role decorators and a class-based-view mixin protect application endpoints; authenticated users with the wrong role receive HTTP 403, while anonymous users are redirected to login. The role service only permits active application administrators or Django superusers to change application roles. The role field does not grant `is_staff` or `is_superuser`. Django admin access remains governed by Django's active/staff checks and model permissions; only Django superusers can change staff and superuser flags through the custom `UserAdmin`. Login and registration use Django's CSRF middleware and templates, and logout is POST-only. Session cookies are HttpOnly and SameSite=Lax, and require HTTPS outside local DEBUG mode.

## Database configuration

PostgreSQL is the configured database in every environment. Local connection settings (`POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, and `POSTGRES_PORT`) come from environment variables loaded from the ignored `.env` file in development. No SQLite fallback is configured. Local PostgreSQL runs through Docker Compose with a named data volume.

## Inventory access and deletion

Inventory list and detail views allow the three application roles. Create and edit views allow administrators and staff. Deletion is administrator-only; Django's existing `PROTECT` foreign keys prevent deleting categories used by equipment and equipment referenced by loans. Views catch those protected-delete errors and return a useful message without changing the record. Equipment search and filters are combined with ORM querysets, category relations are selected/prefetched to avoid per-row lookups, and equipment listings paginate at 20 rows.
