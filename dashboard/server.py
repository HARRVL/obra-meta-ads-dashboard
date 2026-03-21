"""Meta Ads Dashboard — local Flask server.

Reads META_ACCESS_TOKEN and META_AD_ACCOUNT_ID from .env in the repo root.
All Graph API calls are made server-side; the token is never sent to the browser.

Endpoints:
  GET /              → serves static/index.html
  GET /api/summary   → account-level KPIs for selected date range
  GET /api/campaigns → campaign-level breakdown, sorted by spend desc
  GET /api/daily     → day-by-day spend, impressions, clicks for selected range

Date range query params (all endpoints):
  preset=last_7d|last_14d|last_30d|last_90d|this_month|last_month  (default: last_30d)
  since=YYYY-MM-DD&until=YYYY-MM-DD  (custom range, overrides preset)
"""

import os
import sys
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory
from dotenv import load_dotenv
import requests

load_dotenv(Path(__file__).parent.parent / ".env")

META_TOKEN = os.getenv("META_ACCESS_TOKEN")
META_ACCOUNT_ID = os.getenv("META_AD_ACCOUNT_ID")
GRAPH_BASE = "https://graph.facebook.com/v20.0"

app = Flask(__name__, static_folder="static")

VALID_PRESETS = {"last_7d", "last_14d", "last_30d", "last_90d", "this_month", "last_month"}


def date_params() -> dict:
    """Build Meta API date parameters from request query args."""
    since = request.args.get("since")
    until = request.args.get("until")
    if since and until:
        return {"time_range": f'{{"since":"{since}","until":"{until}"}}'}
    preset = request.args.get("preset", "last_30d")
    if preset not in VALID_PRESETS:
        preset = "last_30d"
    return {"date_preset": preset}


def extract_roas(d: dict) -> float:
    """Extract omni_purchase ROAS from a Meta insights row."""
    for item in d.get("purchase_roas", []):
        if item.get("action_type") == "omni_purchase":
            return round(float(item["value"]), 2)
    return 0.0


def graph_get(path: str, params: dict) -> dict:
    """Make an authenticated GET request to the Meta Graph API."""
    params = {**params, "access_token": META_TOKEN}
    resp = requests.get(f"{GRAPH_BASE}{path}", params=params, timeout=30)
    resp.raise_for_status()
    return resp.json()


@app.route("/")
def index():
    return send_from_directory("static", "index.html")


@app.route("/api/summary")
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
    print("Dashboard → http://localhost:5050")
    app.run(port=5050, debug=False)
