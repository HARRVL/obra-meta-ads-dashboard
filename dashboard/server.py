"""Meta Ads Dashboard — local Flask server.

Reads META_ACCESS_TOKEN and META_AD_ACCOUNT_ID from .env in the repo root.
All Graph API calls are made server-side; the token is never sent to the browser.

Endpoints:
  GET /              → serves static/index.html
  GET /api/summary   → account-level KPIs for last 30 days
  GET /api/campaigns → campaign-level breakdown, sorted by spend desc
  GET /api/daily     → day-by-day spend, impressions, clicks for last 30 days
"""

import os
import sys
from pathlib import Path

from flask import Flask, jsonify, send_from_directory
from dotenv import load_dotenv
import requests

# Load .env from repo root (one level up from this file)
load_dotenv(Path(__file__).parent.parent / ".env")

META_TOKEN = os.getenv("META_ACCESS_TOKEN")
META_ACCOUNT_ID = os.getenv("META_AD_ACCOUNT_ID")
GRAPH_BASE = "https://graph.facebook.com/v20.0"

app = Flask(__name__, static_folder="static")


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
        "fields": "spend,impressions,clicks,ctr,cpc,cpm",
        "date_preset": "last_30d",
    })
    rows = data.get("data", [])
    if not rows:
        return jsonify({"spend": 0, "impressions": 0, "clicks": 0,
                        "ctr": 0, "cpc": 0, "cpm": 0})
    d = rows[0]
    return jsonify({
        "spend":       round(float(d.get("spend", 0)), 2),
        "impressions": int(d.get("impressions", 0)),
        "clicks":      int(d.get("clicks", 0)),
        "ctr":         round(float(d.get("ctr", 0)), 4),
        "cpc":         round(float(d.get("cpc", 0)), 4),
        "cpm":         round(float(d.get("cpm", 0)), 4),
    })


@app.route("/api/campaigns")
def campaigns():
    data = graph_get(f"/act_{META_ACCOUNT_ID}/insights", {
        "fields": "campaign_name,spend,impressions,clicks,ctr,cpc,cpm",
        "level": "campaign",
        "date_preset": "last_30d",
        "limit": 100,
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
        })
    rows.sort(key=lambda x: x["spend"], reverse=True)
    return jsonify(rows)


@app.route("/api/daily")
def daily():
    data = graph_get(f"/act_{META_ACCOUNT_ID}/insights", {
        "fields": "date_start,spend,impressions,clicks",
        "date_preset": "last_30d",
        "time_increment": 1,
        "limit": 31,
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
