#!/usr/bin/env python3
"""Run once a day by .github/workflows/calendar.yml, so that the phones never call the calendar services themselves.

Writes calendar/occasions.json (first day of every lunar month, from theshia.org) and calendar/days.json (official days
off of this and the next two Shamsi months, from holidayapi.ir). A service that fails leaves its saved data as it is,
and the run ends with an error so GitHub sends an e-mail."""
import datetime as dt, json, pathlib, sys, time, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent / "calendar"
WEEKDAYS = {"شنبه", "یکشنبه", "یک‌شنبه", "دوشنبه", "دو‌شنبه", "سه‌شنبه", "سه شنبه", "چهارشنبه", "چهار‌شنبه", "پنجشنبه", "پنج‌شنبه", "جمعه"}


def get(url):
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "AvayeSepehr-calendar/1.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as error:
            last = error
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"{url}: {last}")


def jalali(g):
    """Gregorian date to (year, month, day) of the Shamsi calendar."""
    before = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    y2 = g.year + 1 if g.month > 2 else g.year
    days = 355666 + 365 * g.year + (y2 + 3) // 4 - (y2 + 99) // 100 + (y2 + 399) // 400 + g.day + before[g.month - 1]
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    return (jy, 1 + days // 31, 1 + days % 31) if days < 186 else (jy, 7 + (days - 186) // 30, 1 + (days - 186) % 30)


def lunar_guess(g):
    """Approximate lunar (year, month); the run starts two months earlier, so being a day or two off does not matter."""
    months = int((g - dt.date(622, 7, 19)).days / 29.530589)
    return months // 12 + 1, months % 12 + 1


def valid(starts):
    keys = sorted(starts)
    for a, b in zip(keys, keys[1:]):
        (ay, am), (by, bm) = (map(int, k.split("-")) for k in (a, b))
        gap = (dt.date.fromisoformat(starts[b]) - dt.date.fromisoformat(starts[a])).days
        if by * 12 + bm != ay * 12 + am + 1 or gap not in (29, 30):
            return False
    return True


def lunar_months(today):
    y, m = lunar_guess(today)
    m -= 2
    if m < 1:
        y, m = y - 1, m + 12
    out = {}
    for _ in range(16):
        o = get(f"https://theshia.org/api/v1/hijri?calendar=iran&hy={y}&hm={m}")
        if o.get("calendarUsed") not in ("iran", "moonsighting"):
            break
        start = dt.date.fromisoformat(o["gregorianStart"][:10])
        out[f"{y}-{m:02d}"] = start.isoformat()
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        if o.get("monthLength") in (29, 30):
            out[f"{y}-{m:02d}"] = (start + dt.timedelta(o["monthLength"])).isoformat()
        time.sleep(1)
    if len(out) < 3 or not valid(out):
        raise RuntimeError("lunar months are missing or do not join")
    return out


def official_days(today):
    wanted = []
    y, m, _ = jalali(today)
    for _ in range(3):
        wanted.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    out = {}
    day = today - dt.timedelta(45)
    while day < today + dt.timedelta(95):
        jy, jm, jd = jalali(day)
        if (jy, jm) in wanted:
            o = get(f"https://holidayapi.ir/jalali/{jy}/{jm:02d}/{jd:02d}")
            events = [[e.get("description", "").strip(), bool(e.get("is_holiday")), bool(e.get("is_religious"))] for e in o["events"]]
            events = [e for e in events if e[0] and e[0] not in WEEKDAYS]
            holiday = any(e[1] for e in events) and bool(o["is_holiday"])
            events = [e for e in events if e[1] and not e[0].startswith("[")]  # only the days off
            out[day.isoformat()] = {"h": holiday, "e": events}
            time.sleep(1)
        day += dt.timedelta(1)
    return out


FIXED_HOLIDAYS = {(1, 1), (1, 2), (1, 3), (1, 4), (1, 12), (1, 13), (3, 14), (3, 15), (11, 22), (12, 29)}  # Shamsi


def check_days(fresh, old):
    """Refuse an answer that looks broken, so that the saved days stay as they are."""
    missing = [k for k, v in fresh.items() if jalali(dt.date.fromisoformat(k))[1:] in FIXED_HOLIDAYS and not v["h"]]
    if missing:
        raise RuntimeError(f"fixed holidays are missing: {', '.join(sorted(missing))}")
    lost = [k for k, v in fresh.items() if old.get(k, {}).get("h") and not v["h"]]
    if len(lost) > 3:
        raise RuntimeError(f"too many saved holidays disappeared: {', '.join(sorted(lost))}")


def load(name):
    path = ROOT / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save(name, data):
    (ROOT / name).write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def main():
    today = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=3, minutes=30)).date()
    failed = []
    try:
        fresh = lunar_months(today)
        data = load("occasions.json")
        merged = {**data.get("hijriMonthStarts", {}), **fresh}
        starts = merged if valid(merged) else fresh
        if starts != data.get("hijriMonthStarts"):
            data.update(version=int(data.get("version", 0)) + 1, updated=today.isoformat(), hijriMonthStarts=starts)
            save("occasions.json", data)
    except Exception as error:
        failed.append(f"theshia.org: {error}")
    try:
        fresh = official_days(today)
        old = load("days.json").get("days", {})
        check_days(fresh, old)
        oldest = (today - dt.timedelta(45)).isoformat()
        days = {k: v for k, v in {**old, **fresh}.items() if k >= oldest}
        if days != old:
            save("days.json", {"updated": today.isoformat(), "days": days})
    except Exception as error:
        failed.append(f"holidayapi.ir: {error}")
    if failed:
        sys.exit("\n".join(failed))


if __name__ == "__main__":
    main()
