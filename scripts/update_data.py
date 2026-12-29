"""
Updates all Lost Funds-derived JSON files used by funding-interrupted.html.

Downloads the latest Lost Funds dataset, rebuilds every aggregate file this
project's charts depend on, and overwrites them in place. Run manually with
`python scripts/update_data.py`, or on a schedule via the paired GitHub
Actions workflow (.github/workflows/update-data.yml).
"""

import csv
import io
import json
import zipfile
from collections import defaultdict

import requests

SOURCE_URL = "https://www.lostfunds.org/data/all-states.zip"
CSV_NAME_IN_ZIP = "lost-funds-all-states.csv"

TERRITORY_NAMES = {
    "PR": "Puerto Rico",
    "AS": "American Samoa",
    "GU": "Guam",
    "VI": "U.S. Virgin Islands",
    "MP": "Northern Mariana Islands",
}


def parse_money(s):
    if not s:
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def current_status(s):
    """Lost Funds litigation_status can be a history like
    "temporarily lost; permanently restored" — this returns just the
    most recent stage, matching the logic used throughout this project."""
    if not s:
        return "no known litigation"
    parts = [p.strip() for p in s.split(";") if p.strip()]
    return parts[-1] if parts else "no known litigation"


def fetch_rows():
    print(f"Downloading {SOURCE_URL} ...")
    resp = requests.get(SOURCE_URL, timeout=60)
    resp.raise_for_status()

    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        with zf.open(CSV_NAME_IN_ZIP) as f:
            text = io.TextIOWrapper(f, encoding="utf-8")
            reader = csv.DictReader(text)
            rows = list(reader)

    print(f"Loaded {len(rows)} rows.")
    return rows


def build_by_sector(rows):
    totals = defaultdict(float)
    for r in rows:
        totals[r["sector"]] += parse_money(r["total_disrupted"])
    data = [{"sector": s, "total_disrupted": amt} for s, amt in totals.items()]
    data.sort(key=lambda x: -x["total_disrupted"])
    return data


def build_by_state(rows):
    agg = defaultdict(lambda: {"total_disrupted": 0.0, "total_expected": 0.0, "impacts": 0})
    for r in rows:
        st = r["state"]
        agg[st]["total_disrupted"] += parse_money(r["total_disrupted"])
        agg[st]["total_expected"] += parse_money(r["total_expected"])
        agg[st]["impacts"] += 1

    data = []
    for st, v in agg.items():
        rate = (v["total_disrupted"] / v["total_expected"] * 100) if v["total_expected"] > 0 else None
        data.append({
            "state": st,
            "total_disrupted": v["total_disrupted"],
            "total_expected": v["total_expected"],
            "impacts": v["impacts"],
            "disruption_rate_pct": round(rate, 1) if rate is not None else None,
        })
    data.sort(key=lambda x: -(x["disruption_rate_pct"] or 0))
    return data


def build_by_archetype(rows):
    agg = defaultdict(lambda: {"total_disrupted": 0.0, "count": 0})
    for r in rows:
        a = r["archetype_label"]
        agg[a]["total_disrupted"] += parse_money(r["total_disrupted"])
        agg[a]["count"] += 1
    data = [{"archetype": a, **v} for a, v in agg.items()]
    data.sort(key=lambda x: -x["total_disrupted"])
    return data


def build_by_litigation(rows):
    agg = defaultdict(lambda: {"total_disrupted": 0.0, "count": 0})
    for r in rows:
        status = current_status(r["litigation_status"])
        agg[status]["total_disrupted"] += parse_money(r["total_disrupted"])
        agg[status]["count"] += 1
    data = [{"status": s, **v} for s, v in agg.items()]
    data.sort(key=lambda x: -x["total_disrupted"])
    return data


def build_state_sector(rows):
    agg = defaultdict(float)
    for r in rows:
        agg[(r["state"], r["sector"])] += parse_money(r["total_disrupted"])
    return [{"state": s, "sector": sec, "total_disrupted": amt} for (s, sec), amt in agg.items()]


def build_territories(by_state):
    territories = [d for d in by_state if d["state"] in TERRITORY_NAMES]
    for t in territories:
        t = dict(t)
        t["name"] = TERRITORY_NAMES[t["state"]]
    out = []
    for d in by_state:
        if d["state"] in TERRITORY_NAMES:
            e = dict(d)
            e["name"] = TERRITORY_NAMES[d["state"]]
            out.append(e)
    out.sort(key=lambda x: -(x["disruption_rate_pct"] or 0))
    return out


def build_searchable(rows):
    out = []
    for r in rows:
        disrupted = parse_money(r["total_disrupted"])
        impact = r["impact_label"]
        state = r["state"]
        base = f"{impact} — {state} (${disrupted:,.0f})"
        display = base if len(base) <= 95 else f"{impact[:60].rstrip()}… — {state} (${disrupted:,.0f})"
        link = r["press_link"] if r["press_link"] else (r["litigation_link"] if r["litigation_link"] else "")
        out.append({
            "state": state,
            "sector": r["sector"],
            "impact": impact,
            "disrupted": disrupted,
            "expected": parse_money(r["total_expected"]),
            "archetype": r["archetype_label"],
            "recipients": r["recipient_tags"],
            "litigation": r["litigation_status"] if r["litigation_status"] else "no known litigation",
            "source": r["press_source"].split(";")[0].strip() if r["press_source"] else "",
            "link": link,
            "display": display,
        })
    return out


def main():
    rows = fetch_rows()

    by_sector = build_by_sector(rows)
    by_state = build_by_state(rows)
    by_archetype = build_by_archetype(rows)
    by_litigation = build_by_litigation(rows)
    state_sector = build_state_sector(rows)
    territories = build_territories(by_state)
    searchable = build_searchable(rows)

    outputs = {
        "lf_by_sector.json": by_sector,
        "lf_by_state.json": by_state,
        "lf_by_archetype.json": by_archetype,
        "lf_by_litigation.json": by_litigation,
        "lf_state_sector.json": state_sector,
        "lf_territories.json": territories,
        "lf_searchable.json": searchable,
    }

    for filename, data in outputs.items():
        with open(filename, "w") as f:
            json.dump(data, f)
        print(f"Wrote {filename}: {len(data)} rows")

    print("Done.")


if __name__ == "__main__":
    main()
