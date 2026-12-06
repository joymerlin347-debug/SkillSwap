from __future__ import annotations

import os
import re
import secrets
import sqlite3
from datetime import datetime
from functools import wraps
from pathlib import Path
from typing import Callable, TypeVar

from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = Path(__file__).resolve().parent
F = TypeVar("F", bound=Callable)
EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-only-change-this-secret"),
        DATABASE=os.environ.get("DATABASE", str(Path(app.instance_path) / "skillswap.sqlite3")),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0") == "1",
        SQLITE_TIMEOUT=10,
    )
    if test_config:
        app.config.update(test_config)

    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    database = str(app.config["DATABASE"])
    if database != ":memory:":
        Path(database).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)

    def get_db() -> sqlite3.Connection:
        if "db" not in g:
            g.db = sqlite3.connect(database, timeout=app.config["SQLITE_TIMEOUT"])
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
            g.db.execute(f"PRAGMA busy_timeout = {int(app.config['SQLITE_TIMEOUT'] * 1000)}")
        return g.db

    @app.teardown_appcontext
    def close_db(_error: Exception | None = None) -> None:
        db = g.pop("db", None)
        if db is not None:
            if _error is not None:
                db.rollback()
            db.close()

    def init_db() -> None:
        db = get_db()
        db.executescript((BASE_DIR / "schema.sql").read_text(encoding="utf-8"))
        db.commit()

    @app.cli.command("init-db")
    def init_db_command() -> None:
        """Create the SQLite tables if they do not already exist."""
        init_db()

    @app.before_request
    def load_user_and_check_csrf() -> None:
        user_id = session.get("user_id")
        g.user = get_db().execute(
            "SELECT id, name, email, bio FROM users WHERE id = ?", (user_id,)
        ).fetchone() if user_id else None
        if request.method == "POST":
            submitted = request.form.get("csrf_token", "")
            expected = session.get("csrf_token", "")
            if not expected or not secrets.compare_digest(submitted, expected):
                abort(400, description="Your form session expired. Please go back, refresh, and try again.")

    @app.context_processor
    def inject_template_values() -> dict:
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        return {"csrf_token": session["csrf_token"], "current_user": getattr(g, "user", None)}

    def login_required(view: F) -> F:
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not g.user:
                flash("Please sign in to continue.", "info")
                return redirect(url_for("login", next=request.path))
            return view(*args, **kwargs)
        return wrapped  # type: ignore[return-value]

    def clean_text(value: str | None, limit: int = 120) -> str:
        return (value or "").strip()[:limit]

    @app.route("/")
    def index():
        return redirect(url_for("dashboard")) if g.user else render_template("landing.html")

    @app.route("/register", methods=("GET", "POST"))
    def register():
        if g.user:
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            name = clean_text(request.form.get("name"), 80)
            email = clean_text(request.form.get("email"), 254).lower()
            password = request.form.get("password", "")
            bio = clean_text(request.form.get("bio"), 500)
            if not name or not EMAIL_RE.fullmatch(email) or not 8 <= len(password) <= 128:
                flash("Enter your name, a valid email, and a password between 8 and 128 characters.", "error")
            else:
                db = get_db()
                try:
                    cursor = db.execute(
                        "INSERT INTO users (name, email, password_hash, bio) VALUES (?, ?, ?, ?)",
                        (name, email, generate_password_hash(password), bio),
                    )
                    db.commit()
                    session.clear()
                    session["user_id"] = cursor.lastrowid
                    session["csrf_token"] = secrets.token_urlsafe(32)
                    flash("Welcome to SkillSwap! Add a skill you can teach or want to learn.", "success")
                    return redirect(url_for("dashboard"))
                except sqlite3.IntegrityError:
                    db.rollback()
                    flash("An account with that email already exists. Try signing in.", "error")
        return render_template("register.html")

    @app.route("/login", methods=("GET", "POST"))
    def login():
        if g.user:
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            email = clean_text(request.form.get("email"), 254).lower()
            user = get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
            if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
                session.clear()
                session["user_id"] = user["id"]
                session["csrf_token"] = secrets.token_urlsafe(32)
                flash(f"Good to see you, {user['name']}!", "success")
                next_url = request.args.get("next", "")
                return redirect(next_url if next_url.startswith("/") and not next_url.startswith("//") else url_for("dashboard"))
            flash("Email or password wasn't recognized.", "error")
        return render_template("login.html")

    @app.post("/logout")
    @login_required
    def logout():
        session.clear()
        flash("You are signed out.", "success")
        return redirect(url_for("index"))

    @app.route("/dashboard")
    @login_required
    def dashboard():
        db = get_db()
        my_skills = db.execute(
            "SELECT * FROM skills WHERE user_id = ? ORDER BY created_at DESC", (g.user["id"],)
        ).fetchall()
        requests_count = db.execute(
            "SELECT count(*) FROM connections WHERE recipient_id = ? AND status = 'pending'",
            (g.user["id"],),
        ).fetchone()[0]
        upcoming = db.execute(
            "SELECT ls.*, u.name AS partner_name FROM learning_sessions ls "
            "JOIN users u ON u.id = CASE WHEN ls.host_id = ? THEN ls.guest_id ELSE ls.host_id END "
            "WHERE (ls.host_id = ? OR ls.guest_id = ?) AND ls.status = 'scheduled' "
            "ORDER BY ls.starts_at LIMIT 3",
            (g.user["id"], g.user["id"], g.user["id"]),
        ).fetchall()
        all_matches = find_matches(db, g.user["id"])
        return render_template(
            "dashboard.html", skills=my_skills, requests_count=requests_count,
            match_count=len(all_matches), upcoming=upcoming, matches=all_matches[:3],
        )

    def find_matches(db: sqlite3.Connection, user_id: int) -> list[dict]:
        mine = db.execute("SELECT name, mode FROM skills WHERE user_id = ?", (user_id,)).fetchall()
        teach = {row["name"].casefold() for row in mine if row["mode"] == "teach"}
        learn = {row["name"].casefold() for row in mine if row["mode"] == "learn"}
        candidates = db.execute(
            "SELECT u.id, u.name, u.bio, s.name AS skill, s.mode FROM users u "
            "JOIN skills s ON s.user_id = u.id WHERE u.id != ? ORDER BY u.name COLLATE NOCASE",
            (user_id,),
        ).fetchall()
        grouped: dict[int, dict] = {}
        for row in candidates:
            key = row["skill"].casefold()
            reciprocal = (row["mode"] == "learn" and key in teach) or (row["mode"] == "teach" and key in learn)
            if reciprocal:
                match = grouped.setdefault(
                    row["id"], {"id": row["id"], "name": row["name"], "bio": row["bio"], "skills": set()}
                )
                match["skills"].add(row["skill"])
        results = []
        for match in grouped.values():
            existing = db.execute(
                "SELECT status FROM connections WHERE (requester_id = ? AND recipient_id = ?) "
                "OR (requester_id = ? AND recipient_id = ?)",
                (user_id, match["id"], match["id"], user_id),
            ).fetchone()
            match["skills"] = sorted(match["skills"])
            match["connection_status"] = existing["status"] if existing else None
            results.append(match)
        return results

    @app.route("/skills", methods=("GET", "POST"))
    @login_required
    def skills():
        db = get_db()
        if request.method == "POST":
            name = clean_text(request.form.get("name"), 80)
            mode = request.form.get("mode", "")
            category = clean_text(request.form.get("category"), 50) or "General"
            description = clean_text(request.form.get("description"), 240)
            if not name or mode not in ("teach", "learn"):
                flash("Add a skill name and choose whether you can teach it or want to learn it.", "error")
            else:
                try:
                    db.execute(
                        "INSERT INTO skills (user_id, name, mode, category, description) VALUES (?, ?, ?, ?, ?)",
                        (g.user["id"], name, mode, category, description),
                    )
                    db.commit()
                    flash(f"{name} added to your skills.", "success")
                    return redirect(url_for("skills"))
                except sqlite3.IntegrityError:
                    db.rollback()
                    flash("That skill is already on your list in this category.", "error")
        rows = db.execute(
            "SELECT * FROM skills WHERE user_id = ? ORDER BY created_at DESC", (g.user["id"],)
        ).fetchall()
        return render_template("skills.html", skills=rows)

    @app.post("/skills/<int:skill_id>/delete")
    @login_required
    def delete_skill(skill_id: int):
        db = get_db()
        db.execute("DELETE FROM skills WHERE id = ? AND user_id = ?", (skill_id, g.user["id"]))
        db.commit()
        flash("Skill removed from your profile.", "success")
        return redirect(url_for("skills"))

    @app.route("/matches")
    @login_required
    def matches():
        return render_template("matches.html", matches=find_matches(get_db(), g.user["id"]))

    @app.route("/explore")
    @login_required
    def explore():
        query = clean_text(request.args.get("q"), 80)
        db = get_db()
        sql = (
            "SELECT u.id, u.name, u.bio, group_concat(DISTINCT s.name) AS skills FROM users u "
            "LEFT JOIN skills s ON s.user_id = u.id WHERE u.id != ?"
        )
        args: list = [g.user["id"]]
        if query:
            sql += " AND (u.name LIKE ? OR u.bio LIKE ? OR s.name LIKE ?)"
            args.extend([f"%{query}%"] * 3)
        sql += " GROUP BY u.id ORDER BY u.name COLLATE NOCASE"
        people = db.execute(sql, args).fetchall()
        return render_template("explore.html", people=people, query=query)

    @app.route("/connections")
    @login_required
    def connections():
        db = get_db()
        incoming = db.execute(
            "SELECT c.id, c.status, c.created_at, u.id AS user_id, u.name, u.bio "
            "FROM connections c JOIN users u ON u.id = c.requester_id "
            "WHERE c.recipient_id = ? ORDER BY c.created_at DESC", (g.user["id"],)
        ).fetchall()
        outgoing = db.execute(
            "SELECT c.id, c.status, c.created_at, u.id AS user_id, u.name, u.bio "
            "FROM connections c JOIN users u ON u.id = c.recipient_id "
            "WHERE c.requester_id = ? ORDER BY c.created_at DESC", (g.user["id"],)
        ).fetchall()
        accepted = db.execute(
            "SELECT c.id, u.id AS user_id, u.name, u.bio FROM connections c "
            "JOIN users u ON u.id = CASE WHEN c.requester_id = ? THEN c.recipient_id ELSE c.requester_id END "
            "WHERE (c.requester_id = ? OR c.recipient_id = ?) AND c.status = 'accepted'",
            (g.user["id"], g.user["id"], g.user["id"]),
        ).fetchall()
        return render_template("connections.html", incoming=incoming, outgoing=outgoing, accepted=accepted)

    @app.post("/connections/request/<int:target_id>")
    @login_required
    def request_connection(target_id: int):
        if target_id == g.user["id"]:
            abort(400)
        db = get_db()
        if not db.execute("SELECT id FROM users WHERE id = ?", (target_id,)).fetchone():
            abort(404)
        existing = db.execute(
            "SELECT id, status FROM connections WHERE (requester_id = ? AND recipient_id = ?) "
            "OR (requester_id = ? AND recipient_id = ?)",
            (g.user["id"], target_id, target_id, g.user["id"]),
        ).fetchone()
        if existing:
            flash("A connection request or connection already exists between you.", "info")
        else:
            try:
                db.execute(
                    "INSERT INTO connections (requester_id, recipient_id) VALUES (?, ?)",
                    (g.user["id"], target_id),
                )
                db.commit()
                flash("Connection request sent.", "success")
            except sqlite3.IntegrityError:
                db.rollback()
                flash("A connection request or connection already exists between you.", "info")
        referrer = request.referrer or ""
        return redirect(referrer if referrer.startswith("/") and not referrer.startswith("//") else url_for("connections"))

    @app.post("/connections/<int:connection_id>/<action>")
    @login_required
    def respond_connection(connection_id: int, action: str):
        if action not in ("accept", "decline"):
            abort(404)
        status = "accepted" if action == "accept" else "declined"
        db = get_db()
        cursor = db.execute(
            "UPDATE connections SET status = ? WHERE id = ? AND recipient_id = ? AND status = 'pending'",
            (status, connection_id, g.user["id"]),
        )
        db.commit()
        if cursor.rowcount:
            flash("Connection accepted." if action == "accept" else "Request declined.", "success" if action == "accept" else "info")
        else:
            flash("That request is no longer available.", "error")
        return redirect(url_for("connections"))

    @app.route("/sessions", methods=("GET", "POST"))
    @login_required
    def learning_sessions():
        db = get_db()
        if request.method == "POST":
            partner_id = request.form.get("partner_id", type=int)
            title = clean_text(request.form.get("title"), 120)
            starts_at = clean_text(request.form.get("starts_at"), 35)
            connection = db.execute(
                "SELECT id FROM connections WHERE status = 'accepted' AND "
                "((requester_id = ? AND recipient_id = ?) OR (requester_id = ? AND recipient_id = ?))",
                (g.user["id"], partner_id, partner_id, g.user["id"]),
            ).fetchone() if partner_id else None
            try:
                parsed = datetime.fromisoformat(starts_at)
                now = datetime.now(parsed.tzinfo) if parsed.tzinfo else datetime.now()
                if parsed <= now:
                    parsed = None
            except (ValueError, TypeError, OverflowError):
                parsed = None
            if not connection or not title or not parsed:
                flash("Choose a connected student, enter a session topic, and pick a future date and time.", "error")
            else:
                normalized_time = parsed.replace(tzinfo=None).strftime("%Y-%m-%d %H:%M")
                db.execute(
                    "INSERT INTO learning_sessions (connection_id, host_id, guest_id, title, starts_at) VALUES (?, ?, ?, ?, ?)",
                    (connection["id"], g.user["id"], partner_id, title, normalized_time),
                )
                db.commit()
                flash("Learning session scheduled!", "success")
                return redirect(url_for("learning_sessions"))
        sessions = db.execute(
            "SELECT ls.*, host.name AS host_name, guest.name AS guest_name FROM learning_sessions ls "
            "JOIN users host ON host.id = ls.host_id JOIN users guest ON guest.id = ls.guest_id "
            "WHERE ls.host_id = ? OR ls.guest_id = ? "
            "ORDER BY CASE WHEN ls.status = 'scheduled' THEN 0 ELSE 1 END, ls.starts_at",
            (g.user["id"], g.user["id"]),
        ).fetchall()
        partners = db.execute(
            "SELECT u.id, u.name FROM connections c "
            "JOIN users u ON u.id = CASE WHEN c.requester_id = ? THEN c.recipient_id ELSE c.requester_id END "
            "WHERE (c.requester_id = ? OR c.recipient_id = ?) AND c.status = 'accepted' ORDER BY u.name",
            (g.user["id"], g.user["id"], g.user["id"]),
        ).fetchall()
        return render_template("sessions.html", sessions=sessions, partners=partners)

    @app.post("/sessions/<int:session_id>/<action>")
    @login_required
    def update_session(session_id: int, action: str):
        if action not in ("complete", "cancel"):
            abort(404)
        status = "completed" if action == "complete" else "cancelled"
        db = get_db()
        cursor = db.execute(
            "UPDATE learning_sessions SET status = ? WHERE id = ? AND (host_id = ? OR guest_id = ?) AND status = 'scheduled'",
            (status, session_id, g.user["id"], g.user["id"]),
        )
        db.commit()
        flash("Session updated." if cursor.rowcount else "That session is no longer available.", "success" if cursor.rowcount else "error")
        return redirect(url_for("learning_sessions"))

    @app.errorhandler(400)
    def bad_request(error):
        return render_template("error.html", code=400, message=getattr(error, "description", "That request could not be completed.")), 400

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("error.html", code=404, message="We couldn't find the page you requested."), 404

    with app.app_context():
        init_db()
    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG", "0") == "1")
