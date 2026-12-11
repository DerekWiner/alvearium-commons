# Offline Hermes–Codex research handoff

This demonstration connects the pinned REA Core and REA Orchestrator packages to a Commons local broker. Hermes can run the producer-side CLI under an operator's authority. Codex receives only an approved packet and can run the separate file-only reviewer. A person or local operator transfers files. There is no hosted service, messaging account, scheduler or ICM dependency.

## Prepare the environment

Use Python 3.10 or newer and install or make available these two repositories at the pinned revisions. A disposable virtual environment is recommended.

- REA Core `03ebef70fe8f84a98d04a8c7d9b146f38c794bd1`
- REA Orchestrator `1629ea583c933c282504a671c7504687702b08f2`

For example, clone the two repositories beside Commons, use `git -C ../rea-core checkout --detach 03ebef70fe8f84a98d04a8c7d9b146f38c794bd1` and `git -C ../rea-orchestrator checkout --detach 1629ea583c933c282504a671c7504687702b08f2`, then run `python -m pip install -e ../rea-core -e ../rea-orchestrator` inside your virtual environment. Dependency installation may use the network. Execution of the demonstration requires no network and the fixture has no external resources. The reviewer runs on the Python standard library alone.

```powershell
python -B -m unittest handoff.test_exchange -v
```

## Run the handoff

Use a fresh directory outside source control as the exchange location. These commands assume PowerShell 7 and the Commons checkout as the broker's working directory.

```powershell
$exchange = New-Item -ItemType Directory (Join-Path ([IO.Path]::GetTempPath()) ("rea-handoff-" + [guid]::NewGuid()))
$db = Join-Path $exchange.FullName 'broker.sqlite'
$hash = 'd90e7ba8e013e44b95debf1a01f3be609742ab984f67fe903c5b71cab5cf5fb7'
$stage = python -B -m handoff.exchange --db $db stage baseline handoff/fixture.csv $hash | ConvertFrom-Json
$stage
```

The producer operator, or Hermes using that exact local command, can stage a task. A designated human operator checks the printed question, scope, input SHA-256 and allowed worker IDs before approving the request digest. Approval is a trusted local broker operation.

```powershell
python -B -m handoff.exchange --db $db approve baseline $stage.request_sha256
python -B -m handoff.exchange --db $db produce baseline
python -B -m handoff.exchange --db $db export-review baseline |
    Set-Content -LiteralPath (Join-Path $exchange.FullName 'review-ticket.json') -Encoding utf8
```

Create a reviewer-only workspace. Supply `review-ticket.json` and copy only `handoff/__init__.py`, `handoff/codec.py`, and `handoff/reviewer.py` into a `handoff` subdirectory there. Do not share the broker database, producer workspace or expected answer before the reviewer commits. In the Codex session, run the following from the reviewer workspace. This program holds its own in-memory SQLite database for the independent query. It never opens the broker database.

```powershell
python -B -m handoff.reviewer review-ticket.json |
    Set-Content -LiteralPath review-submission.json -Encoding utf8
```

Return `review-submission.json` to the broker operator. From the Commons checkout, with `$db` still set:

```powershell
python -B -m handoff.exchange --db $db submit-review baseline <review-submission-path>
python -B -m handoff.exchange --db $db reconcile baseline
```

Replace the angle-bracket placeholder with the actual local file path. An agreed receipt should show 7 distinct events, 1 duplicate row and completed events for r01, r02 and r05. Conformant review submissions can disagree. The broker persists both results and reports which fields differ, returning exit code 1 for conflict.

To resume an interrupted producer, run `produce baseline` again. If no transaction committed, it reruns the pure worker. If a result committed, it returns the existing commitment without another execution. The approved replacement is `produce baseline --worker fixture.resource-events.grouped`. The replacement can complete an unfinished task. It cannot overwrite a committed result. Re-submit the identical reviewer result or run reconciliation again safely.

For a follow-on, add `--scope states --parent baseline` to a new `stage follow-on handoff/fixture.csv $hash` command. The parent must have an agreed receipt and the same input digest. The new request requires separate approval and a second review. The lineage pins the canonical JSON digest of the parent's reconciliation record. Canonical JSON here uses sorted keys, ASCII escaping, no optional spacing and one final LF.

## Boundaries

- The demo's broker controls the release of findings through its command interface. For independent operators, transfer only the packet and separate the workspaces with account or sandbox controls. A process with access to the database file can bypass the interface. The broker does not authenticate a human, Hermes, Codex or an agent account.
- SHA-256 verifies compared content and catches accidental or detectable tampering against a retained digest. The demo does not sign tasks or prevent a fully privileged local actor from replacing data and digests together.
- Scope is enforced by the broker and allowlisted local worker registry. This does not provide OS execution or network isolation. The registered implementations make no network calls; use process isolation and denied network access for runs that require enforcement.
- No invocation of hosted Hermes or Codex model sessions was needed to test the exchange. Validation used two separate local processes with independently implemented analyses. The CLI is the integration seam for the two agent operators, not proof that two live agent services were connected.
- The task envelope is REA Orchestrator's existing model. REA Core validates records and references. Commons owns the local exchange and receipts. Genesis supplies descriptive lineage precedent. Spawn supplies pin and approval-boundary precedent. Neither is called by the demo. This avoids a second execution runtime or investigation schema.
