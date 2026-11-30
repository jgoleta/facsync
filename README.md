# FacSync

FacSync is a real-time faculty availability and consultation scheduling system
pilot-tested at Ateneo de Naga University. It provides public faculty availability,
consultation booking, walk-in queues, notifications, schedule management, and
Google Calendar integration.

## Applications

- `apps/core` - shared accounts, notifications, announcements, email, and UI code
- `apps/faculty` - faculty dashboards, schedules, consultations, and calendar sync
- `apps/students` - faculty discovery, read-only calendars, booking, and queues
- `apps/depthead` - Department Head and College Head monitoring and analytics for assigned departments
- `apps/schooladmin` - school-scoped School Admin management
- `apps/systemadmin` - platform Super Admin school onboarding and recovery

The platform administrator role is `systemadmin`. School administrators use the
`schooladmin` role and the `apps/schooladmin` application; existing `superadmin`
records remain accepted during the migration for compatibility.

See [docs/project_structure.md](docs/project_structure.md) for detailed file
placement and naming conventions.

## Setup

Run these commands from the repository root in PowerShell:

```powershell
python -m venv venv
.\venv\Scripts\Activate
python -m pip install -r requirements-dev.txt
```

Development settings require Django Debug Toolbar, which is included in
`requirements-dev.txt` along with the production dependencies.

If `.env` does not already exist, copy `.env.example` to `.env`. Fill in the
PostgreSQL connection values before running migrations. Configure the Google,
email, Gemini, and Supabase values for the integrations you use. Never commit
`.env` or production credentials.

The following commands migrate and start the application using the configured
PostgreSQL database:

```powershell
python manage.py migrate
python manage.py runserver
```

## Verification

```powershell
python manage.py check
python manage.py test --settings=config.settings.test
```

The test settings use an isolated in-memory SQLite database and never connect
to the configured PostgreSQL database.

Browser checks are opt-in and require Playwright and Chromium in addition to
the development dependencies:

```powershell
python -m pip install playwright
python -m playwright install chromium
$env:DEPARTMENT_BROWSER_TESTS = '1'
python manage.py test --settings=config.settings.test
Remove-Item Env:DEPARTMENT_BROWSER_TESTS
```

The environment flag enables the browser checks alongside the rest of the suite.
Local tests do not establish that live external integrations work correctly.

## Settings and deployment

Entry points default to `config.settings.development`. Select another settings
module with `DJANGO_SETTINGS_MODULE` or Django's `--settings` option.
The server entry points are `config.wsgi:application` and
`config.asgi:application`.

Production uses `config.settings.production` and the dependencies in
`requirements.txt` (also listed in `pyproject.toml`). Production settings disable
debug output and enable secure cookies, HTTPS redirects, and HSTS. In addition
to the database and integration configuration, supply `SECRET_KEY`,
`ALLOWED_HOSTS` (comma-separated hostnames), `CSRF_TRUSTED_ORIGINS`
(comma-separated HTTPS origins), and `SITE_URL` (the public HTTPS URL).

After supplying production environment values, check the configuration with:

```powershell
python manage.py check --deploy --settings=config.settings.production
```

## Email utility

Run the standalone email utility from the repository root with
`python -m scripts.test_email` so the project packages are importable.

Gemini settings, including `GEMINI_MODEL`, are documented in `.env.example`.
