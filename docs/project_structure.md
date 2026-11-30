# Project structure

FacSync is organized as a set of role-focused Django applications. Code that is
used by more than one role belongs in `core`; role-specific behavior stays in
its corresponding application.

```text
facsync/
|-- config/
|   |-- settings/          base.py, development.py, production.py
|   |-- urls.py
|   |-- asgi.py
|   `-- wsgi.py
|-- apps/
|   |-- core/              Shared accounts, notifications, and UI utilities
|   |-- faculty/           Faculty workflows and calendar integrations
|   |-- students/          Student browsing and consultation workflows
|   |-- depthead/          Department-head administration and analytics
|   |-- schooladmin/       School Admin management within one school
|   `-- systemadmin/       Platform Super Admin onboarding and recovery
|-- templates/             Shared components and emails; reserved base.html
|-- static/                Shared css/, js/, and images/
|-- docs/                  Project documentation
|-- scripts/               Standalone development utilities
|-- manage.py
|-- requirements.txt
`-- README.md
```

## Application conventions

- Python modules and packages use `snake_case`.
- App-specific templates and static assets remain namespaced by Django application.
- Shared calendar code lives under `static/js/calendar/`.
- Faculty editing code lives under `apps/faculty/static/faculty/js/calendar/`.
- Student read-only calendar code lives under
  `apps/students/static/students/js/calendar/`.
- Faculty domain integrations live under `apps/faculty/services/`.
- Shared notifications live in `templates/components/`; emails retain their
  `emails/` template names. Root `templates/base.html` is an unused placeholder.
- Import application Python code through `apps.<app>`. Django app labels,
  migration dependencies, model references such as `core.User`, and URL
  namespaces such as `faculty:dashboard` retain their original names.
- Existing migrations move with their application; their names and operations
  remain unchanged.

## Settings

`config.settings.base` preserves the original settings values. Development and
production import those values unchanged. Default command and server entry
points select development unless `DJANGO_SETTINGS_MODULE` is already set.

## Verification

Run the Django system check with:

```powershell
.\venv\Scripts\python.exe manage.py check
```

This version does not include automated tests or their isolated test settings.
