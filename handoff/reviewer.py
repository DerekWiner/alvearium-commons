"""Independent file-only reviewer. This program never opens the broker database."""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

from .codec import REVIEW_METHOD, digest, sha

HEADER = "event_id,resource_id,state"
ROW = re.compile(r"([a-z][a-z0-9]{1,23}),([a-z][a-z0-9]{1,23}),(cancelled|completed|confirmed|declined|requested)")
STATES = ("cancelled", "completed", "confirmed", "declined", "requested")


def review(ticket):
    if not isinstance(ticket, dict) or set(ticket) != {"version", "request", "approval", "fixture_utf8"}:
        raise ValueError("invalid_review_packet")
    task = ticket["request"]
    scope = task["input"]["scope"]
    if (ticket["version"] != "0.1.0" or task["specialist"] != "fixture.resource-events" or
            set(task["input"]) != {"scope", "sha256"} or scope not in {"summary", "states"} or
            task["requires_approval"] is not True or task["metadata"]["network_access_requested"] is not False or
            ticket["approval"]["request_sha256"] != digest(task)):
        raise ValueError("outside_review_scope")
    fixture = ticket["fixture_utf8"]
    raw = fixture.encode()
    if len(raw) > 16384 or sha(raw) != task["input"]["sha256"]:
        raise ValueError("input_digest_mismatch")
    lines = fixture.replace("\r\n", "\n").split("\n")
    if lines and not lines[-1]:
        lines.pop()
    if not lines or lines[0] != HEADER:
        raise ValueError("invalid_header")
    matches = [ROW.fullmatch(line) for line in lines[1:]]
    if any(match is None for match in matches):
        raise ValueError("invalid_row")

    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE TABLE events (event_id TEXT, resource TEXT, state TEXT)")
        db.executemany("INSERT INTO events VALUES(?,?,?)", [m.groups() for m in matches])
        conflicts = db.execute("""
            SELECT 1 FROM (SELECT DISTINCT * FROM events)
            GROUP BY event_id HAVING COUNT(*) > 1 LIMIT 1
        """).fetchone()
        if conflicts:
            raise ValueError("conflicting_event")
        if scope == "states":
            counts = dict(db.execute("SELECT state, COUNT(DISTINCT event_id) FROM events GROUP BY state"))
            result = {"stateCounts": {key: counts.get(key, 0) for key in STATES}}
        else:
            unique = db.execute("SELECT COUNT(DISTINCT event_id) FROM events").fetchone()[0]
            completed = db.execute("SELECT DISTINCT resource FROM events WHERE state='completed' ORDER BY resource")
            result = {"uniqueEvents": unique, "duplicateRows": len(matches) - unique,
                      "completedResources": [row[0] for row in completed]}
    return {"task_id": task["task_id"], "ticket_sha256": digest(ticket), "method_id": REVIEW_METHOD, "result": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ticket")
    args = parser.parse_args()
    try:
        with Path(args.ticket).open("rb") as stream:
            raw = stream.read(70000)
        if len(raw) == 70000:
            raise ValueError("oversize")
        result = review(json.loads(raw))
    except (ValueError, TypeError, KeyError, AttributeError, OSError, sqlite3.Error):
        print(json.dumps({"status": "failed", "reason": "invalid_or_out_of_scope_review_packet"}), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
