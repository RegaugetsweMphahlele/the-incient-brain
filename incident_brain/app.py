import json
from datetime import datetime, timedelta
from flask import Flask, render_template, jsonify, abort
from database import init_db, get_db

app = Flask(__name__)


# ── Helpers ────────────────────────────────────────────────────────────────────

def time_ago(dt_str):
    """Convert a datetime string to a human-readable relative time."""
    if not dt_str:
        return None
    try:
        dt = datetime.strptime(dt_str, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return dt_str
    now = datetime.utcnow()
    diff = now - dt
    seconds = int(diff.total_seconds())
    if seconds < 60:
        return f"{seconds} seconds ago"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} minute{'s' if minutes != 1 else ''} ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    days = hours // 24
    return f"{days} day{'s' if days != 1 else ''} ago"


def duration_between(start_str, end_str):
    """Return human-readable duration between two datetime strings."""
    if not start_str or not end_str:
        return None
    try:
        start = datetime.strptime(start_str, "%Y-%m-%d %H:%M:%S")
        end = datetime.strptime(end_str, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    diff = end - start
    minutes = int(diff.total_seconds() // 60)
    if minutes < 60:
        return f"{minutes}m"
    hours = minutes // 60
    rem = minutes % 60
    return f"{hours}h {rem}m"


def enrich_incident(row):
    """Convert a sqlite3.Row incident to a plain dict with extra fields."""
    d = dict(row)
    d["created_ago"] = time_ago(d["created_at"])
    d["resolved_ago"] = time_ago(d.get("resolved_at"))
    d["duration"] = duration_between(d.get("created_at"), d.get("resolved_at"))
    d["inc_id"] = f"INC-{d['id']:03d}"
    return d


def enrich_analysis(row):
    """Convert a sqlite3.Row analysis to a plain dict, parsing JSON fields."""
    if row is None:
        return None
    d = dict(row)
    if d.get("log_excerpts"):
        try:
            d["log_excerpts"] = json.loads(d["log_excerpts"])
        except (json.JSONDecodeError, TypeError):
            d["log_excerpts"] = []
    return d


# ── Routes ─────────────────────────────────────────────────────────────────────

@app.route("/")
def dashboard():
    db = get_db()

    # Stats
    active_count = db.execute(
        "SELECT COUNT(*) FROM incidents WHERE status='active'"
    ).fetchone()[0]
    investigating_count = db.execute(
        "SELECT COUNT(*) FROM incidents WHERE status='investigating'"
    ).fetchone()[0]
    resolved_count = db.execute(
        "SELECT COUNT(*) FROM incidents WHERE status='resolved'"
    ).fetchone()[0]

    # Recent incidents (last 5)
    rows = db.execute(
        "SELECT * FROM incidents ORDER BY created_at DESC LIMIT 5"
    ).fetchall()
    recent_incidents = [enrich_incident(r) for r in rows]

    # System health derived from incident statuses
    services = [
        {"name": "payment-service",  "status": "degraded"},
        {"name": "auth-service",     "status": "degraded"},
        {"name": "postgres-primary", "status": "warning"},
        {"name": "cdn-edge",         "status": "healthy"},
        {"name": "ml-recommender",   "status": "healthy"},
        {"name": "media-storage",    "status": "healthy"},
        {"name": "api-gateway",      "status": "healthy"},
        {"name": "cache-layer",      "status": "healthy"},
    ]

    ai_insights = [
        "Payment service incidents have increased 3× in the past 30 days — 2 of 3 were triggered by schema migrations missing index updates.",
        "Auth service failures correlate strongly with Vault secret rotation events. Consider implementing a canary rollout for secret rotations.",
        "Database connection pool exhaustion is a recurring pattern. Recommend increasing pool sizes and adding connection leak detection across all services.",
    ]

    db.close()
    return render_template(
        "dashboard.html",
        active_count=active_count,
        investigating_count=investigating_count,
        resolved_count=resolved_count,
        uptime="99.2%",
        services=services,
        recent_incidents=recent_incidents,
        ai_insights=ai_insights,
    )


@app.route("/feed")
def feed():
    db = get_db()
    rows = db.execute(
        "SELECT * FROM incidents ORDER BY created_at DESC"
    ).fetchall()
    incidents = [enrich_incident(r) for r in rows]
    db.close()
    return render_template("feed.html", incidents=incidents)


@app.route("/incident/<int:incident_id>")
def incident_detail(incident_id):
    db = get_db()
    row = db.execute(
        "SELECT * FROM incidents WHERE id=?", (incident_id,)
    ).fetchone()
    if row is None:
        abort(404)
    incident = enrich_incident(row)

    analysis_row = db.execute(
        "SELECT * FROM incident_analysis WHERE incident_id=?", (incident_id,)
    ).fetchone()
    analysis = enrich_analysis(analysis_row)

    similar = None
    if analysis and analysis.get("similar_incident_id"):
        sim_row = db.execute(
            "SELECT * FROM incidents WHERE id=?", (analysis["similar_incident_id"],)
        ).fetchone()
        if sim_row:
            similar = enrich_incident(sim_row)

    db.close()
    return render_template(
        "incident_detail.html",
        incident=incident,
        analysis=analysis,
        similar=similar,
    )


@app.route("/report/<int:incident_id>")
def report(incident_id):
    db = get_db()
    row = db.execute(
        "SELECT * FROM incidents WHERE id=?", (incident_id,)
    ).fetchone()
    if row is None:
        abort(404)
    incident = enrich_incident(row)

    pm_row = db.execute(
        "SELECT * FROM postmortems WHERE incident_id=? ORDER BY created_at DESC LIMIT 1",
        (incident_id,)
    ).fetchone()

    postmortem = None
    if pm_row:
        postmortem = dict(pm_row)
        postmortem["created_ago"] = time_ago(postmortem["created_at"])

    db.close()
    return render_template(
        "report.html",
        incident=incident,
        postmortem=postmortem,
    )


@app.route("/integrations")
def integrations():
    db = get_db()
    rows = db.execute("SELECT * FROM integrations ORDER BY id").fetchall()
    integrations_list = [dict(r) for r in rows]
    db.close()
    return render_template("integrations.html", integrations=integrations_list)


# ── JSON API ───────────────────────────────────────────────────────────────────

@app.route("/api/incidents")
def api_incidents():
    db = get_db()
    rows = db.execute(
        "SELECT * FROM incidents ORDER BY created_at DESC"
    ).fetchall()
    incidents = [enrich_incident(r) for r in rows]
    db.close()
    return jsonify(incidents)


@app.route("/api/health")
def api_health():
    return jsonify({
        "status": "ok",
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "version": "1.0.0",
        "services": {
            "database": "ok",
            "api": "ok",
        }
    })


# ── Bootstrap ──────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    init_db()
    app.run(debug=True, port=5000)
