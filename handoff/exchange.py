"""Local SQLite broker for the Commons research handoff."""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from rea_core.validation import validate_document
from rea_orchestrator.dispatcher import Dispatcher
from rea_orchestrator.models import TaskRequest
from rea_orchestrator.registry import WorkerRegistry

from .codec import REVIEW_METHOD, digest, encode, sha
from .workers import ID, MAX_FIXTURE, QUESTIONS, STATES, WORKERS, worker

VERSION = "0.1.0"
CORE_COMMIT = "03ebef70fe8f84a98d04a8c7d9b146f38c794bd1"
ORCHESTRATOR_COMMIT = "1629ea583c933c282504a671c7504687702b08f2"
TASK_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z")
HEX = re.compile(r"[a-f0-9]{64}\Z")
REF_SHA = re.compile(r"[a-f0-9]{40}\Z")
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z")
BRANCH = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,119}\Z")
EXTENSION = "https://github.com/DerekWiner/alvearium-commons/handoff"


class HandoffError(Exception):
    pass


def require(condition, code):
    if not condition:
        raise HandoffError(code)


def now():
    return datetime.now(timezone.utc).isoformat()


def safe_read(path, limit):
    with Path(path).open("rb") as stream:
        content = stream.read(limit + 1)
    require(len(content) <= limit, "input_too_large")
    return content


def sha_matches(value, expected):
    return isinstance(expected, str) and HEX.fullmatch(expected) and sha(value) == expected


def result_ok(scope, result):
    if not isinstance(result, dict):
        return False
    def count(n):
        return type(n) is int and 0 <= n <= MAX_FIXTURE

    if scope == "states":
        counts = result.get("stateCounts")
        return (set(result) == {"stateCounts"} and isinstance(counts, dict) and
                set(counts) == set(STATES) and all(count(n) for n in counts.values()))

    ids = result.get("completedResources")
    return (set(result) == {"uniqueEvents", "duplicateRows", "completedResources"} and
            count(result["uniqueEvents"]) and count(result["duplicateRows"]) and
            isinstance(ids, list) and len(ids) <= result["uniqueEvents"] and
            all(isinstance(item, str) and ID.fullmatch(item) for item in ids) and
            ids == sorted(set(ids)))


class Exchange:
    """Broker methods are trusted local operator operations, with no OS identity claim."""

    def __init__(self, database):
        self.db = sqlite3.connect(database, timeout=5, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY, request BLOB NOT NULL, fixture BLOB NOT NULL,
                approval BLOB
            );
            CREATE TABLE IF NOT EXISTS commits (
                task_id TEXT NOT NULL REFERENCES tasks(id), role TEXT NOT NULL,
                payload BLOB NOT NULL, digest TEXT NOT NULL, PRIMARY KEY(task_id, role)
            );
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id),
                event TEXT NOT NULL, timestamp TEXT NOT NULL, detail TEXT
            );
        """)

    def close(self):
        self.db.close()

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.rollback()
            raise
        else:
            self.db.commit()

    def event(self, task_id, event, detail=None):
        self.db.execute("INSERT INTO events(task_id,event,timestamp,detail) VALUES(?,?,?,?)",
                        (task_id, event, now(), detail))

    def task(self, task_id):
        row = self.db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        require(row is not None, "unknown_task")
        return row

    def committed(self, task_id, role):
        row = self.db.execute("SELECT payload,digest FROM commits WHERE task_id=? AND role=?",
                              (task_id, role)).fetchone()
        if row is not None:
            require(sha_matches(row["payload"], row["digest"]), "committed_record_integrity_failure")
        return row

    def write_commit(self, task_id, role, payload):
        data = encode(payload)
        commitment = sha(data)
        self.db.execute("INSERT INTO commits VALUES(?,?,?,?)", (task_id, role, data, commitment))
        self.event(task_id, role + "_committed", commitment)
        return commitment

    def stage(self, task_id, fixture, input_digest, scope="summary", parent=None, initiator=None, assignment=None):
        require(isinstance(task_id, str) and TASK_ID.fullmatch(task_id), "invalid_task_id")
        require(scope in QUESTIONS, "scope_denied")
        if not sha_matches(fixture, input_digest):
            raise HandoffError("input_digest_mismatch")
        require(len(fixture) <= MAX_FIXTURE, "input_too_large")
        require(initiator in {None, "hermes", "codex"}, "invalid_agent_role")
        if assignment is not None:
            repo, branch, revision = assignment
            require(REPO.fullmatch(repo) and BRANCH.fullmatch(branch) and ".." not in branch
                    and all(p and not p.startswith(".") and not p.endswith(".lock") for p in branch.split("/"))
                    and not branch.endswith(".") and REF_SHA.fullmatch(revision),
                    "invalid_repository_assignment")
        try:
            fixture.decode("utf-8")
        except UnicodeDecodeError:
            raise HandoffError("invalid_fixture_encoding") from None
        with self.transaction():
            lineage = None
            if scope == "states":
                require(parent is not None and parent != task_id, "follow_on_requires_parent")
                parent_task = json.loads(self.task(parent)["request"])
                resolved = self.committed(parent, "reconciliation")
                require(resolved is not None and json.loads(resolved["payload"])["status"] == "agreed",
                        "parent_not_reconciled")
                require(parent_task["input"]["scope"] == "summary" and
                        parent_task["input"]["sha256"] == input_digest, "parent_scope_or_digest_mismatch")
                lineage = {"relationship": "derived-from", "parent_task_id": parent,
                           "parent_receipt_sha256": resolved["digest"]}
            else:
                require(parent is None, "parent_not_allowed_for_summary")
            metadata = {"question": QUESTIONS[scope], "allowed_workers": list(WORKERS),
                        "network_access_requested": False, "lineage": lineage}
            if initiator is not None:
                metadata["initiator"] = initiator
                metadata["reviewer"] = "codex" if initiator == "hermes" else "hermes"
            if assignment is not None:
                metadata["github_assignment"] = {"repository": repo, "branch": branch, "commit": revision}
            request = TaskRequest.from_dict({
                "task_id": task_id, "specialist": "fixture.resource-events",
                "input": {"scope": scope, "sha256": input_digest},
                "timeout_seconds": 5, "requires_approval": True, "idempotency_key": task_id,
                "metadata": metadata,
            }).to_dict()
            raw = encode(request)
            current = self.db.execute("SELECT request,fixture FROM tasks WHERE id=?", (task_id,)).fetchone()
            if current:
                require(current["request"] == raw and current["fixture"] == fixture, "task_identity_conflict")
            else:
                self.db.execute("INSERT INTO tasks(id,request,fixture) VALUES(?,?,?)", (task_id, raw, fixture))
                self.event(task_id, "staged")
        return {"task_id": task_id, "request_sha256": sha(raw), "scope": scope,
                "input_sha256": input_digest, "question": QUESTIONS[scope],
                "allowed_workers": list(WORKERS), "lineage": lineage,
                "roles": {key: metadata[key] for key in ("initiator", "reviewer") if key in metadata},
                "github_assignment": metadata.get("github_assignment"), "status": "staged"}

    def status(self, task_id):
        """Return resumable state and commitment references, without opening findings."""
        with self.transaction():
            row = self.task(task_id)
            request = json.loads(row["request"])
            commitments = {}
            for role in ("producer", "review", "reconciliation"):
                result = self.committed(task_id, role)
                if result is not None:
                    commitments[role] = result["digest"]
            return {"task_id": task_id, "request_sha256": sha(row["request"]),
                    "approved": row["approval"] is not None, "commitments": commitments,
                    "scope": request["input"]["scope"], "input_sha256": request["input"]["sha256"],
                    "assignment": request["metadata"].get("github_assignment"),
                    "lineage": request["metadata"]["lineage"]}

    def approve(self, task_id, request_digest):
        with self.transaction():
            row = self.task(task_id)
            require(sha_matches(row["request"], request_digest), "approval_digest_mismatch")
            if row["approval"] is None:
                approval = {"request_sha256": request_digest, "approved_at": now(),
                            "authority": "local-operator-declared"}
                self.db.execute("UPDATE tasks SET approval=? WHERE id=?", (encode(approval), task_id))
                self.event(task_id, "approved", request_digest)
        return {"task_id": task_id, "status": "approved", "request_sha256": request_digest}

    def ticket(self, task_id):
        row = self.task(task_id)
        require(row["approval"] is not None, "approval_required")
        request, approval = json.loads(row["request"]), json.loads(row["approval"])
        require(sha_matches(row["request"], approval["request_sha256"]), "approval_digest_mismatch")
        require(sha_matches(row["fixture"], request["input"]["sha256"]), "input_digest_mismatch")
        return {"version": VERSION, "request": request, "approval": approval,
                "fixture_utf8": row["fixture"].decode("utf-8")}

    def produce(self, task_id, worker_id):
        with self.transaction():
            ticket = self.ticket(task_id)
            require(worker_id in ticket["request"]["metadata"]["allowed_workers"] and worker_id in WORKERS,
                    "worker_outside_approved_scope")
            prior = self.committed(task_id, "producer")
            if prior is not None:
                return {"task_id": task_id, "status": "already_committed", "commitment": prior["digest"]}
            self.event(task_id, "producer_started", worker_id)

        request = TaskRequest.from_dict({**ticket["request"], "specialist": worker_id})
        data = ticket["fixture_utf8"].encode()
        registry = WorkerRegistry()
        registry.register(worker_id, lambda task: worker(data, task["scope"], worker_id))
        dispatched = Dispatcher(registry).dispatch(request, approved=True)
        with self.transaction():
            prior = self.committed(task_id, "producer")
            if prior is not None:
                return {"task_id": task_id, "status": "already_committed", "commitment": prior["digest"]}
            if dispatched.status.value != "completed":
                code = dispatched.status.value
                # Dispatcher exception text is deliberately excluded from the exchange.
                self.event(task_id, "producer_failed", code)
                return {"task_id": task_id, "status": code, "worker_id": worker_id}
            require(digest(self.ticket(task_id)) == digest(ticket), "task_changed_during_dispatch")
            result = dispatched.output
            require(result_ok(request.input["scope"], result), "invalid_worker_result")
            record = investigation(ticket, "producer", worker_id, result, dispatched.finished_at)
            payload = receipt(ticket, worker_id, result, record)
            payload["dispatch"] = {"status": dispatched.status.value, "started_at": dispatched.started_at,
                                   "finished_at": dispatched.finished_at, "elapsed_seconds": dispatched.elapsed_seconds}
            commitment = self.write_commit(task_id, "producer", payload)
        return {"task_id": task_id, "status": "committed", "commitment": commitment, "worker_id": worker_id}

    def submit_review(self, task_id, submission):
        with self.transaction():
            ticket = self.ticket(task_id)
            require(isinstance(submission, dict) and
                    set(submission) == {"task_id", "ticket_sha256", "method_id", "result"},
                    "invalid_review_envelope")
            require(submission["task_id"] == task_id and submission["ticket_sha256"] == digest(ticket),
                    "review_ticket_mismatch")
            require(submission["method_id"] == REVIEW_METHOD, "review_method_not_allowed")
            result = submission["result"]
            require(result_ok(ticket["request"]["input"]["scope"], result), "invalid_review_result")
            prior = self.committed(task_id, "review")
            if prior is not None:
                require(json.loads(prior["payload"])["submission_sha256"] == digest(submission),
                        "review_commit_conflict")
                return {"task_id": task_id, "status": "already_committed", "commitment": prior["digest"]}
            record = investigation(ticket, "review", REVIEW_METHOD, result, now())
            payload = receipt(ticket, REVIEW_METHOD, result, record)
            payload["submission_sha256"] = digest(submission)
            commitment = self.write_commit(task_id, "review", payload)
        return {"task_id": task_id, "status": "committed", "commitment": commitment}

    def reconcile(self, task_id):
        with self.transaction():
            ticket = self.ticket(task_id)
            p, r = (self.committed(task_id, role) for role in ("producer", "review"))
            require(p is not None and r is not None, "both_commitments_required")
            prior = self.committed(task_id, "reconciliation")
            if prior is not None:
                return json.loads(prior["payload"])
            producer, review = json.loads(p["payload"]), json.loads(r["payload"])
            for record in (producer, review):
                require(record["ticket_sha256"] == digest(ticket) and
                        record["result_sha256"] == digest(record["result"]) and
                        record["investigation_sha256"] == digest(record["investigation"]) and
                        not validate_document(record["investigation"]), "receipt_integrity_failure")
            fields = [key for key in producer["result"] if producer["result"][key] != review["result"][key]]
            payload = {
                "operation": "reconcile", "timestamp": now(), "task_id": task_id,
                "status": "conflict" if fields else "agreed", "different_fields": fields,
                "producer_commitment": p["digest"], "review_commitment": r["digest"],
                "producer": producer, "review": review,
                "lineage": ticket["request"]["metadata"]["lineage"],
                "limitations": [
                    "Logical broker disclosure gate, without OS isolation or authenticated agent identity.",
                    "Digests cover compared content. They are not signatures or evidence of policy enforcement outside this broker.",
                ],
            }
            self.write_commit(task_id, "reconciliation", payload)
            return payload


def investigation(ticket, role, method, result, timestamp):
    request = ticket["request"]
    statement = encode(result).decode().strip()
    record = {
        "schema": "https://rea.dev/schemas/investigation", "schema_version": "1.0.0",
        "investigation_id": request["task_id"] + "." + role, "created_at": timestamp,
        "question": request["metadata"]["question"], "status": "completed",
        "artifacts": [{"artifact_id": "fixture", "kind": "file", "description": "Synthetic resource event log",
                       "media_type": "text/csv", "sha256": request["input"]["sha256"]}],
        "methods": [{"method_id": "analysis", "name": method, "tool": method, "tool_version": VERSION,
                     "execution_mode": "static_analysis", "network_access": False}],
        "evidence": [{"evidence_id": "computed",
                      "evidence_type": "observation" if role == "producer" else "reported_claim",
                      "statement": statement, "artifact_ids": ["fixture"], "method_ids": ["analysis"],
                      "observed_at": timestamp}],
        "findings": [{"finding_id": "result", "statement": statement, "evidence_ids": ["computed"],
                      "confidence": 1, "status": "supported"}],
        "limitations": ["Synthetic event history only. Worker labels are declared, not authenticated."],
        "extensions": {EXTENSION: {"role": role, "lineage": request["metadata"]["lineage"]}},
    }
    require(not validate_document(record), "rea_core_validation_failed")
    return record


def receipt(ticket, worker_id, result, record):
    return {"operation": "local-research-receipt", "version": VERSION,
            "task_id": ticket["request"]["task_id"], "scope": ticket["request"]["input"]["scope"],
            "approval": ticket["approval"], "worker_id": worker_id,
            "worker_identity": "declared", "input_sha256": ticket["request"]["input"]["sha256"],
            "ticket_sha256": digest(ticket), "result": result, "result_sha256": digest(result),
            "investigation": record, "investigation_sha256": digest(record),
            "expected_rea_core_commit": CORE_COMMIT, "expected_rea_orchestrator_commit": ORCHESTRATOR_COMMIT,
            "declared_roles": {key: ticket["request"]["metadata"][key] for key in ("initiator", "reviewer")
                               if key in ticket["request"]["metadata"]},
            "github_assignment": ticket["request"]["metadata"].get("github_assignment"),
            "network": "no_network_calls_in_demonstration_code", "isolation": "not_enforced"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    for action in ("stage", "approve", "produce", "export-review", "submit-review", "reconcile", "status"):
        p = commands.add_parser(action)
        p.add_argument("task_id")
        if action == "stage":
            p.add_argument("fixture")
            p.add_argument("sha256")
            p.add_argument("--scope", choices=QUESTIONS, default="summary")
            p.add_argument("--parent")
            p.add_argument("--initiator", choices=("hermes", "codex"))
            p.add_argument("--github-assignment", nargs=3, metavar=("OWNER/REPO", "BRANCH", "SHA"))
        if action == "approve":
            p.add_argument("request_sha256")
        if action == "produce":
            p.add_argument("--worker", default=WORKERS[0])
        if action == "submit-review":
            p.add_argument("submission")
    args = parser.parse_args()
    broker = Exchange(args.db)
    try:
        task = args.task_id
        handlers = {
            "stage": lambda: broker.stage(task, safe_read(args.fixture, MAX_FIXTURE), args.sha256,
                                          args.scope, args.parent, args.initiator, args.github_assignment),
            "approve": lambda: broker.approve(task, args.request_sha256),
            "produce": lambda: broker.produce(task, args.worker),
            "export-review": lambda: broker.ticket(task),
            "submit-review": lambda: broker.submit_review(task, json.loads(safe_read(args.submission, MAX_FIXTURE))),
            "reconcile": lambda: broker.reconcile(task),
            "status": lambda: broker.status(task),
        }
        output = handlers[args.command]()
        print(json.dumps(output, ensure_ascii=True, sort_keys=True))
        return 1 if output.get("status") in {"failed", "timed_out", "conflict"} else 0
    except HandoffError as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}), file=sys.stderr)
        return 2
    except (ValueError, OSError, sqlite3.Error):
        print(json.dumps({"status": "failed", "reason": "exchange_io_or_format_error"}), file=sys.stderr)
        return 1
    finally:
        broker.close()


if __name__ == "__main__":
    raise SystemExit(main())
