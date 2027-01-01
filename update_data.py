"""
Updates all Lost Funds-derived JSON files used by funding-interrupted.html.

Downloads the latest Lost Funds dataset, rebuilds EVERY data file the page's
charts read (aggregates, dumbbells, waffle, treemap, state comparison), and
overwrites them in place. Nothing the page reads is hand-built.

Static inputs (do not change week to week): state_attributes.json holds each
state's 2024 population, 2024 presidential winner and Census region. Run manually with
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

# Areas shown in the "territories" view of the page. Lost Funds also reports
# three freely associated states (Palau, Micronesia, Marshall Islands), which
# are sovereign countries, not U.S. territories. They are kept in this group
# because the page has always shown them; delete them here to drop them.
FREELY_ASSOCIATED = {
    "PW": "Palau",
    "FM": "Micronesia",
    "MH": "Marshall Islands",
}
OTHER_AREAS = {**TERRITORY_NAMES, **FREELY_ASSOCIATED}

STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii",
    "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming",
}

# Sector excluded from the expected-vs-delivered view: several impacts show
# $0 expected, so its rate is meaningless.
EXCLUDE_FROM_SECTOR_RATE = {"Employment and Labor"}

ARCHETYPE_ORDER = ["Funding slowdown", "Cut-off mid-program", "Never meaningfully begun"]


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

    # Refuse to overwrite the page's data with a broken download.
    needed = {"state", "sector", "total_disrupted", "total_expected",
              "archetype_label", "litigation_status", "impact_label"}
    if len(rows) < 1000 or not needed.issubset(rows[0].keys()):
        raise SystemExit("Downloaded file looks wrong (too few rows or missing "
                         "columns); leaving existing data untouched.")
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



def build_area_dumbbell(by_state):
    """One row per state / territory: share of expected funding delivered.
    `group` is "state" (50 states + DC) or "territory"; the chart filters on it."""
    out = []
    for d in by_state:
        rate = d["disruption_rate_pct"]
        if rate is None:
            continue
        code = d["state"]
        if code in OTHER_AREAS:
            group, name = "territory", OTHER_AREAS[code]
        else:
            group, name = "state", STATE_NAMES.get(code, code)
        out.append({
            "area": code,
            "area_name": name,
            "group": group,
            "expected_pct": 100.0,
            "delivered_pct": round(100 - rate, 1),
            "disruption_rate_pct": rate,
            "total_disrupted": d["total_disrupted"],
            "total_expected": d["total_expected"],
        })
    out.sort(key=lambda x: (x["group"] != "state", -x["disruption_rate_pct"]))
    return out


def build_sector_dumbbell(rows):
    disrupted, expected = defaultdict(float), defaultdict(float)
    for r in rows:
        disrupted[r["sector"]] += parse_money(r["total_disrupted"])
        expected[r["sector"]] += parse_money(r["total_expected"])
    out = []
    for s in disrupted:
        if s in EXCLUDE_FROM_SECTOR_RATE or expected[s] <= 0:
            continue
        rate = disrupted[s] / expected[s] * 100
        out.append({
            "sector": s,
            "expected_pct": 100.0,
            "delivered_pct": round(100 - rate, 1),
            "disruption_rate_pct": round(rate, 1),
            "total_disrupted": disrupted[s],
            "total_expected": expected[s],
            "zero": 0,
            "hundred": 100,
        })
    out.sort(key=lambda x: -x["disruption_rate_pct"])
    return out


def build_waffle(by_archetype):
    """100 squares, allocated to archetypes by share of total dollars
    (largest-remainder rounding so the squares always sum to exactly 100)."""
    totals = {d["archetype"]: d["total_disrupted"] for d in by_archetype}
    grand = sum(totals.values())
    order = [a for a in ARCHETYPE_ORDER if a in totals] + \
            [a for a in totals if a not in ARCHETYPE_ORDER]
    exact = {a: totals[a] / grand * 100 for a in order}
    squares = {a: int(exact[a]) for a in order}
    leftover = 100 - sum(squares.values())
    for a in sorted(order, key=lambda a: -(exact[a] - squares[a]))[:leftover]:
        squares[a] += 1
    cells, i = [], 0
    for a in order:
        for _ in range(squares[a]):
            cells.append({"archetype": a, "row": i // 10, "col": i % 10, "cell_id": i})
            i += 1
    return cells


def squarify(values, x0, y0, x1, y1, ratio=1.0):
    """Squarified treemap (Bruls, Huizing & van Wijk 2000), written after
    d3-hierarchy's treemapSquarify with ratio=1 so rectangles are as close to
    square as possible. `values` must be sorted descending. Returns
    [(x0, y0, x1, y1), ...] in the same order as `values`."""
    n = len(values)
    rects = [None] * n
    value = float(sum(values))
    i0 = i1 = 0
    while i0 < n:
        dx, dy = x1 - x0, y1 - y0
        sum_value = values[i1]
        i1 += 1
        min_value = max_value = sum_value
        alpha = max(dy / dx, dx / dy) / (value * ratio)
        beta = sum_value * sum_value * alpha
        min_ratio = max(max_value / beta, beta / min_value)
        while i1 < n:
            node_value = values[i1]
            sum_value += node_value
            min_value = min(min_value, node_value)
            max_value = max(max_value, node_value)
            beta = sum_value * sum_value * alpha
            new_ratio = max(max_value / beta, beta / min_value)
            if new_ratio > min_ratio:
                sum_value -= node_value
                break
            min_ratio = new_ratio
            i1 += 1
        row = range(i0, i1)
        if dx < dy:  # row runs left to right along the top edge
            y_end = y0 + dy * sum_value / value
            k = (x1 - x0) / sum_value
            cx = x0
            for i in row:
                rects[i] = (cx, y0, cx + values[i] * k, y_end)
                cx += values[i] * k
            y0 = y_end
        else:        # row is a column running top to bottom down the left edge
            x_end = x0 + dx * sum_value / value
            k = (y1 - y0) / sum_value
            cy = y0
            for i in row:
                rects[i] = (x0, cy, x_end, cy + values[i] * k)
                cy += values[i] * k
            x0 = x_end
        value -= sum_value
        i0 = i1
    return rects


def build_litigation_treemap(by_litigation):
    litigated = [d for d in by_litigation if d["status"] != "no known litigation"]
    litigated.sort(key=lambda d: -d["total_disrupted"])
    rects = squarify([d["total_disrupted"] for d in litigated], 0, 0, 100, 60)
    out = []
    for d, (x0, y0, x1, y1) in zip(litigated, rects):
        out.append({
            "status": d["status"], "total_disrupted": d["total_disrupted"],
            "x0": x0, "y0": y0, "x1": x1, "y1": y1,
            "cx": (x0 + x1) / 2, "cy": (y0 + y1) / 2, "w": x1 - x0, "h": y1 - y0,
        })
    return out


def population_bucket(p):
    if p < 1:
        return "Under 1M"
    if p < 3:
        return "1M-3M"
    if p < 7:
        return "3M-7M"
    if p < 15:
        return "7M-15M"
    return "15M+"


def build_state_compare(by_state):
    with open("state_attributes.json") as f:
        attrs = json.load(f)
    out = []
    for d in by_state:
        a = attrs.get(d["state"])
        if a is None or d["disruption_rate_pct"] is None:
            continue  # territories and anything without attributes
        out.append({
            "state": d["state"],
            "total_expected": d["total_expected"],
            "total_disrupted": d["total_disrupted"],
            "disruption_rate_pct": d["disruption_rate_pct"],
            "delivered_pct": round(100 - d["disruption_rate_pct"], 1),
            "population_millions": a["population_millions"],
            "election_2024": a["election_2024"],
            "region": a["region"],
            "population_bucket": population_bucket(a["population_millions"]),
            "election_2024_label": "Trump won (2024)" if a["election_2024"] == "R" else "Harris won (2024)",
        })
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
        # read by funding-interrupted.html
        "lf_by_sector.json": by_sector,
        "lf_sector_dumbbell.json": build_sector_dumbbell(rows),
        "lf_area_dumbbell.json": build_area_dumbbell(by_state),
        "lf_state_sector.json": state_sector,
        "lf_state_compare.json": build_state_compare(by_state),
        "lf_archetype_waffle.json": build_waffle(by_archetype),
        "lf_litigation_treemap.json": build_litigation_treemap(by_litigation),
        "lf_searchable.json": searchable,
        # plain aggregates (kept for reuse; not read directly by the page)
        "lf_by_state.json": by_state,
        "lf_by_archetype.json": by_archetype,
        "lf_by_litigation.json": by_litigation,
        "lf_territories.json": territories,
    }

    # Build everything first, then write, so a failure part-way through
    # never leaves the page with a mixture of old and new files.
    for filename, data in outputs.items():
        with open(filename, "w") as f:
            json.dump(data, f)
        print(f"Wrote {filename}: {len(data)} rows")

    # Headline numbers quoted in the page's text. The text is a fixed
    # snapshot, so compare these with the prose after each refresh.
    total = sum(d["total_disrupted"] for d in by_sector)
    lit = {d["status"]: d["total_disrupted"] for d in by_litigation}
    litigated = sum(v for k, v in lit.items() if k != "no known litigation")
    slow = next((d["total_disrupted"] for d in by_archetype if d["archetype"] == "Funding slowdown"), 0)
    print("\nHeadline numbers for the page text:")
    print(f"  total disrupted:   ${total / 1e9:.1f}B")
    print(f"  slowdown:          ${slow / 1e9:.1f}B")
    print(f"  litigated:         ${litigated / 1e9:.1f}B")
    print(f"  perm. restored:    ${lit.get('permanently restored', 0) / 1e9:.1f}B")
    print(f"  perm. lost:        ${lit.get('permanently lost', 0) / 1e6:.0f}M")
    print(f"  documented rows:   {len(searchable)}")
    print("Done.")


if __name__ == "__main__":
    main()
