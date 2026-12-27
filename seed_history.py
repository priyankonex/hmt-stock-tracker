"""Idempotent seeder for kohinoor_state.json with all 65 verified 2026 HMT Kohinoor B1 dial-days."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

STATE_FILE = Path("kohinoor_state.json")
IST = timezone(timedelta(hours=5, minutes=30))

# Format: (product_id, display_name, [(ist_or_date_str, qty, note), ...])
# Exact-timestamp entries use "DD Mon YYYY, HH:MM AM/PM IST"; date-only Reddit 2026 audit entries use "DD Mon YYYY".
SEED_DATA = [
    (
        "product-1098-hmt-kohinoor-quartz-b1-maroon",
        "HMT Kohinoor Quartz B1 Maroon",
        [
            ("20 Jan 2026", None, "2026 log"),
            ("27 Jan 2026", None, "2026 log"),
            ("29 Jan 2026", None, "2026 log"),
            ("31 Jan 2026", None, "2026 log"),
            ("11 Feb 2026", None, "2026 log"),
            ("19 Feb 2026", None, "2026 log"),
            ("23 Mar 2026", None, "2026 log"),
            ("02 Jun 2026, 09:34 AM IST", None, None),
            ("19 Dec 2026, 07:49 PM IST", 50, None),
            ("21 Dec 2026, 11:48 AM IST", 6, None),
        ],
    ),
    (
        "product-1153-hmt-kohinoor-quartz-b1-black",
        "HMT Kohinoor Quartz B1 Black",
        [
            ("28 Jan 2026", None, "2026 log"),
            ("29 Jan 2026", None, "2026 log"),
            ("31 Jan 2026", None, "2026 log"),
            ("11 Feb 2026", None, "2026 log"),
            ("18 Feb 2026", None, "2026 log"),
            ("19 Feb 2026", None, "2026 log"),
            ("23 Mar 2026", None, "2026 log"),
            ("25 Nov 2026", None, "2026 log"),
            ("21 Dec 2026, 01:45 PM IST", 54, None),
            ("21 Dec 2026, 02:22 PM IST", 1, None),
            ("21 Dec 2026, 02:28 PM IST", 1, None),
        ],
    ),
    (
        "product-1112-hmt-kohinoor-quartz-b1-pink-sunray",
        "HMT Kohinoor Quartz B1 Pink Sunray",
        [
            ("29 Jan 2026", None, "2026 log"),
            ("31 Jan 2026", None, "2026 log"),
            ("07 Feb 2026", None, "2026 log"),
            ("11 Feb 2026", None, "2026 log"),
            ("19 Feb 2026", None, "2026 log"),
            ("07 Nov 2026", None, "2026 log"),
            ("25 Nov 2026, 04:11 PM IST", None, None),
            ("19 Dec 2026, 05:18 PM IST", None, "missed"),
            ("21 Dec 2026, 01:45 PM IST", 75, None),
            ("24 Dec 2026, 02:12 PM IST", 1, None),
        ],
    ),
    (
        "product-1148-hmt-kohinoor-quartz-b1-silver",
        "HMT Kohinoor Quartz B1 Silver",
        [
            ("23 Jan 2026", None, "2026 log"),
            ("31 Jan 2026", None, "2026 log"),
            ("07 Feb 2026", None, "2026 log"),
            ("18 Feb 2026", None, "2026 log"),
            ("19 Feb 2026", None, "2026 log"),
            ("10 Mar 2026", None, "2026 log"),
            ("24 Mar 2026", None, "2026 log"),
            ("28 Nov 2026, 04:12 PM IST", None, None),
        ],
    ),
    (
        "product-1108-hmt-kohinoor-quartz-b1-light-blue-sunray",
        "HMT Kohinoor Quartz B1 Light Blue Sunray",
        [
            ("07 Jan 2026", None, "2026 log"),
            ("14 Jan 2026", None, "2026 log"),
            ("29 Jan 2026", None, "2026 log"),
            ("31 Jan 2026", None, "2026 log"),
            ("11 Feb 2026", None, "2026 log"),
            ("19 Feb 2026", None, "2026 log"),
            ("20 Feb 2026", None, "2026 log"),
            ("22 Dec 2026, 11:49 AM IST", 49, None),
            ("22 Dec 2026, 12:10 PM IST", 8, None),
        ],
    ),
    (
        "product-1103-hmt-kohinoor-quartz-b1-grey",
        "HMT Kohinoor Quartz B1 Grey",
        [
            ("13 Feb 2026", None, "2026 log"),
            ("14 Feb 2026", None, "2026 log"),
            ("18 Feb 2026", None, "2026 log"),
            ("19 Feb 2026", None, "2026 log"),
            ("07 Nov 2026", None, "2026 log"),
            ("25 Nov 2026, 04:11 PM IST", None, None),
            ("19 Dec 2026, 05:19 PM IST", None, "missed"),
            ("19 Dec 2026, 07:49 PM IST", 50, None),
            ("21 Dec 2026, 11:48 AM IST", 10, None),
            ("21 Dec 2026, 01:39 PM IST", 85, None),
            ("24 Dec 2026, 02:11 PM IST", 2, None),
        ],
    ),
    (
        "product-1171-hmt-kohinoor-quartz-b1-dark-blue-sunray",
        "HMT Kohinoor Quartz B1 Dark Blue Sunray",
        [
            ("07 Nov 2026", None, "2026 log"),
            ("28 Nov 2026, 04:12 PM IST", None, None),
            ("19 Dec 2026, 05:19 PM IST", 10, None),
            ("19 Dec 2026, 07:50 PM IST", 50, None),
            ("21 Dec 2026, 11:48 AM IST", 5, None),
            ("21 Dec 2026, 01:39 PM IST", 32, None),
            ("21 Dec 2026, 01:57 PM IST", 1, None),
            ("21 Dec 2026, 02:02 PM IST", None, None),
            ("22 Dec 2026", None, "2026 log"),
            ("23 Dec 2026, 02:00 PM IST", 10, None),
            ("24 Dec 2026, 02:12 PM IST", 1, None),
        ],
    ),
    (
        "product-1111-hmt-kohinoor-quartz-b1-green-hq",
        "HMT Kohinoor Quartz B1 Green HQ",
        [
            ("29 Jan 2026", None, "2026 log"),
            ("31 Jan 2026", None, "2026 log"),
            ("19 Feb 2026", None, "2026 log"),
            ("23 Mar 2026", None, "2026 log"),
        ],
    ),
    (
        "product-1104-hmt-kohinoor-quartz-b1-yellow",
        "HMT Kohinoor Quartz B1 Yellow",
        [
            ("07 Jan 2026", None, "2026 log"),
            ("14 Jan 2026", None, "2026 log"),
            ("20 Feb 2026", None, "2026 log"),
            ("21 Dec 2026, 01:45 PM IST", 38, None),
        ],
    ),
]


def parse_ist_ts(ist_str: str) -> int:
    clean = ist_str.replace(" IST", "").strip()
    if "," in clean:
        dt = datetime.strptime(clean, "%d %b %Y, %I:%M %p").replace(tzinfo=IST)
    else:
        dt = datetime.strptime(clean, "%d %b %Y").replace(hour=12, minute=0, tzinfo=IST)
    return int(dt.timestamp())


def main() -> None:
    if STATE_FILE.exists():
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    else:
        state = {"_baseline_done": True, "items": {}}

    items = state.setdefault("items", {})
    added = 0

    for pid, name, events in SEED_DATA:
        entry = items.setdefault(pid, {"status": "out_of_stock", "last_alerted_at": 0})
        entry.setdefault("name", name)
        hist = entry.setdefault("history", [])
        existing_keys = {(ev.get("ts", 0) // 60, ev.get("ist", "")) for ev in hist}
        existing_mins = {ev.get("ts", 0) // 60 for ev in hist}

        for ist_str, qty, note in events:
            ts = parse_ist_ts(ist_str)
            if (ts // 60) in existing_mins or (ts // 60, ist_str) in existing_keys:
                continue
            record = {"ts": ts, "ist": ist_str, "qty": qty}
            if note:
                record["note"] = note
            hist.append(record)
            existing_mins.add(ts // 60)
            added += 1

        hist.sort(key=lambda e: e.get("ts", 0))

    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(STATE_FILE)

    total = sum(len(v.get("history", [])) for v in items.values())
    print(f"Seeded {added} new drop records (total stored: {total} across {len(SEED_DATA)} dials).")


if __name__ == "__main__":
    main()