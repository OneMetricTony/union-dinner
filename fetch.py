"""One-off dinner list: Google Places API (New) Text Search around Union Station, Thu 2026-12-17 ~6 PM, party of 3.

Standard library only. Reads the key from env GOOGLE_PLACES_API_KEY (never printed).
Writes docs/data.json and refreshes the plain-text summary block inside docs/index.html.
"""
import os, sys, json, math, datetime, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

ORIGIN = (43.6453, -79.3806)
ORIGIN_NAME = "Union Station"
MAX_WALK = 15            # minutes: straight-line metres x 1.3 / 80 m/min
AT = (18, 0)             # open at 18:00 (or opening by 18:30) on DATE
LATE_OPEN = 30           # minutes after AT a place may still open
DATE = datetime.date(2026, 12, 17)
TZ = ZoneInfo("America/Toronto")
API = "https://places.googleapis.com/v1/places:searchText"
FIELDS = ("nextPageToken,places.id,places.displayName,places.formattedAddress,places.location,places.regularOpeningHours,"
          "places.currentOpeningHours,places.priceLevel,places.priceRange,places.nationalPhoneNumber,places.websiteUri,"
          "places.reservable,places.rating,places.userRatingCount,places.googleMapsUri,places.primaryTypeDisplayName,"
          "places.businessStatus")
# query -> number of result pages (20 per page)
QUERIES = {"restaurant": 3, "dinner": 2, "grill": 2, "grilled chicken": 1, "Japanese restaurant": 2,
           "Korean BBQ": 1, "Korean restaurant": 1, "Chinese restaurant": 2, "Thai restaurant": 1, "Vietnamese restaurant": 1,
           "Italian restaurant": 2, "Middle Eastern restaurant": 1, "Lebanese restaurant": 1, "Greek restaurant": 1,
           "Indian restaurant": 1, "steakhouse": 1, "Mexican restaurant": 1, "vegetarian restaurant": 1, "seafood restaurant": 1,
           "sushi": 1, "ramen": 1, "pub food": 1, "French restaurant": 1, "Portuguese restaurant": 1}
HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.join(HERE, "docs")

# a box a little wider than the 15-minute circle (923 m straight line); the exact walk filter is below
DLAT = 1300 / 111200
DLNG = 1300 / (111200 * math.cos(math.radians(ORIGIN[0])))
BOX = {"rectangle": {"low": {"latitude": ORIGIN[0] - DLAT, "longitude": ORIGIN[1] - DLNG},
                     "high": {"latitude": ORIGIN[0] + DLAT, "longitude": ORIGIN[1] + DLNG}}}


def search(key, query, pages):
    out, token = [], None
    for _ in range(pages):
        body = {"textQuery": query, "pageSize": 20, "languageCode": "en", "regionCode": "CA", "locationRestriction": BOX}
        if token:
            body["pageToken"] = token
        req = urllib.request.Request(API, data=json.dumps(body).encode(), method="POST", headers={
            "Content-Type": "application/json", "X-Goog-Api-Key": key, "X-Goog-FieldMask": FIELDS})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                d = json.load(r)
        except urllib.error.HTTPError as e:
            try:
                msg = json.load(e).get("error", {}).get("message", "")
            except Exception:
                msg = ""
            raise RuntimeError("Places API HTTP %d for %r: %s" % (e.code, query, msg[:200]))
        out += d.get("places", [])
        token = d.get("nextPageToken")
        if not token:
            break
    return out


def walk(lat, lng):
    m = math.hypot((lat - ORIGIN[0]) * 111200, (lng - ORIGIN[1]) * 111200 * math.cos(math.radians(ORIGIN[0])))
    return round(m * 1.3 / 80), round(m)


def label(mins):
    """Minutes since the run date's midnight -> '11:30 a.m.', 'noon', 'midnight', '2 a.m.'."""
    h, m = divmod(mins % 1440, 60)
    if m == 0 and h == 12:
        return "noon"
    if m == 0 and h == 0:
        return "midnight"
    mer = "a.m." if h < 12 else "p.m."
    h12 = h % 12 or 12
    return "%d:%02d %s" % (h12, m, mer) if m else "%d %s" % (h12, mer)


def day_ranges(p, date):
    """Open ranges (minutes from midnight of `date`) for periods that OPEN on `date`.
    Periods that opened the day before and run past midnight are not counted as today's hours.
    Returns None when Google has no hours."""
    day_api = (date.weekday() + 1) % 7   # Google: 0 = Sunday
    cur, reg = p.get("currentOpeningHours") or {}, p.get("regularOpeningHours") or {}
    src = cur if cur.get("periods") is not None else reg
    periods = src.get("periods")
    if periods is None:
        return None
    if len(periods) == 1 and "close" not in periods[0]:
        return [(0, 1440)]               # open 24 hours

    def on(pt, day=date):
        d = pt.get("date")
        if d and src is cur:
            return datetime.date(d["year"], d["month"], d["day"]) == day
        return pt.get("day") == (day.weekday() + 1) % 7

    out = []
    for per in periods:
        o, c = per.get("open", {}), per.get("close")
        if not on(o):
            continue
        om = o.get("hour", 0) * 60 + o.get("minute", 0)
        if c is None:
            out.append((om, 1440))
            continue
        cm = c.get("hour", 0) * 60 + c.get("minute", 0)
        out.append((om, cm if (on(c) and cm > om) else cm + 1440))
    out.sort()
    # a range that stops at exactly midnight may continue in a split "tomorrow 00:00" period
    nxt = date + datetime.timedelta(days=1)
    for i, (s_, e_) in enumerate(out):
        if e_ == 1440:
            for per in periods:
                o, c = per.get("open", {}), per.get("close")
                if c and on(o, nxt) and o.get("hour", 0) == 0 and o.get("minute", 0) == 0:
                    cm = c.get("hour", 0) * 60 + c.get("minute", 0)
                    if 0 < cm <= 360:
                        out[i] = (s_, 1440 + cm)
    # Google splits an overnight period at midnight: a "today 00:00 to 02:00" piece is yesterday's late night
    if len(out) > 1 and out[0][0] == 0 and out[0][1] <= 360:
        out = out[1:]
    return out


def hours_text(rng):
    if rng is None:
        return ""
    if not rng:
        return "Closed"
    if rng == [(0, 1440)]:
        return "Open 24 hours"
    return ", ".join("%s to %s" % (label(s), label(e)) for s, e in rng)


def money(m):
    if not m or ("units" not in m and "nanos" not in m):
        return None
    return int(m.get("units", 0)) + (m.get("nanos", 0) or 0) / 1e9


LEVEL = {"PRICE_LEVEL_INEXPENSIVE": "$", "PRICE_LEVEL_MODERATE": "$$", "PRICE_LEVEL_EXPENSIVE": "$$$",
         "PRICE_LEVEL_VERY_EXPENSIVE": "$$$$"}


def price(p):
    """-> (label, lo, hi). lo/hi are None when Google gives no per-person range."""
    pr = p.get("priceRange") or {}
    lo, hi = money(pr.get("startPrice")), money(pr.get("endPrice"))
    if lo is not None:
        return ("$%d+" % lo if hi is None else "$%d–%d" % (lo, hi)), lo, hi
    return "", None, None


def cuisine_of(p):
    t = (p.get("primaryTypeDisplayName") or {}).get("text", "") or "Restaurant"
    short = t[:-len(" restaurant")] if t.lower().endswith(" restaurant") else t
    short = short[:1].upper() + short[1:]
    return t, short


def main():
    key = os.environ.get("GOOGLE_PLACES_API_KEY", "").strip()
    if not key:
        sys.exit("GOOGLE_PLACES_API_KEY is not set")
    now = datetime.datetime.now(TZ)
    date = DATE
    at = AT[0] * 60 + AT[1]

    with ThreadPoolExecutor(len(QUERIES)) as ex:
        futs = {q: ex.submit(search, key, q, n) for q, n in QUERIES.items()}
    raw, errors = {}, []
    for q, f in futs.items():
        try:
            raw[q] = f.result()
        except Exception as e:
            errors.append(str(e))
    for e in errors:
        print("warning:", e, file=sys.stderr)
    if not raw:
        sys.exit("All Places searches failed")

    seen, places, stats = set(), [], dict(seen=0, far=0, closed=0, no_hours=0)
    for q, res in raw.items():
        for p in res:
            pid = p.get("id")
            if not pid or pid in seen:
                continue
            seen.add(pid)
            stats["seen"] += 1
            loc = p.get("location")
            if not loc or p.get("businessStatus", "OPERATIONAL") != "OPERATIONAL":
                continue
            wm, metres = walk(loc["latitude"], loc["longitude"])
            if wm > MAX_WALK:
                stats["far"] += 1
                continue
            rng = day_ranges(p, date)
            if rng is None:
                stats["no_hours"] += 1
                continue
            if not any(s <= at + LATE_OPEN and e > at for s, e in rng):
                stats["closed"] += 1
                continue
            plabel, lo, hi = price(p)
            full, short = cuisine_of(p)
            name = (p.get("displayName") or {}).get("text", "")
            places.append(dict(
                name=name, cuisine=short, cuisine_full=full,
                address=(p.get("formattedAddress") or "").replace(" ", " ").replace(", Canada", ""),
                walk_min=wm, metres=metres, hours=hours_text(rng),
                price=plabel, price_lo=lo, price_hi=hi, price_level=LEVEL.get(p.get("priceLevel"), ""),
                no_price=lo is None,
                rating=p.get("rating"), reviews=p.get("userRatingCount") or 0,
                phone=p.get("nationalPhoneNumber", ""), website=p.get("websiteUri", ""),
                maps=p.get("googleMapsUri", ""), reservable=p.get("reservable"),
                lat=loc["latitude"], lng=loc["longitude"], found_by=q))
    if not places:
        sys.exit("No places passed the filters; keeping the old data.json")
    places.sort(key=lambda r: (-(r["rating"] or 0), r["walk_min"]))

    data = dict(
        generated_at=now.isoformat(timespec="seconds"),
        date=date.isoformat(), weekday=date.strftime("%A"), party=3,
        origin=dict(name=ORIGIN_NAME, lat=ORIGIN[0], lng=ORIGIN[1]),
        criteria=dict(max_walk_min=MAX_WALK, open_at="%02d:%02d" % AT, opens_by="%02d:%02d" % divmod(AT[0] * 60 + AT[1] + LATE_OPEN, 60),
                      walk_rule="straight-line metres x 1.3 / 80 m/min",
                      price_rule="no price filter; Google price shown when listed"),
        queries=list(QUERIES), stats=stats, count=len(places), places=places, errors=errors)
    os.makedirs(DOCS, exist_ok=True)
    with open(os.path.join(DOCS, "data.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)

    # plain-text summary block for small-context readers, baked into the page
    lines = ["Dinner for 3 near Union Station, %s %s, about 6 PM (generated %s)." % (
        data["weekday"], date.isoformat(), now.strftime("%Y-%m-%d %H:%M %Z")),
        "Open at 6 PM (or opening by 6:30), within a 15-minute walk of Union Station.",
        "name | cuisine | walk | hours | price | phone"]
    for r in places:
        lines.append(" | ".join(str(x).replace("|", "/") for x in (
            r["name"], r["cuisine"], "%d min" % r["walk_min"], r["hours"],
            r["price"] or "no price listed", r["phone"] or "no phone")))
    summary = "\n".join(lines)
    page = os.path.join(DOCS, "index.html")
    if os.path.exists(page):
        html = open(page, encoding="utf-8").read()
        a, b = "<!--SUMMARY-->", "<!--/SUMMARY-->"
        if a in html and b in html:
            esc = summary.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            html = html[:html.index(a) + len(a)] + esc + html[html.index(b):]
            with open(page, "w", encoding="utf-8") as f:
                f.write(html)
    print("%d places (of %d seen; far %d, closed at 6 PM %d, no hours %d)" % (
        len(places), stats["seen"], stats["far"], stats["closed"], stats["no_hours"]))


if __name__ == "__main__":
    main()
