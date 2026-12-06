# SkillSwap — Learn together

A responsive student skill-exchange app built with Flask, SQLite, HTML, CSS, and vanilla JavaScript. Students can list what they teach and want to learn, discover reciprocal skill matches, connect, and arrange learning sessions.

## Features

- Student registration and login with securely hashed passwords.
- Private student dashboard with skill, connection request, and upcoming-session summaries.
- Add and remove skills in **I can teach** and **I want to learn** lists.
- Smart reciprocal matching: a match is shown when your teach skill is something another student wants to learn, or vice versa.
- Search and explore student profiles and their listed skills.
- Send connection requests; recipients can accept or decline.
- Schedule future learning sessions with accepted connections and mark sessions complete or cancelled.
- Responsive green-and-white interface, server-side form validation, and CSRF checks on form submissions.

## Requirements

- Python 3.10 or later
- pip

## Run locally

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
# macOS / Linux
source .venv/bin/activate
# Windows PowerShell
.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Set a secret key (recommended, especially outside local development)
# macOS / Linux
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
# Windows PowerShell: $env:SECRET_KEY = "your-long-random-secret"

# 4. Start the server
python app.py
```

Open <http://127.0.0.1:5000>, create an account, and add at least one teaching skill and one learning skill to get useful reciprocal matches. The SQLite database is automatically created at `instance/skillswap.sqlite3` on first run. To use Flask's development command instead, run `flask --app app run --debug`.

## Production notes

Set a strong unique `SECRET_KEY`, run behind HTTPS, set `COOKIE_SECURE=1`, and use a production WSGI server (for example, `gunicorn app:app`) rather than Flask's built-in development server. Keep the SQLite database and backups in a persistent, access-controlled location. Do not commit `.env` files or database contents.

## Project layout

```text
.
├── app.py                 # Flask routes, authentication, matching, and persistence
├── schema.sql             # SQLite schema
├── requirements.txt
├── templates/             # Jinja-rendered pages
├── static/css/style.css   # Responsive visual design
├── static/js/main.js      # Small client-side enhancements
└── instance/              # Created automatically; local SQLite database
```
