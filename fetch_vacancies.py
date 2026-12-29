#!/usr/bin/env python3
"""Count live apprenticeship adverts on Find an apprenticeship for the Tees Valley boroughs.

Reads the DfE Display Advert API (version 2), places each advert by its workplace postcode
using postcodes.io, and appends one dated row of counts to data/vacancies-live.json.
Only counts are written: no advert text, employer names or contact details are stored.
The API key is read from the DISPLAY_ADVERT_API_KEY environment variable and never printed.
"""
import datetime
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("VACANCY_API_BASE", "https://api.apprenticeships.education.gov.uk/vacancies")
POSTCODES = os.environ.get("POSTCODES_API_BASE", "https://api.postcodes.io")
PAUSE = float(os.environ.get("VACANCY_API_PAUSE", "2.2"))
OUT = pathlib.Path(os.environ.get("VACANCY_OUT", pathlib.Path(__file__).parent / "data" / "vacancies-live.json"))

BOROUGHS = {
    "E06000005": "Darlington",
    "E06000001": "Hartlepool",
    "E06000002": "Middlesbrough",
    "E06000003": "Redcar & Cleveland",
    "E06000004": "Stockton-on-Tees",
}
TV, NE, ENG = "Tees Valley", "North East", "England"
AREAS = list(BOROUGHS.values()) + [TV, NE, ENG]
EXTRA = {"Nhs": "NHS Jobs", "Csj": "Civil Service Jobs"}


def request_json(url, headers=None, body=None, tries=4):
    hdrs = {"Accept": "application/json", "User-Agent": "rcvda-tees-valley-apprenticeships"}
    hdrs.update(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        hdrs["Content-Type"] = "application/json"
    for attempt in range(1, tries + 1):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=hdrs), timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                sys.exit(f"HTTP {e.code}: the API refused the key. Check DISPLAY_ADVERT_API_KEY is the live Display Advert API key.")
            if e.code != 429 and e.code < 500 or attempt == tries:
                sys.exit(f"HTTP {e.code} from {url.split('?')[0]}")
            time.sleep(310 if e.code == 429 else 15 * attempt)
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt == tries:
                sys.exit(f"Could not reach {url.split('?')[0]}: {e}")
            time.sleep(15 * attempt)


def fetch_adverts(key, source=None):
    headers = {"Ocp-Apim-Subscription-Key": key, "X-Version": "2"}
    if source:
        headers["AdditionalDataSources"] = source
    adverts, page = {}, 1
    while True:
        query = urllib.parse.urlencode({"PageNumber": page, "PageSize": 100, "Sort": "AgeAsc"})
        d = request_json(f"{API}/vacancy?{query}", headers)
        rows = d.get("vacancies") or []
        for v in rows:
            adverts[v.get("vacancyReference") or v.get("vacancyUrl")] = v
        if not rows or page >= (d.get("totalPages") or 1):
            break
        page += 1
        time.sleep(PAUSE)
    expected = d.get("totalFiltered") or d.get("total") or 0
    if not adverts or abs(len(adverts) - expected) > max(10, expected * 0.02):
        sys.exit(f"Incomplete download: {len(adverts)} adverts read, API reports {expected}. Nothing written.")
    return adverts


def fetch_extra(key, base):
    """Adverts from the additional sources that are not in the main list; None where a source could not be read."""
    seen, extra = {}, {}
    for code in EXTRA:
        time.sleep(PAUSE)
        try:
            seen[code] = fetch_adverts(key, code)
        except SystemExit as e:
            print(f"{EXTRA[code]} not counted this run: {e}")
            seen[code] = None
    for code, found in seen.items():
        others = set(base)
        for c, f in seen.items():
            if c != code and f:
                others |= set(f)
        extra[code] = None if found is None else [v for k, v in found.items() if k not in others]
        if extra[code]:
            shapes = {re.sub(r"[0-9]", "9", re.sub(r"[a-z]", "a", str(v.get("vacancyReference")))) for v in extra[code]}
            print(f"{EXTRA[code]}: {len(extra[code])} extra adverts; reference formats {sorted(shapes)[:4]}")
    return extra


def clean(postcode):
    return "".join((postcode or "").split()).upper()


def place_key(address):
    code = clean(address.get("postcode"))
    if code:
        return code
    if address.get("latitude") and address.get("longitude"):
        return f"{address['latitude']},{address['longitude']}"
    return ""


def look_up(adverts):
    """Map each workplace postcode to (district code, region); new or retired postcodes use the advert's coordinates."""
    points = {}
    for v in adverts:
        for a in v.get("addresses") or []:
            code = place_key(a)
            if code and not points.get(code):
                points[code] = (a.get("latitude"), a.get("longitude")) if a.get("latitude") and a.get("longitude") else None
    places, todo = {}, sorted(points)
    named = [c for c in todo if "," not in c]
    for i in range(0, len(named), 100):
        d = request_json(f"{POSTCODES}/postcodes", body={"postcodes": named[i:i + 100]})
        for item in d["result"]:
            r = item["result"]
            if r:
                places[clean(item["query"])] = (r["codes"]["admin_district"], r.get("region"))
        time.sleep(0.2)
    missing = [c for c in todo if c not in places and points[c]]
    for i in range(0, len(missing), 100):
        chunk = missing[i:i + 100]
        body = {"geolocations": [{"latitude": points[c][0], "longitude": points[c][1], "limit": 1, "radius": 2000} for c in chunk]}
        for code, item in zip(chunk, request_json(f"{POSTCODES}/postcodes", body=body)["result"]):
            if item["result"]:
                r = item["result"][0]
                places[code] = (r["codes"]["admin_district"], r.get("region"))
        time.sleep(0.2)
    lost = [c for c in todo if c not in places]
    print(f"Postcodes and locations: {len(todo)} read, {len(missing)} looked up by coordinates, {len(lost)} not found")
    return places, len(lost)


def areas_of(advert, places):
    """Every area the advert has a workplace in. Each advert counts once per area."""
    found = {ENG}
    placed = bool(advert.get("isNationalVacancy"))
    if not placed:
        for a in advert.get("addresses") or []:
            hit = places.get(place_key(a))
            if not hit:
                continue
            placed = True
            if hit[0] in BOROUGHS:
                found.update((BOROUGHS[hit[0]], TV))
            if hit[1] == NE:
                found.add(NE)
    return found, placed


def main():
    key = os.environ.get("DISPLAY_ADVERT_API_KEY", "").strip()
    if not key:
        sys.exit("DISPLAY_ADVERT_API_KEY is not set.")
    base = fetch_adverts(key)
    adverts = list(base.values())
    extra = fetch_extra(key, base)
    places, lost = look_up(adverts + [v for found in extra.values() for v in found or []])

    today = datetime.datetime.now(datetime.timezone.utc).date()
    week_ago = (today - datetime.timedelta(days=7)).isoformat()
    counts = {a: {"adverts": 0, "positions": 0, "posted_last_7_days": 0, "by_level": {}, "by_route": {}} for a in AREAS}
    national = unplaced = multi = 0
    for v in adverts:
        found, placed = areas_of(v, places)
        national += bool(v.get("isNationalVacancy"))
        unplaced += not placed
        multi += len(v.get("addresses") or []) > 1
        course = v.get("course") or {}
        level, route = str(course.get("level") or "Not known"), course.get("route") or "Not known"
        for a in found:
            c = counts[a]
            c["adverts"] += 1
            c["positions"] += v.get("numberOfPositions") or 0
            c["posted_last_7_days"] += (v.get("postedDate") or "")[:10] > week_ago
            c["by_level"][level] = c["by_level"].get(level, 0) + 1
            c["by_route"][route] = c["by_route"].get(route, 0) + 1
    if unplaced > len(adverts) * 0.05:
        sys.exit(f"{unplaced} of {len(adverts)} adverts could not be placed. Nothing written.")
    for c in counts.values():
        c["by_level"] = dict(sorted(c["by_level"].items()))
        c["by_route"] = dict(sorted(c["by_route"].items(), key=lambda kv: (-kv[1], kv[0])))

    additional = {}
    for code, found in extra.items():
        if found is None:
            additional[EXTRA[code]] = None
            continue
        row = {"areas": {a: {"adverts": 0, "positions": 0} for a in AREAS}, "national_adverts": 0, "unplaced_adverts": 0}
        for v in found:
            areas, placed = areas_of(v, places)
            row["national_adverts"] += bool(v.get("isNationalVacancy"))
            row["unplaced_adverts"] += not placed
            for a in areas:
                row["areas"][a]["adverts"] += 1
                row["areas"][a]["positions"] += v.get("numberOfPositions") or 0
        additional[EXTRA[code]] = row

    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    history = {h["date"]: h for h in old.get("history", [])}
    history[today.isoformat()] = {
        "date": today.isoformat(),
        "areas": {a: {k: counts[a][k] for k in ("adverts", "positions", "posted_last_7_days")} for a in AREAS},
        "additional": {n: r and {a: r["areas"][a]["adverts"] for a in AREAS} for n, r in additional.items()},
    }
    payload = {
        "meta": {
            "title": "Live apprenticeship adverts in Tees Valley",
            "source": "DfE, Find an apprenticeship (Display Advert API, version 2)",
            "source_url": "https://www.findapprenticeship.service.gov.uk/",
            "licence": "Open Government Licence v3.0",
            "basis": "Adverts open on the date shown, placed by workplace postcode. An advert with several workplaces "
                     "counts once in each area it covers, so boroughs can add up to more than the Tees Valley total.",
            "positions_note": "The API gives positions per advert, not per workplace, so an advert's positions count in "
                              "full in every area it covers.",
            "national_note": "Adverts open to applicants across England have no workplace address, so they count in "
                             "England only.",
            "scope_note": "NHS Jobs and Civil Service Jobs adverts come from separate sources in the same API. They are "
                          "listed under additional and are not included in the main counts.",
        },
        "latest": {
            "date": today.isoformat(),
            "areas": counts,
            "national_adverts": national,
            "multi_workplace_adverts": multi,
            "unplaced_adverts": unplaced,
            "postcodes_not_found": lost,
            "additional": additional,
        },
        "history": [history[d] for d in sorted(history)],
    }
    OUT.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n")
    print(f"{today}: {len(adverts)} adverts; national {national}; several workplaces {multi}; unplaced {unplaced}")
    for a in AREAS:
        print(f"  {a}: {counts[a]['adverts']} adverts, {counts[a]['positions']} positions")
    for name, row in additional.items():
        if row:
            print(f"  {name} adverts: Tees Valley {row['areas'][TV]['adverts']}, North East {row['areas'][NE]['adverts']}, "
                  f"England {row['areas'][ENG]['adverts']}, unplaced {row['unplaced_adverts']}")


if __name__ == "__main__":
    main()
