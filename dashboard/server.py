"""Meta Ads Dashboard — Flask server (local + Vercel).

Reads META_ACCESS_TOKEN, META_AD_ACCOUNT_ID, SECRET_KEY, and DASHBOARD_PASSWORD
from .env (local) or Vercel environment variables (production).

All Graph API calls are server-side; the token never reaches the browser.
All routes require a valid session (password login).

Endpoints:
  GET  /login         → login page
  POST /login         → password check, sets session
  GET  /logout        → clears session
  GET  /              → dashboard (auth required)
  GET  /api/summary   → account-level KPIs
  GET  /api/campaigns → campaign-level breakdown
  GET  /api/daily     → day-by-day trend data

Date range query params:
  preset=last_7d|last_14d|last_30d|last_90d|this_month|last_month
  since=YYYY-MM-DD&until=YYYY-MM-DD  (custom range, overrides preset)
"""

import os
import sys
from functools import wraps
from pathlib import Path

from flask import (Flask, jsonify, redirect, render_template_string,
                   request, send_from_directory, session, url_for)
from dotenv import load_dotenv
import requests as http

load_dotenv(Path(__file__).parent.parent / ".env")

META_TOKEN      = os.getenv("META_ACCESS_TOKEN")
META_ACCOUNT_ID = os.getenv("META_AD_ACCOUNT_ID")
DASHBOARD_PASSWORD = os.getenv("DASHBOARD_PASSWORD", "")
GRAPH_BASE      = "https://graph.facebook.com/v20.0"
VALID_PRESETS   = {"last_7d", "last_14d", "last_30d", "last_90d", "this_month", "last_month"}

STATIC_DIR = Path(__file__).parent / "static"
app = Flask(__name__, static_folder=str(STATIC_DIR))
app.secret_key = os.getenv("SECRET_KEY", "change-me-in-production")


# ── Auth ──────────────────────────────────────────────────────────────────────

def require_auth(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("authenticated"):
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        if request.form.get("password") == DASHBOARD_PASSWORD:
            session["authenticated"] = True
            return redirect(url_for("index"))
        error = "Incorrect password."
    html = (STATIC_DIR / "login.html").read_text()
    if error:
        html = html.replace("<!--ERROR-->", f'<p class="error">{error}</p>')
    return html, (401 if error else 200), {"Content-Type": "text/html"}


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ── Pages ─────────────────────────────────────────────────────────────────────

@app.route("/logo.png")
def logo():
    return send_from_directory(str(STATIC_DIR), "logo.png")


@app.route("/")
@require_auth
def index():
    return send_from_directory(str(STATIC_DIR), "index.html")


# ── Helpers ───────────────────────────────────────────────────────────────────

def date_params() -> dict:
    since = request.args.get("since")
    until = request.args.get("until")
    if since and until:
        return {"time_range": f'{{"since":"{since}","until":"{until}"}}'}
    preset = request.args.get("preset", "last_30d")
    if preset not in VALID_PRESETS:
        preset = "last_30d"
    return {"date_preset": preset}


def extract_roas(d: dict) -> float:
    for item in d.get("purchase_roas", []):
        if item.get("action_type") == "omni_purchase":
            return round(float(item["value"]), 2)
    return 0.0


def graph_get(path: str, params: dict) -> dict:
    params = {**params, "access_token": META_TOKEN}
    resp = http.get(f"{GRAPH_BASE}{path}", params=params, timeout=30)
    resp.raise_for_status()
    return resp.json()


# ── API ───────────────────────────────────────────────────────────────────────

@app.route("/api/summary")
@require_auth
def summary():
    data = graph_get(f"/act_{META_ACCOUNT_ID}/insights", {
        "fields": "spend,impressions,clicks,ctr,cpc,cpm,purchase_roas",
        **date_params(),
    })
    rows = data.get("data", [])
    if not rows:
        return jsonify({"spend": 0, "impressions": 0, "clicks": 0,
                        "ctr": 0, "cpc": 0, "cpm": 0, "roas": 0})
    d = rows[0]
    return jsonify({
        "spend":       round(float(d.get("spend", 0)), 2),
        "impressions": int(d.get("impressions", 0)),
        "clicks":      int(d.get("clicks", 0)),
        "ctr":         round(float(d.get("ctr", 0)), 4),
        "cpc":         round(float(d.get("cpc", 0)), 4),
        "cpm":         round(float(d.get("cpm", 0)), 4),
        "roas":        extract_roas(d),
    })


@app.route("/api/campaigns")
@require_auth
def campaigns():
    data = graph_get(f"/act_{META_ACCOUNT_ID}/insights", {
        "fields": "campaign_name,spend,impressions,clicks,ctr,cpc,cpm,purchase_roas",
        "level": "campaign",
        "limit": 100,
        **date_params(),
    })
    rows = []
    for d in data.get("data", []):
        rows.append({
            "name":        d.get("campaign_name", "—"),
            "spend":       round(float(d.get("spend", 0)), 2),
            "impressions": int(d.get("impressions", 0)),
            "clicks":      int(d.get("clicks", 0)),
            "ctr":         round(float(d.get("ctr", 0)), 4),
            "cpc":         round(float(d.get("cpc", 0)), 4),
            "cpm":         round(float(d.get("cpm", 0)), 4),
            "roas":        extract_roas(d),
        })
    rows.sort(key=lambda x: x["spend"], reverse=True)
    return jsonify(rows)


@app.route("/api/daily")
@require_auth
def daily():
    data = graph_get(f"/act_{META_ACCOUNT_ID}/insights", {
        "fields": "date_start,spend,impressions,clicks",
        "time_increment": 1,
        "limit": 92,
        **date_params(),
    })
    rows = [
        {
            "date":        d["date_start"],
            "spend":       round(float(d.get("spend", 0)), 2),
            "impressions": int(d.get("impressions", 0)),
            "clicks":      int(d.get("clicks", 0)),
        }
        for d in sorted(data.get("data", []), key=lambda x: x["date_start"])
    ]
    return jsonify(rows)


if __name__ == "__main__":
    missing = [v for v in ("META_ACCESS_TOKEN", "META_AD_ACCOUNT_ID") if not os.getenv(v)]
    if missing:
        print(f"ERROR: missing from .env: {', '.join(missing)}", file=sys.stderr)
        sys.exit(1)
    port = int(os.getenv("PORT", 5050))
    print(f"Dashboard → http://localhost:{port}")
    app.run(port=port, debug=False)
