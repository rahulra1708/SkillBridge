from flask import Flask, render_template, request, redirect, url_for, session, flash, abort
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from functools import wraps
from urllib.parse import urlparse
import sqlite3
import os
import re
import hashlib
import threading
import xml.etree.ElementTree as ET
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError
from datetime import date, datetime, timezone

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-before-deployment")
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE_DIR, "skillbridge.db")
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
ALLOWED_RESUME_EXTENSIONS = {".pdf", ".doc", ".docx"}


def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def valid_http_url(value):
    parsed = urlparse((value or "").strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
            course TEXT DEFAULT '', skills TEXT DEFAULT '', bio TEXT DEFAULT '',
            resume TEXT DEFAULT '', is_admin INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS internships (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
            company TEXT NOT NULL, domain TEXT NOT NULL, location TEXT NOT NULL,
            mode TEXT NOT NULL, stipend TEXT NOT NULL, duration TEXT NOT NULL,
            description TEXT NOT NULL, apply_url TEXT DEFAULT '#'
        );
        CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            internship_id INTEGER NOT NULL, status TEXT DEFAULT 'Applied',
            UNIQUE(user_id, internship_id),
            FOREIGN KEY(user_id) REFERENCES users(id),
            FOREIGN KEY(internship_id) REFERENCES internships(id)
        );
        CREATE TABLE IF NOT EXISTS courses (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
            category TEXT NOT NULL, level TEXT NOT NULL, duration TEXT NOT NULL,
            description TEXT NOT NULL, resource_url TEXT DEFAULT '#'
        );
        CREATE TABLE IF NOT EXISTS progress (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            course_id INTEGER NOT NULL, completed INTEGER DEFAULT 0,
            UNIQUE(user_id, course_id),
            FOREIGN KEY(user_id) REFERENCES users(id),
            FOREIGN KEY(course_id) REFERENCES courses(id)
        );
        CREATE TABLE IF NOT EXISTS feed_sources (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('internship','course')),
            feed_url TEXT NOT NULL UNIQUE, trusted INTEGER NOT NULL DEFAULT 0,
            enabled INTEGER NOT NULL DEFAULT 1, last_sync TEXT DEFAULT '',
            last_status TEXT DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS automation_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, source_id INTEGER,
            started_at TEXT NOT NULL, finished_at TEXT NOT NULL,
            added INTEGER NOT NULL DEFAULT 0, skipped INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL, message TEXT DEFAULT '',
            FOREIGN KEY(source_id) REFERENCES feed_sources(id)
        );
        """)

        # Safe, additive migration for databases from earlier project versions.
        columns = {
            "verification_status": "TEXT DEFAULT 'Pending'",
            "official_source": "TEXT DEFAULT ''",
            "last_verified": "TEXT DEFAULT ''",
            "deadline": "TEXT DEFAULT ''",
            "eligibility": "TEXT DEFAULT ''",
            "required_skills": "TEXT DEFAULT ''",
            "selection_process": "TEXT DEFAULT ''",
            "is_open": "INTEGER DEFAULT 0"
        }
        existing = {row["name"] for row in con.execute("PRAGMA table_info(internships)")}
        for column, definition in columns.items():
            if column not in existing:
                con.execute(f"ALTER TABLE internships ADD COLUMN {column} {definition}")
        for column, definition in {"source_id": "INTEGER", "external_id": "TEXT"}.items():
            if column not in existing:
                con.execute(f"ALTER TABLE internships ADD COLUMN {column} {definition}")
        course_columns = {row["name"] for row in con.execute("PRAGMA table_info(courses)")}
        for column, definition in {"source_id": "INTEGER", "external_id": "TEXT"}.items():
            if column not in course_columns:
                con.execute(f"ALTER TABLE courses ADD COLUMN {column} {definition}")
        con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_internship_feed_item ON internships(source_id, external_id)")
        con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_course_feed_item ON courses(source_id, external_id)")

        if con.execute("SELECT COUNT(*) FROM internships").fetchone()[0] == 0:
            sample_internships = [
                ("Frontend Developer Intern", "BrightLabs", "Web Development", "Bengaluru, India", "Hybrid", "₹8,000–₹12,000/month", "3 months", "Build responsive web pages using HTML, CSS and JavaScript.", "https://example.com/apply"),
                ("Python Developer Intern", "CodeNest", "Software Development", "Remote", "Remote", "₹10,000/month", "2 months", "Work on Python scripts, APIs and small backend features.", "https://example.com/apply"),
                ("AI Research Intern", "NeuralSpring", "Artificial Intelligence", "Bengaluru, India", "On-site", "₹12,000/month", "4 months", "Explore machine learning datasets and practical AI prototypes.", "https://example.com/apply"),
                ("UI/UX Design Intern", "PixelCraft", "Design", "Remote", "Remote", "Unpaid", "2 months", "Create wireframes and prototypes and improve product experiences.", "https://example.com/apply"),
                ("Data Analyst Intern", "InsightWorks", "Data Analytics", "Mysuru, India", "Hybrid", "₹7,000/month", "3 months", "Use spreadsheets, SQL and Python to prepare reports.", "https://example.com/apply"),
                ("Cybersecurity Intern", "SecureStack", "Cybersecurity", "Remote", "Remote", "₹5,000/month", "2 months", "Learn security fundamentals in a safe lab environment.", "https://example.com/apply")
            ]
            con.executemany("""INSERT INTO internships
                (title,company,domain,location,mode,stipend,duration,description,apply_url)
                VALUES(?,?,?,?,?,?,?,?,?)""", sample_internships)

        if con.execute("SELECT COUNT(*) FROM courses").fetchone()[0] == 0:
            sample_courses = [
                ("HTML & CSS Foundations", "Web Development", "Beginner", "4 hours", "Learn semantic HTML, styling, layouts and responsive design.", "https://developer.mozilla.org/en-US/docs/Learn"),
                ("JavaScript Essentials", "Programming", "Beginner", "6 hours", "Understand variables, functions, arrays and DOM events.", "https://javascript.info/"),
                ("Python for Beginners", "Programming", "Beginner", "8 hours", "Start with Python syntax, conditions, loops and functions.", "https://docs.python.org/3/tutorial/"),
                ("Introduction to Machine Learning", "Artificial Intelligence", "Intermediate", "5 hours", "Explore supervised learning and model evaluation.", "https://developers.google.com/machine-learning"),
                ("Resume & Interview Basics", "Career Skills", "Beginner", "2 hours", "Prepare a clear resume and practise interview questions.", "https://www.ncs.gov.in/")
            ]
            con.executemany("""INSERT INTO courses
                (title,category,level,duration,description,resource_url)
                VALUES(?,?,?,?,?,?)""", sample_courses)

        if not con.execute("SELECT 1 FROM users WHERE email=?", ("admin@skillbridge.local",)).fetchone():
            con.execute(
                "INSERT INTO users(name,email,password,is_admin) VALUES(?,?,?,1)",
                ("SkillBridge Admin", "admin@skillbridge.local",
                 generate_password_hash("Admin@123"))
            )


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("is_admin"):
            flash("Admin access is required.", "warning")
            return redirect(url_for("dashboard"))
        return fn(*args, **kwargs)
    return wrapper


@app.context_processor
def inject_user():
    return {
        "current_user": session.get("name"),
        "is_admin": session.get("is_admin", False)
    }


@app.route("/")
def index():
    with db() as con:
        internships = con.execute("""
            SELECT * FROM internships
            WHERE verification_status='Verified' AND is_open=1
              AND (deadline='' OR deadline IS NULL OR deadline>=date('now'))
            ORDER BY id DESC LIMIT 3
        """).fetchall()
        courses = con.execute("SELECT * FROM courses ORDER BY id LIMIT 3").fetchall()
    return render_template("index.html", internships=internships, courses=courses)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        course = request.form.get("course", "").strip()
        if not name or not email or len(password) < 6:
            flash("Enter your name, a valid email and a password of at least 6 characters.", "danger")
        else:
            try:
                with db() as con:
                    con.execute(
                        "INSERT INTO users(name,email,password,course) VALUES(?,?,?,?)",
                        (name, email, generate_password_hash(password), course)
                    )
                flash("Account created. Please log in.", "success")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("That email is already registered.", "danger")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        with db() as con:
            user = con.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and check_password_hash(user["password"], request.form.get("password", "")):
            session.clear()
            session.update(
                user_id=user["id"],
                name=user["name"],
                is_admin=bool(user["is_admin"])
            )
            return redirect(url_for("admin") if user["is_admin"] else url_for("dashboard"))
        flash("Incorrect email or password.", "danger")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("index"))


@app.route("/dashboard")
@login_required
def dashboard():
    with db() as con:
        user = con.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
        applications = con.execute("""
            SELECT a.status,i.title,i.company,i.location
            FROM applications a JOIN internships i ON i.id=a.internship_id
            WHERE a.user_id=? ORDER BY a.id DESC
        """, (session["user_id"],)).fetchall()
        done = con.execute(
            "SELECT COUNT(*) FROM progress WHERE user_id=? AND completed=1",
            (session["user_id"],)
        ).fetchone()[0]
        total = con.execute(
            "SELECT COUNT(*) FROM progress WHERE user_id=?",
            (session["user_id"],)
        ).fetchone()[0]
    return render_template("dashboard.html", user=user, applications=applications, done=done, total=total)


@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    with db() as con:
        if request.method == "POST":
            resume = request.files.get("resume")
            resume_name = None
            if resume and resume.filename:
                safe_name = secure_filename(resume.filename)
                extension = os.path.splitext(safe_name)[1].lower()
                if extension not in ALLOWED_RESUME_EXTENSIONS:
                    flash("Upload a PDF or Word document.", "danger")
                    return redirect(url_for("profile"))
                resume_name = f"{session['user_id']}_{safe_name}"
                resume.save(os.path.join(app.config["UPLOAD_FOLDER"], resume_name))
            con.execute("""
                UPDATE users SET course=?,skills=?,bio=?,resume=COALESCE(?,resume)
                WHERE id=?
            """, (
                request.form.get("course", "").strip(),
                request.form.get("skills", "").strip(),
                request.form.get("bio", "").strip(),
                resume_name,
                session["user_id"]
            ))
            flash("Profile updated successfully.", "success")
            return redirect(url_for("profile"))
        user = con.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    return render_template("profile.html", user=user)


def public_internship_filter():
    return """verification_status='Verified' AND is_open=1
              AND (deadline='' OR deadline IS NULL OR deadline>=date('now'))"""


@app.route("/internships")
def internships():
    q = request.args.get("q", "").strip()
    domain = request.args.get("domain", "").strip()
    mode = request.args.get("mode", "").strip()
    sql = f"SELECT * FROM internships WHERE {public_internship_filter()}"
    params = []
    if q:
        sql += " AND (title LIKE ? OR company LIKE ? OR location LIKE ?)"
        params.extend([f"%{q}%"] * 3)
    if domain:
        sql += " AND domain=?"
        params.append(domain)
    if mode:
        sql += " AND mode=?"
        params.append(mode)
    with db() as con:
        rows = con.execute(sql + " ORDER BY id DESC", params).fetchall()
        domains = [r["domain"] for r in con.execute(
            "SELECT DISTINCT domain FROM internships WHERE verification_status='Verified' AND is_open=1 ORDER BY domain"
        )]
    return render_template(
        "internships.html", internships=rows, domains=domains,
        q=q, selected_domain=domain, selected_mode=mode
    )


@app.route("/internship/<int:internship_id>")
def internship_detail(internship_id):
    with db() as con:
        item = con.execute(
            f"SELECT * FROM internships WHERE id=? AND {public_internship_filter()}",
            (internship_id,)
        ).fetchone()
        applied = False
        if item and session.get("user_id"):
            applied = bool(con.execute(
                "SELECT 1 FROM applications WHERE user_id=? AND internship_id=?",
                (session["user_id"], internship_id)
            ).fetchone())
    if not item:
        return render_template("404.html"), 404
    return render_template("internship_detail.html", item=item, applied=applied)


@app.route("/apply/<int:internship_id>", methods=["POST"])
@login_required
def apply(internship_id):
    with db() as con:
        available = con.execute(
            f"SELECT id FROM internships WHERE id=? AND {public_internship_filter()}",
            (internship_id,)
        ).fetchone()
        if not available:
            abort(404)
        try:
            con.execute(
                "INSERT INTO applications(user_id,internship_id) VALUES(?,?)",
                (session["user_id"], internship_id)
            )
            flash("Application saved in your dashboard. Submit through the employer's official link.", "success")
        except sqlite3.IntegrityError:
            flash("You have already saved this internship.", "warning")
    return redirect(url_for("internship_detail", internship_id=internship_id))


@app.route("/courses")
def courses():
    category = request.args.get("category", "").strip()
    with db() as con:
        rows = con.execute(
            "SELECT * FROM courses WHERE category=? OR ?='' ORDER BY category,title",
            (category, category)
        ).fetchall()
        categories = [r["category"] for r in con.execute(
            "SELECT DISTINCT category FROM courses ORDER BY category"
        )]
        completed = set()
        if session.get("user_id"):
            completed = {
                r["course_id"] for r in con.execute(
                    "SELECT course_id FROM progress WHERE user_id=? AND completed=1",
                    (session["user_id"],)
                )
            }
    return render_template(
        "courses.html", courses=rows, categories=categories,
        selected=category, completed=completed
    )


@app.route("/course/<int:course_id>/complete", methods=["POST"])
@login_required
def complete_course(course_id):
    with db() as con:
        exists = con.execute("SELECT id FROM courses WHERE id=?", (course_id,)).fetchone()
        if not exists:
            abort(404)
        con.execute("""
            INSERT INTO progress(user_id,course_id,completed) VALUES(?,?,1)
            ON CONFLICT(user_id,course_id) DO UPDATE SET completed=1
        """, (session["user_id"], course_id))
    flash("Course marked as completed. Great work!", "success")
    return redirect(url_for("courses"))


@app.route("/admin", methods=["GET", "POST"])
@login_required
@admin_required
def admin():
    with db() as con:
        if request.method == "POST":
            kind = request.form.get("kind", "")

            if kind == "internship":
                required = ["title", "company", "domain", "location", "duration", "description", "official_source"]
                if any(not request.form.get(field, "").strip() for field in required):
                    flash("Complete all required internship fields.", "danger")
                elif not valid_http_url(request.form.get("official_source")):
                    flash("Official source must be a valid http:// or https:// URL.", "danger")
                else:
                    apply_url = request.form.get("apply_url", "").strip() or request.form["official_source"].strip()
                    if not valid_http_url(apply_url):
                        flash("Application URL must be a valid http:// or https:// URL.", "danger")
                        return redirect(url_for("admin"))
                    con.execute("""
                        INSERT INTO internships(
                            title,company,domain,location,mode,stipend,duration,
                            description,apply_url,official_source,deadline,eligibility,
                            required_skills,selection_process,verification_status,is_open
                        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,'Pending',0)
                    """, (
                        request.form["title"].strip(), request.form["company"].strip(),
                        request.form["domain"].strip(), request.form["location"].strip(),
                        request.form.get("mode", "Remote"), request.form.get("stipend", "").strip(),
                        request.form["duration"].strip(), request.form["description"].strip(),
                        apply_url, request.form["official_source"].strip(),
                        request.form.get("deadline", ""), request.form.get("eligibility", "").strip(),
                        request.form.get("required_skills", "").strip(),
                        request.form.get("selection_process", "").strip()
                    ))
                    flash("Internship added and sent for admin verification.", "success")

            elif kind == "course":
                values = [request.form.get(k, "").strip() for k in
                          ["title", "category", "level", "duration", "description", "resource_url"]]
                if not all(values):
                    flash("Complete all learning-resource fields.", "danger")
                elif not valid_http_url(values[5]):
                    flash("Resource URL must be a valid http:// or https:// URL.", "danger")
                else:
                    con.execute("""
                        INSERT INTO courses(title,category,level,duration,description,resource_url)
                        VALUES(?,?,?,?,?,?)
                    """, values)
                    flash("Learning resource added.", "success")

            elif kind in {"verify", "reject", "reopen", "close"}:
                try:
                    internship_id = int(request.form.get("internship_id", "0"))
                except ValueError:
                    internship_id = 0
                item = con.execute(
                    "SELECT * FROM internships WHERE id=?", (internship_id,)
                ).fetchone()
                if not item:
                    flash("Internship listing not found.", "danger")
                elif kind == "verify":
                    source = request.form.get("official_source", "").strip() or item["official_source"]
                    if not valid_http_url(source):
                        flash("Add a valid official company source before verifying this listing.", "danger")
                    else:
                        con.execute("""
                            UPDATE internships SET official_source=?,verification_status='Verified',
                                is_open=1,last_verified=date('now')
                            WHERE id=?
                        """, (source, internship_id))
                        flash("Internship verified and published.", "success")
                elif kind == "reject":
                    con.execute("""
                        UPDATE internships SET verification_status='Rejected',is_open=0
                        WHERE id=?
                    """, (internship_id,))
                    flash("Internship rejected and hidden from students.", "success")
                elif kind == "close":
                    con.execute("UPDATE internships SET is_open=0 WHERE id=?", (internship_id,))
                    flash("Internship closed.", "success")
                elif kind == "reopen":
                    if item["verification_status"] == "Verified":
                        con.execute("UPDATE internships SET is_open=1 WHERE id=?", (internship_id,))
                        flash("Verified internship reopened.", "success")
                    else:
                        flash("Only verified listings can be reopened.", "warning")
            else:
                flash("Unknown admin action.", "danger")
            return redirect(url_for("admin"))

        users_count = con.execute("SELECT COUNT(*) FROM users WHERE is_admin=0").fetchone()[0]
        apps_count = con.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
        listings_count = con.execute("SELECT COUNT(*) FROM internships").fetchone()[0]
        courses_count = con.execute("SELECT COUNT(*) FROM courses").fetchone()[0]
        pending_internships = con.execute("""
            SELECT * FROM internships WHERE verification_status='Pending' ORDER BY id DESC
        """).fetchall()
        verified_internships = con.execute("""
            SELECT * FROM internships WHERE verification_status='Verified' ORDER BY id DESC
        """).fetchall()
        rejected_internships = con.execute("""
            SELECT * FROM internships WHERE verification_status='Rejected' ORDER BY id DESC
        """).fetchall()

    return render_template(
        "admin.html", users=users_count, apps=apps_count,
        listings=listings_count, courses_count=courses_count,
        pending_internships=pending_internships,
        verified_internships=verified_internships,
        rejected_internships=rejected_internships
    )


def _xml_text(node, names):
    """Return the first matching RSS/Atom child text, ignoring XML namespaces."""
    for child in list(node):
        tag = child.tag.rsplit("}", 1)[-1].lower()
        if tag in names:
            if tag == "link" and child.attrib.get("href"):
                return child.attrib["href"].strip()
            return " ".join("".join(child.itertext()).split())
    return ""


def parse_feed(xml_bytes):
    root = ET.fromstring(xml_bytes)
    entries = []
    for node in root.iter():
        if node.tag.rsplit("}", 1)[-1].lower() in {"item", "entry"}:
            title = _xml_text(node, {"title"})
            link = _xml_text(node, {"link"})
            if not link:
                for child in list(node):
                    if child.tag.rsplit("}", 1)[-1].lower() == "link" and child.attrib.get("href"):
                        link = child.attrib["href"].strip()
                        break
            description = _xml_text(node, {"description", "summary", "content", "encoded"})
            guid = _xml_text(node, {"guid", "id"}) or link or title
            if title and link and valid_http_url(link):
                # Keep descriptions readable and avoid storing raw markup.
                description = re.sub(r"<[^>]+>", " ", description)
                description = " ".join(description.split())[:5000]
                entries.append({"title": title[:250], "link": link, "description": description,
                                "external_id": hashlib.sha256(guid.encode("utf-8")).hexdigest()})
    return entries


def sync_source(source_id):
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    added = skipped = 0
    try:
        with db() as con:
            source = con.execute("SELECT * FROM feed_sources WHERE id=? AND enabled=1", (source_id,)).fetchone()
        if not source:
            return {"added": 0, "skipped": 0, "status": "Skipped", "message": "Source is disabled or missing."}
        if not source["trusted"]:
            return {"added": 0, "skipped": 0, "status": "Skipped", "message": "Source is not marked trusted; nothing was published."}
        req = Request(source["feed_url"], headers={"User-Agent": "SkillBridgeFeedBot/1.0 (+administrator-configured RSS/Atom reader)", "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml"})
        with urlopen(req, timeout=20) as response:
            payload = response.read(2_000_000)
        entries = parse_feed(payload)
        if not entries:
            raise ValueError("No usable RSS/Atom entries found. Check that this is a supported feed URL.")
        with db() as con:
            for entry in entries:
                if source["kind"] == "internship":
                    exists = con.execute("SELECT 1 FROM internships WHERE source_id=? AND external_id=?", (source_id, entry["external_id"])).fetchone()
                    if exists:
                        skipped += 1
                        continue
                    description = entry["description"] or f"Imported from the configured feed: {source['name']}"
                    con.execute("""INSERT INTO internships
                        (title,company,domain,location,mode,stipend,duration,description,apply_url,
                         official_source,verification_status,last_verified,is_open,source_id,external_id)
                        VALUES(?,?,?,?,?,?,?,?,?,?, 'Verified',date('now'),1,?,?)""",
                        (entry["title"], source["name"], "General", "See official listing", "Remote",
                         "Not specified", "See listing", description, entry["link"], source["feed_url"],
                         source_id, entry["external_id"]))
                else:
                    exists = con.execute("SELECT 1 FROM courses WHERE source_id=? AND external_id=?", (source_id, entry["external_id"])).fetchone()
                    if exists:
                        skipped += 1
                        continue
                    description = entry["description"] or f"Imported from the configured feed: {source['name']}"
                    con.execute("""INSERT INTO courses(title,category,level,duration,description,resource_url,source_id,external_id)
                        VALUES(?,?, 'All levels','Self-paced',?,?,?,?)""",
                        (entry["title"], source["name"], description, entry["link"], source_id, entry["external_id"]))
                added += 1
            finished = datetime.now(timezone.utc).isoformat(timespec="seconds")
            message = f"Processed {len(entries)} feed entries."
            con.execute("UPDATE feed_sources SET last_sync=?,last_status=? WHERE id=?", (finished, f"Success: {added} new, {skipped} duplicates", source_id))
            con.execute("INSERT INTO automation_runs(source_id,started_at,finished_at,added,skipped,status,message) VALUES(?,?,?,?,?,?,?)",
                        (source_id, started, finished, added, skipped, "Success", message))
        return {"added": added, "skipped": skipped, "status": "Success", "message": message}
    except Exception as exc:
        finished = datetime.now(timezone.utc).isoformat(timespec="seconds")
        message = str(exc)[:500]
        with db() as con:
            con.execute("UPDATE feed_sources SET last_sync=?,last_status=? WHERE id=?", (finished, f"Error: {message}", source_id))
            con.execute("INSERT INTO automation_runs(source_id,started_at,finished_at,added,skipped,status,message) VALUES(?,?,?,?,?,?,?)",
                        (source_id, started, finished, added, skipped, "Error", message))
        return {"added": added, "skipped": skipped, "status": "Error", "message": message}


def sync_all_sources():
    with db() as con:
        ids = [r["id"] for r in con.execute("SELECT id FROM feed_sources WHERE enabled=1")]
    return [sync_source(source_id) for source_id in ids]


_scheduler = None

def start_automation_scheduler():
    """Start a single in-process six-hour feed sync scheduler."""
    global _scheduler
    if _scheduler is not None:
        return
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
        _scheduler = BackgroundScheduler(daemon=True, timezone="UTC")
        _scheduler.add_job(sync_all_sources, "interval", hours=6, id="skillbridge_feed_sync",
                           max_instances=1, coalesce=True)
        _scheduler.start()
    except ImportError:
        app.logger.warning("APScheduler is not installed; automatic scheduled sync is disabled.")


@app.route("/admin/automation", methods=["GET", "POST"])
@login_required
@admin_required
def automation():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "add_source":
            name = request.form.get("name", "").strip()
            kind = request.form.get("kind", "").strip()
            feed_url = request.form.get("feed_url", "").strip()
            trusted = 1 if request.form.get("trusted") == "on" else 0
            if not name or kind not in {"internship", "course"} or not valid_http_url(feed_url):
                flash("Enter a source name, type and valid HTTPS/HTTP feed URL.", "danger")
            else:
                try:
                    with db() as con:
                        con.execute("INSERT INTO feed_sources(name,kind,feed_url,trusted) VALUES(?,?,?,?)",
                                    (name, kind, feed_url, trusted))
                    flash("Feed source saved. It will be included in the next scheduled sync.", "success")
                except sqlite3.IntegrityError:
                    flash("That feed URL has already been added.", "warning")
        elif action == "sync_now":
            results = sync_all_sources()
            added = sum(x["added"] for x in results)
            errors = sum(x["status"] == "Error" for x in results)
            flash(f"Sync finished: {added} new items; {errors} source errors.", "success" if not errors else "warning")
        elif action == "toggle_source":
            try:
                source_id = int(request.form.get("source_id", "0"))
            except ValueError:
                source_id = 0
            with db() as con:
                con.execute("UPDATE feed_sources SET enabled=CASE enabled WHEN 1 THEN 0 ELSE 1 END WHERE id=?", (source_id,))
            flash("Feed source status updated.", "success")
        return redirect(url_for("automation"))
    with db() as con:
        sources = con.execute("SELECT * FROM feed_sources ORDER BY id DESC").fetchall()
        runs = con.execute("""SELECT r.*,s.name AS source_name FROM automation_runs r
            LEFT JOIN feed_sources s ON s.id=r.source_id ORDER BY r.id DESC LIMIT 30""").fetchall()
        counts = {
            "internships": con.execute("SELECT COUNT(*) FROM internships WHERE source_id IS NOT NULL").fetchone()[0],
            "courses": con.execute("SELECT COUNT(*) FROM courses WHERE source_id IS NOT NULL").fetchone()[0],
            "sources": con.execute("SELECT COUNT(*) FROM feed_sources WHERE enabled=1").fetchone()[0]
        }
    return render_template("automation.html", sources=sources, runs=runs, counts=counts)


@app.errorhandler(404)
def not_found(error):
    return render_template("404.html"), 404


@app.errorhandler(413)
def file_too_large(error):
    flash("The uploaded file is too large. Maximum size is 5 MB.", "danger")
    return redirect(url_for("profile"))


if __name__ == "__main__":
    init_db()
    start_automation_scheduler()
    # Disable Flask's reloader so the background scheduler is not started twice.
    app.run(debug=os.environ.get("FLASK_DEBUG", "0") == "1", use_reloader=False)
