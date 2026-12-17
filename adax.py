"""Adax heaters against the Swedish spot electricity price (SE1-SE4), run every hour by GitHub Actions.

python3 adax.py rooms    list your rooms (names, ids, temperatures) so you can fill in adax.json
python3 adax.py run      set each configured room's target temperature from the current hour's price
Add --dry to print what would change instead of changing it.

Secrets (environment): ADAX_CLIENT_ID (the Account ID in the Adax WiFi app) and
ADAX_CLIENT_SECRET (a password from Account > Remote user client API > Add credential).
Rules (adax.json): the heater's own target (set by you or by the schedule in the Adax app) is the baseline. An hour
is a setback hour, `setback` degrees down (never below a room's `min`, or `min_temp`), when its price is at least
`min_gain_ore` above the cheapest of the next `lookahead_hours` hours: the heat is then bought back clearly cheaper.
One of the day's `cheap_hours` cheapest hours is a boost hour, `boost` degrees up, when the next six hours include one
at least `min_gain_ore` dearer. Otherwise a room sits at its baseline. If the day's prices barely differ (less than
`min_spread_ore`) or can't be fetched, everything stays at the baseline.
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


def mode(now, cfg):
    """('saving' | 'boost' | 'comfort', this hour's price in öre or None)"""
    area = cfg.get("area", "SE3")
    try:
        ore = prices_for(now.date(), area)
    except Exception as e:
        print("no prices, staying at comfort:", e)
        return "comfort", None
    price = ore.get(now.hour)
    if len(ore) < 23 or price is None or max(ore.values()) - min(ore.values()) < cfg["min_spread_ore"]:
        return "comfort", price
    # Prices climb and fall over several hours, so compare this hour with the coming ones (tomorrow's are out
    # after about 13:00) rather than with the hour next to it.
    ahead = cfg.get("lookahead_hours", 8)
    later = [ore[h] for h in range(now.hour + 1, 24) if h in ore]
    if len(later) < ahead:
        try:
            nxt = prices_for(now.date() + datetime.timedelta(days=1), area)
            later += [nxt[h] for h in sorted(nxt)]
        except Exception:
            pass
    later = later[:ahead]
    if not later:
        return "comfort", price
    gain = cfg.get("min_gain_ore", 50)
    # Setback: the heat not used now is bought back later; worth it when that can happen clearly cheaper.
    if price - min(later) >= gain:
        return "saving", price
    # Boost: one of the day's cheapest hours, with clearly dearer hours coming that the stored heat helps cover.
    cheap = cfg["cheap_hours"]
    if now.hour in (sorted(ore, key=ore.get)[:cheap] if cheap > 0 else []) and max(later[:6]) - price >= gain:
        return "boost", price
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
