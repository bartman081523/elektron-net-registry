#!/usr/bin/env python3
"""Validate the registry files.

This repository ships no binary: its "release" is the data in rate.json, pools.txt
and mempools.txt, which clients read directly from the default branch. The job of
this script is to keep a broken edit from reaching that branch, which is why it
runs in CI on every push instead of in a release step.

The two list files are not one-entry-per-line: every line is a quoted, comma
separated record terminated by a semicolon, for example

    "PPLNS", "Elektron PPLNS Pool", "https://pplns.elektron-net.org";

so the check parses that shape instead of guessing at hostnames.

Run with:  python3 -I tools/check-registry.py
"""

import json
import pathlib
import re
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXPECTED_TICKER = "ELEK"
QUOTES = {"USD", "EUR"}
POOL_KINDS = {"PPLNS", "SOLO"}

# A rate older than this is reported, not rejected: see check_rate().
STALE_WARN_DAYS = 30

# "A", "B", "C";   -> quoted fields and a terminating semicolon
RECORD = re.compile(r'^\s*"[^"]*"(?:\s*,\s*"[^"]*")*\s*;\s*$')

failures = []


def check(name, condition, detail=""):
    if condition:
        print(f"ok   {name}")
    else:
        print(f"FAIL {name}{': ' + detail if detail else ''}")
        failures.append(name)


def fields(line):
    return re.findall(r'"([^"]*)"', line)


def records_of(path):
    return [ln for ln in path.read_text().splitlines()
            if ln.strip() and not ln.strip().startswith("#")]


def check_rate():
    path = ROOT / "rate.json"
    if not path.exists():
        check("rate.json exists", False)
        return
    try:
        doc = json.loads(path.read_text())
    except json.JSONDecodeError as e:
        check("rate.json is valid JSON", False, str(e))
        return
    check("rate.json is valid JSON", True)

    check("ticker is ELEK", doc.get("ticker") == EXPECTED_TICKER, repr(doc.get("ticker")))

    updated = doc.get("updated_unix")
    # Consumers are lenient (the README documents both shapes), but the
    # registry is the producer: without a stamp no consumer can show the rate's
    # age, and a 73-day-old rate then looks exactly like a fresh one.
    check("updated_unix is present", isinstance(updated, int), repr(updated))
    if isinstance(updated, int):
        # Far in the future means seconds were written as milliseconds.
        check("updated_unix is not in the future", updated <= time.time() + 86400,
              "looks like milliseconds instead of seconds")
        # Staleness is reported, not enforced: a red build here would block
        # unrelated edits to pools.txt/mempools.txt, and a permanently red
        # default branch trains people to ignore red. The workflow turns this
        # into an annotation so the age is visible without opening the summary.
        age_days = (time.time() - updated) / 86400
        if age_days > STALE_WARN_DAYS:
            print(f"note: rate.json is {age_days:.0f} days old "
                  f"(warning threshold {STALE_WARN_DAYS}); the updater may be down")

    rates = doc.get("rates")
    check("rates is an object", isinstance(rates, dict), repr(type(rates)))
    if isinstance(rates, dict):
        check("rates is not empty", bool(rates))
        check("rates has exactly the quoted currencies",
              set(rates) == QUOTES, f"got {sorted(rates)}, expected {sorted(QUOTES)}")
        for name, value in rates.items():
            check(f"rate {name} is a positive number",
                  isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0,
                  repr(value))


def check_list(name, min_fields, max_fields, url_field):
    path = ROOT / name
    if not path.exists():
        check(f"{name} exists", False)
        return
    recs = records_of(path)
    check(f"{name} has records", bool(recs), f"{len(recs)} records")

    malformed = [ln for ln in recs if not RECORD.match(ln)]
    check(f"{name}: every record is quoted fields and a semicolon", not malformed,
          f"bad lines: {malformed[:3]}")

    counts = {len(fields(ln)) for ln in recs}
    check(f"{name}: field count is in range", counts and min(counts) >= min_fields
          and max(counts) <= max_fields,
          f"found {sorted(counts)}, expected {min_fields}..{max_fields} fields per record")

    urls = [fields(ln)[url_field] for ln in recs if len(fields(ln)) > url_field]
    bad = [u for u in urls if not u.startswith(("http://", "https://"))]
    check(f"{name}: the URL field is an http(s) URL", not bad, f"bad: {bad[:3]}")


def check_pools():
    path = ROOT / "pools.txt"
    if not path.exists():
        check("pools.txt exists", False)
        return
    kinds = {fields(ln)[0] for ln in records_of(path) if fields(ln)}
    unknown = kinds - POOL_KINDS
    check("pools.txt: kinds are known", not unknown,
          f"unknown: {sorted(unknown)}, known: {sorted(POOL_KINDS)}")
    check_list("pools.txt", 3, 3, url_field=2)


def main():
    check_rate()
    check_pools()
    check_list("mempools.txt", 2, 2, url_field=1)

    if failures:
        print(f"\n{len(failures)} check(s) failed")
        return 1
    print("\nthe registry data is consistent")
    return 0


if __name__ == "__main__":
    sys.exit(main())
