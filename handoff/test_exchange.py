"""End-to-end checks against the real pinned REA packages."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from rea_core.validation import validate_document

from handoff.codec import digest, sha
from handoff.exchange import Exchange, HandoffError
from handoff.reviewer import review
from handoff.workers import WORKERS

ROOT = Path(__file__).resolve().parent
FIXTURE = (ROOT / "fixture.csv").read_bytes()
EXPECTED = {"uniqueEvents": 7, "duplicateRows": 1, "completedResources": ["r01", "r02", "r05"]}
STATES = {"stateCounts": {"cancelled": 1, "completed": 3, "confirmed": 1, "declined": 1, "requested": 1}}


class ExchangeTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "exchange.sqlite"
        self.broker = Exchange(self.path)
        self.addCleanup(self.broker.close)

    def approved(self, task="fixture-1", data=FIXTURE, scope="summary", parent=None):
        staged = self.broker.stage(task, data, sha(data), scope, parent)
        self.broker.approve(task, staged["request_sha256"])
        return task

    def complete(self, task):
        self.broker.produce(task, WORKERS[0])
        self.broker.submit_review(task, review(self.broker.ticket(task)))
        return self.broker.reconcile(task)

    def test_baseline_and_blind_export(self):
        task = self.approved()
        original = self.broker.ticket(task)
        self.broker.produce(task, WORKERS[0])
        self.assertEqual(original, self.broker.ticket(task))
        self.assertEqual(set(original), {"version", "request", "approval", "fixture_utf8"})
        self.assertNotIn("completedResources", json.dumps(original))
        with self.assertRaisesRegex(HandoffError, "both_commitments_required"):
            self.broker.reconcile(task)
        self.broker.submit_review(task, review(original))
        r = self.broker.reconcile(task)
        self.assertEqual(r["status"], "agreed")
        self.assertEqual(r["producer"]["result"], EXPECTED)
        self.assertEqual(r["review"]["result"], EXPECTED)
        self.assertNotEqual(r["producer"]["worker_id"], r["review"]["worker_id"])
        self.assertEqual(r["producer"]["result_sha256"], digest(EXPECTED))
        self.assertFalse(validate_document(r["producer"]["investigation"]))
        self.assertEqual(r, self.broker.reconcile(task))

    def test_modified_input_and_corrupted_commit(self):
        with self.assertRaisesRegex(HandoffError, "input_digest_mismatch"):
            self.broker.stage("changed", FIXTURE + b"\n", sha(FIXTURE))
        task = self.approved()
        original = self.broker.ticket(task)
        original["fixture_utf8"] += "\n"
        with self.assertRaisesRegex(ValueError, "input_digest_mismatch"):
            review(original)
        self.complete(task)
        self.broker.db.execute("UPDATE commits SET payload=? WHERE task_id=? AND role='producer'",
                               (b"{}", task))
        with self.assertRaisesRegex(HandoffError, "committed_record_integrity_failure"):
            self.broker.reconcile(task)

    def test_unapproved_out_of_scope_and_wrong_ticket(self):
        with self.assertRaisesRegex(HandoffError, "scope_denied"):
            self.broker.stage("bad", FIXTURE, sha(FIXTURE), "download")
        task = "unauthorised"
        staged = self.broker.stage(task, FIXTURE, sha(FIXTURE))
        with self.assertRaisesRegex(HandoffError, "approval_required"):
            self.broker.produce(task, WORKERS[0])
        with self.assertRaisesRegex(HandoffError, "approval_digest_mismatch"):
            self.broker.approve(task, "0" * 64)
        self.broker.approve(task, staged["request_sha256"])
        with self.assertRaisesRegex(HandoffError, "worker_outside_approved_scope"):
            self.broker.produce(task, "arbitrary.worker")
        submitted = review(self.broker.ticket(task))
        submitted["ticket_sha256"] = "0" * 64
        with self.assertRaisesRegex(HandoffError, "review_ticket_mismatch"):
            self.broker.submit_review(task, submitted)

    def test_hard_exit_before_commit_and_replacement_worker(self):
        task = self.approved()
        # Exit while the result insert is in an uncommitted SQLite transaction.
        env = dict(os.environ)
        src = """
import os, sys
from handoff.exchange import Exchange
from handoff.workers import WORKERS
class Interrupted(Exchange):
    def write_commit(self, *args):
        super().write_commit(*args)
        os._exit(75)
Interrupted(sys.argv[1]).produce(sys.argv[2], WORKERS[0])
"""
        child = subprocess.run([sys.executable, "-B", "-c", src, str(self.path), task],
                               cwd=ROOT.parent, env=env, check=False, timeout=15)
        self.assertEqual(child.returncode, 75)
        self.assertIsNone(self.broker.committed(task, "producer"))
        self.assertEqual(self.broker.produce(task, WORKERS[1])["status"], "committed")
        self.assertEqual(self.broker.produce(task, WORKERS[0])["status"], "already_committed")
        self.broker.submit_review(task, review(self.broker.ticket(task)))
        resolved = self.broker.reconcile(task)
        self.assertEqual(resolved["producer"]["worker_id"], WORKERS[1])
        self.assertEqual(resolved["producer"]["result"], EXPECTED)
        observed = self.broker.db.execute("SELECT detail FROM events WHERE event='producer_started'").fetchall()
        self.assertEqual([x[0] for x in observed], list(WORKERS))

    def test_conflicting_findings_are_preserved(self):
        task = self.approved()
        submitted = review(self.broker.ticket(task))
        submitted["result"]["duplicateRows"] = 0
        self.broker.submit_review(task, submitted)
        self.broker.produce(task, WORKERS[0])
        r = self.broker.reconcile(task)
        self.assertEqual(r["status"], "conflict")
        self.assertEqual(r["different_fields"], ["duplicateRows"])
        self.assertEqual((r["producer"]["result"]["duplicateRows"], r["review"]["result"]["duplicateRows"]), (1, 0))
        self.assertEqual(self.broker.submit_review(task, submitted)["status"], "already_committed")
        submitted["result"]["duplicateRows"] = 1
        with self.assertRaisesRegex(HandoffError, "review_commit_conflict"):
            self.broker.submit_review(task, submitted)
        with self.assertRaisesRegex(HandoffError, "parent_not_reconciled"):
            self.approved("child", scope="states", parent=task)

    def test_bounded_follow_on_pins_parent(self):
        parent = self.approved()
        with self.assertRaisesRegex(HandoffError, "parent_not_reconciled"):
            self.approved("child", scope="states", parent=parent)
        self.complete(parent)
        receipt = self.broker.committed(parent, "reconciliation")
        with self.assertRaisesRegex(HandoffError, "parent_scope_or_digest_mismatch"):
            self.approved("different-fixture", FIXTURE + b"\n", scope="states", parent=parent)
        child = self.approved("child", scope="states", parent=parent)
        r = self.complete(child)
        self.assertEqual(r["status"], "agreed")
        self.assertEqual(r["lineage"], {"relationship": "derived-from", "parent_task_id": parent,
                                        "parent_receipt_sha256": receipt["digest"]})
        self.assertEqual(r["producer"]["result"], STATES)
        self.assertEqual(r["review"]["result"], STATES)
        with self.assertRaisesRegex(HandoffError, "parent_scope_or_digest_mismatch"):
            self.approved("grandchild", scope="states", parent=child)

    def test_conflicting_input_never_commits_finding(self):
        task = self.approved(data=FIXTURE + b"e05,r01,declined\n")
        self.assertEqual(self.broker.produce(task, WORKERS[0])["status"], "failed")
        self.assertIsNone(self.broker.committed(task, "producer"))
        with self.assertRaisesRegex(ValueError, "conflicting_event"):
            review(self.broker.ticket(task))

    def test_stage_is_idempotent_but_cannot_rebind_identity(self):
        self.approved()
        self.assertEqual(self.approved(), "fixture-1")
        with self.assertRaisesRegex(HandoffError, "task_identity_conflict"):
            self.approved(data=FIXTURE + b"\n")

    def test_concurrent_producers_have_one_commit(self):
        task = self.approved()
        start = Barrier(2, timeout=5)

        def run(worker_id):
            broker = Exchange(self.path)
            try:
                start.wait()
                return broker.produce(task, worker_id)
            finally:
                broker.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(run, WORKERS))
        self.assertEqual({item["status"] for item in results}, {"committed", "already_committed"})
        self.assertEqual(len({item["commitment"] for item in results}), 1)
        view = self.broker.status(task)
        self.assertEqual(set(view["commitments"]), {"producer"})
        self.assertNotIn("completedResources", json.dumps(view))

    def test_concurrent_duplicate_review_is_idempotent(self):
        task = self.approved()
        submission = review(self.broker.ticket(task))
        start = Barrier(2, timeout=5)

        def run(_):
            broker = Exchange(self.path)
            try:
                start.wait()
                return broker.submit_review(task, submission)
            finally:
                broker.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(run, range(2)))
        self.assertEqual({item["status"] for item in results}, {"committed", "already_committed"})
        self.assertEqual(len({item["commitment"] for item in results}), 1)

    def test_role_reversal_and_revision_assignment_are_approval_bound(self):
        assignment = ("DerekWiner/alvearium-commons", "main", "a" * 40)
        task = self.broker.stage("reverse", FIXTURE, sha(FIXTURE), initiator="codex", assignment=assignment)
        self.assertEqual(task["roles"], {"initiator": "codex", "reviewer": "hermes"})
        self.broker.approve("reverse", task["request_sha256"])
        self.assertEqual(self.broker.status("reverse")["assignment"]["commit"], "a" * 40)
        self.assertEqual(self.complete("reverse")["review"]["declared_roles"], task["roles"])
        with self.assertRaisesRegex(HandoffError, "task_identity_conflict"):
            self.broker.stage("reverse", FIXTURE, sha(FIXTURE), initiator="hermes", assignment=assignment)


if __name__ == "__main__":
    unittest.main()
