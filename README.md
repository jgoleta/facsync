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
```

This version does not include the automated test suite or its test settings.
The system check does not establish that live external integrations work correctly.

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

Gemini settings, including `GEMINI_MODEL`, are documented in `.env.example`.

Daily check-in absence overrides use a separate midnight deadline. Apply migrations
before starting the updated app (`python manage.py migrate`). Answering Yes or
reaching the deadline restores the saved manual/automatic mode; explicitly saving
a status or choosing Enable automatic status cancels the daily absence early.
Disable automatic status holds the currently displayed status as a manual status.

The existing authenticated `POST /faculty/internal/automatic-status/` worker also
deletes up to 100 announcements per run once their expiry is at least 60 days old.
Configure an external scheduler to call this endpoint regularly with
`Authorization: Bearer <STATUS_SCHEDULER_SECRET>`. The endpoint requires
`AUTOMATIC_STATUS_EMAIL_QUEUE_ENABLED=True` and configured email transport.
If this worker is not enabled, schedule `python manage.py cleanup_announcements`
instead (each run deletes up to 100 eligible announcements). Deletion happens on
the next successful run after the retention deadline; an existing backlog may
take several runs. No scheduled invocation is configured by `vercel.json`.
