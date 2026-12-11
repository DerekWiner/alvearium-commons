"""Bounded synthetic workload. No dynamic imports, paths or external calls from requests."""
import csv
import io
import re
from itertools import groupby

ID = re.compile(r"[a-z][a-z0-9]{1,23}\Z")
STATES = ("cancelled", "completed", "confirmed", "declined", "requested")
WORKERS = ("fixture.resource-events.map", "fixture.resource-events.grouped")
QUESTIONS = {
    "summary": "How many distinct events and duplicates are present, and which resources have a completed event?",
    "states": "How many distinct events are recorded in each allowed state?",
}
MAX_FIXTURE = 16384


def parse(data):
    if len(data) > MAX_FIXTURE:
        raise ValueError("fixture_too_large")
    source = data.decode("utf-8")
    if '"' in source or "\r" in source.replace("\r\n", "\n"):
        raise ValueError("outside_fixture_csv_subset")
    reader = csv.reader(io.StringIO(source, newline=""), strict=True)
    if next(reader, []) != ["event_id", "resource_id", "state"]:
        raise ValueError("invalid_header")
    rows = []
    for row in reader:
        if len(row) != 3 or not ID.fullmatch(row[0]) or not ID.fullmatch(row[1]) or row[2] not in STATES:
            raise ValueError("invalid_row")
        rows.append(tuple(row))
    return rows


def dedupe_map(rows):
    seen = {}
    for row in rows:
        if row[0] in seen and seen[row[0]] != row:
            raise ValueError("conflicting_event")
        seen[row[0]] = row
    return list(seen.values())


def dedupe_grouped(rows):
    result = []
    for _, group in groupby(sorted(rows), key=lambda row: row[0]):
        versions = set(group)
        if len(versions) != 1:
            raise ValueError("conflicting_event")
        result.append(versions.pop())
    return result


def worker(data, scope, worker_id):
    dedupe = dedupe_map if worker_id == WORKERS[0] else dedupe_grouped
    rows = parse(data)
    unique = dedupe(rows)
    if scope == "states":
        return {"stateCounts": {s: sum(row[2] == s for row in unique) for s in STATES}}
    return {
        "uniqueEvents": len(unique),
        "duplicateRows": len(rows) - len(unique),
        "completedResources": sorted({r[1] for r in unique if r[2] == "completed"}),
    }
