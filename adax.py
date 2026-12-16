"""Adax heaters against the Swedish spot electricity price (SE1-SE4), run every hour by GitHub Actions.

python3 adax.py rooms    list your rooms (names, ids, temperatures) so you can fill in adax.json
python3 adax.py run      set each configured room's target temperature from the current hour's price
Add --dry to print what would change instead of changing it.

Secrets (environment): ADAX_CLIENT_ID (the Account ID in the Adax WiFi app) and
ADAX_CLIENT_SECRET (a password from Account > Remote user client API > Add credential).
Rules (adax.json): the heater's own target (set by you or by the schedule in the Adax app) is the baseline. In the
most expensive hours of the day a room is set back by `setback` degrees (never below its `min`, or `min_temp`), in
the cheapest hours it is raised by `boost` degrees, otherwise it sits at the baseline. If the day's prices barely
differ (less than `min_spread_ore`) or can't be fetched, everything stays at the baseline.
A setback or boost only happens when it pays: an expensive run of hours must cost at least `min_gain_ore` more than the
hour or two after it (when the heat is bought back), and a cheap run at least that much less than the four hours after.
`area` is your price area: SE1, SE2, SE3 or SE4 (prices from elprisetjustnu.se).
The baseline is learned: if a room's target is not what this job set last time, someone or the schedule changed it,
and the new value becomes the baseline. What the job set last time is kept in adax-state.json (the workflow's cache).
"""
import datetime, json, os, sys, urllib.parse, urllib.request
from zoneinfo import ZoneInfo

API = "https://api-1.adax.no/client-api"
TZ = ZoneInfo("Europe/Stockholm")
DRY = "--dry" in sys.argv
STATE = "adax-state.json"


def call(url, data=None, token=None, form=False):
    headers = {"User-Agent": "adax-spot-price/1.0"}
    if token:
        headers["Authorization"] = "Bearer " + token
    body = None
    if data is not None:
        body = urllib.parse.urlencode(data).encode() if form else json.dumps(data).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
    with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=headers), timeout=30) as r:
        raw = r.read()
    return json.loads(raw) if raw else {}


def get_token():
    return call(API + "/auth/token", {"grant_type": "password", "username": os.environ["ADAX_CLIENT_ID"],
                                      "password": os.environ["ADAX_CLIENT_SECRET"]}, form=True)["access_token"]


def get_rooms(token):
    return call(API + "/rest/v1/content/?withEnergy=false", token=token).get("rooms", [])


def degrees(v):
    """Adax reports temperatures in hundredths of a degree."""
    return None if v is None else float(v) / 100


def prices_for(day, area):
    data = call("https://www.elprisetjustnu.se/api/v1/prices/%d/%02d-%02d_%s.json" % (day.year, day.month, day.day, area))
    hours = {}
    for p in data:   # quarter hours: averaged per hour
        hours.setdefault(datetime.datetime.fromisoformat(p["time_start"]).hour, []).append(p["SEK_per_kWh"] * 100)
    return {h: sum(v) / len(v) for h, v in hours.items()}


def block_of(h, hours):
    """The run of back-to-back hours in `hours` that contains h."""
    lo = hi = h
    while lo - 1 in hours:
        lo -= 1
    while hi + 1 in hours:
        hi += 1
    return range(lo, hi + 1)


def mode(now, cfg):
    """('saving' | 'boost' | 'comfort', this hour's price in öre or None)"""
    area = cfg.get("area", "SE3")
    try:
        ore = prices_for(now.date(), area)
    except Exception as e:
        print("no prices, staying at comfort:", e)
        return "comfort", None
    price = ore.get(now.hour)
    if len(ore) < 23 or max(ore.values()) - min(ore.values()) < cfg["min_spread_ore"]:
        return "comfort", price
    ranked = sorted(ore, key=ore.get)
    dear, cheap = cfg["expensive_hours"], cfg["cheap_hours"]
    dear = set(ranked[len(ranked) - dear:] if dear > 0 else [])
    cheap = set(ranked[:cheap] if cheap > 0 else [])
    if now.hour not in dear | cheap:
        return "comfort", price

    # Only worth it when the price really differs from the hours the heat is bought back (after a setback) or
    # would otherwise be needed (after a boost): reheating draws a lot at once, so a small gap saves nothing.
    block = block_of(now.hour, dear if now.hour in dear else cheap)
    later = [ore[h] for h in range(block[-1] + 1, 24) if h in ore]
    if len(later) < 4:   # the block runs into the evening: tomorrow's prices are out after about 13:00
        try:
            nxt = prices_for(now.date() + datetime.timedelta(days=1), area)
            later += [nxt[h] for h in sorted(nxt)]
        except Exception:
            pass
    here = sum(ore[h] for h in block) / len(block)
    gain = cfg.get("min_gain_ore", 0)
    if now.hour in dear:
        after = later[:2]   # the reheat after a setback lands in the next hour or two
        diff = here - sum(after) / len(after) if after else 0
        if diff >= gain:
            return "saving", price
        print("expensive hour, but only %.0f öre dearer than when the heat is bought back (need %d): comfort" % (diff, gain))
        return "comfort", price
    after = later[:4]   # heat stored in a boost covers the next few hours
    diff = sum(after) / len(after) - here if after else 0
    if diff >= gain:
        return "boost", price
    print("cheap hour, but only %.0f öre cheaper than the hours after it (need %d): comfort" % (diff, gain))
    return "comfort", price


def wanted(m, baseline, c, cfg):
    floor = c.get("min", cfg["min_temp"])
    t = baseline
    if m == "saving" and baseline > floor:
        t = max(floor, baseline - cfg["setback"])
    elif m == "boost" and baseline > floor:
        t = min(c.get("max", baseline + cfg["boost"]), baseline + cfg["boost"])
    return round(t * 2) / 2


def main():
    cmd = next((a for a in sys.argv[1:] if not a.startswith("--")), "run")
    if not os.environ.get("ADAX_CLIENT_ID") or not os.environ.get("ADAX_CLIENT_SECRET"):
        print("ADAX_CLIENT_ID / ADAX_CLIENT_SECRET are not set: nothing to do")
        return
    token = get_token()
    rooms = get_rooms(token)
    if cmd == "rooms":
        for r in rooms:
            print("%-24s id %-8s target %s  now %s" % (r.get("name"), r.get("id"), degrees(r.get("targetTemperature")),
                                                      degrees(r.get("temperature"))))
        return
    with open("adax.json") as f:
        cfg = json.load(f)
    if not cfg["rooms"]:
        print("adax.json has no rooms yet: run 'rooms', then add them")
        return
    now = datetime.datetime.now(TZ)
    m, price = mode(now, cfg)
    print("%s, hour %02d, price %s: %s" % (now.strftime("%a %d %b"), now.hour,
                                          "%.0f öre" % price if price is not None else "unknown", m))
    try:
        with open(STATE) as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}
    by_name = {r.get("name"): r for r in rooms}
    changes = []
    for name, c in cfg["rooms"].items():
        r = by_name.get(name)
        if not r:
            print("room not found in Adax:", name)
            continue
        cur = degrees(r.get("targetTemperature"))
        if cur is None:
            continue
        last = state.get(str(r["id"]))
        # still what we set last time: the baseline stands; otherwise you or the schedule changed it
        baseline = last["baseline"] if last and abs(cur - last["set"]) < 0.05 else cur
        want = wanted(m, baseline, c, cfg)
        state[str(r["id"])] = {"baseline": baseline, "set": want}
        # Adax can keep reporting the schedule's target while our change is in force, so also send when we
        # need to undo what we set last time, even if the reported target already looks right.
        if abs(cur - want) < 0.05 and not (last and abs(last["set"] - want) >= 0.05):
            print("  %-20s stays at %.1f (baseline %.1f)" % (name, want, baseline))
            continue
        print("  %-20s %.1f -> %.1f (baseline %.1f)" % (name, cur, want, baseline))
        changes.append({"id": r["id"], "targetTemperature": str(int(round(want * 100)))})
    if DRY:
        return
    if changes:
        call(API + "/rest/v1/control/", {"rooms": changes}, token=token)
    with open(STATE, "w") as f:
        json.dump(state, f)


if __name__ == "__main__":
    main()
