# SkillSwap — Learn together

SkillSwap is a responsive student skill-exchange platform built with Python, Flask, SQLite, Jinja templates, HTML, CSS, and vanilla JavaScript. Students can share what they can teach, find peers who want to learn it (and vice versa), connect, and schedule learning sessions.

## Features

- Student registration and login with Werkzeug password hashing and server-side validation.
- Authenticated dashboard showing your skills, pending connection requests, upcoming sessions, and a total smart-match count (with up to three suggested profiles).
- Add and remove skills in teach/learn categories; duplicate skill entries are rejected.
- Reciprocal skill matching uses case-insensitive skill names.
- Search and explore student profiles and listed skills.
- Send, accept, and decline connection requests. The database prevents duplicate pair requests in either direction.
- Schedule future sessions with accepted connections and mark them complete or cancelled.
- CSRF token validation for every POST request, parameterized SQL, foreign keys, responsive styling, and small client-side usability enhancements.
- SQLite database created automatically; tables are also available through `flask --app app init-db`.

## Technologies

- Python 3.10+
- Flask 3.1.1 and Jinja2
- SQLite (Python standard library)
- HTML5, CSS3, and vanilla JavaScript
- pytest for automated tests

## Setup and run

```bash
python -m venv .venv
# macOS / Linux
source .venv/bin/activate
# Windows PowerShell
.venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

Set a strong random secret key for local use (keep it private):

```bash
# macOS / Linux
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
# Windows PowerShell
$env:SECRET_KEY = "your-long-random-secret"
```

Start the development server:

```bash
python app.py
```

Visit <http://127.0.0.1:5000>, register two student accounts, add skills, and connect the accounts to try matching and sessions. The default database path is `instance/skillswap.sqlite3`; it is created automatically. Set the `DATABASE` environment variable to use another SQLite file. `.env.example` documents the supported configuration; environment variables are read by the application, and a dotenv package is not required.

## Automated tests

Install dependencies above, then run:

```bash
pytest -q
```

The tests use isolated temporary SQLite files and cover registration/password hashing/validation, login/logout and protected routes, CSRF, skill creation/deletion, reciprocal matches and dashboard totals, explore search, one-direction-only connection pairs, accepted connections, learning-session validation and lifecycle, route rendering, and static asset links.

## Production notes

Do not deploy with the built-in Flask development server. Configure a long, unique `SECRET_KEY`, serve behind HTTPS, and set `COOKIE_SECURE=1`. Use a production WSGI server (for example, Gunicorn) and persistent, access-controlled storage with backups for the SQLite database. Do not commit `.env` files or database contents.

## Project layout

```text
.
├── app.py
├── schema.sql
├── requirements.txt
├── tests/test_app.py
├── templates/
└── static/
```
