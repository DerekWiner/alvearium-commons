# Hermes–Codex development harness

The Commons broker owns scope approval, fixture pins, both commitments and reconciliation. GitHub owns repository/branch/commit state. Hermes Kanban is the scheduler when configured. The broker does not create board tasks or start either model by itself.

## Local agent interface

1. In the initiating agent session, run the existing `handoff.exchange stage` flow with `--initiator hermes` or `--initiator codex`. For repository context add `--github-assignment DerekWiner/alvearium-commons main <verified-GitHub-SHA>`. The optional assignment is bound to the approved request. Commons does not checkout, verify remote authority, or grant GitHub permissions.
2. A human broker operator approves the printed request SHA-256. Have the initiating operator run the approved `produce` command. The only registered work is the pinned synthetic analysis. Give the other agent the approved reviewer packet and file-only program, without the broker path or producer terminal.
3. The reviewer runs `python -B -m handoff.reviewer review-ticket.json` and returns the rendered JSON to the operator. Submit and reconcile using the existing CLI. For the reverse direction stage a fresh task with the opposite initiator. These labels identify declared operators. The deterministic producer and reviewer implementations stay independent in both directions.
4. Resume from `python -B -m handoff.exchange --db <db> status <task-id>`. This provides the scope, input/approval identity, lineage and commitment digests without revealing findings. Supply the same task ID and packet to a fresh conversation. If the producer is already committed, replay of `produce` returns the commitment; the reviewer replays identical submissions safely. No conversation export is necessary.

Operator-controlled shell commands are the first integration. Existing CLI help confirms Codex supports `codex exec --json` and `codex exec resume`; Hermes supports `hermes chat --query-file`, `--format stream-json`, `--max-turns`, `--run-budget`, and `--resume`. Prefer fresh sessions with the same bounded task ID for the independence check. In ambient Hermes configuration, one-shot execution may bypass prompts; use an isolated profile with a tested restricted tool allowlist or have the agent propose the action for the operator to execute. Neither a prompt nor a Git worktree is an enforcement boundary. Use the Codex sandbox and broker approval separately.

**Live gate.** Confirm the exact approved inference account/model and its cost policy, disable paid fallback and metered tools, and restrict input to the approved synthetic fixture and task metadata. Run the two directions with separately scoped sessions. For an invocation record retain runner and version, declared role, task ID, exact packet and result hashes, start/end timestamps, exit status, and redacted session/event identifiers. Verify the final broker receipt against those values. Do not collect tool transcripts or credentials into the receipt. CLI discovery and an offline role-reversal test are not live agent invocation evidence.

## Runtime ownership

| Development capability | Existing owner and use | Commons extension |
| --- | --- | --- |
| Queue, task priority and dependency edges | Hermes Kanban persistent board; assign tasks to explicit profiles and let parent completion gate dispatch | The broker persists evidence status for work already admitted. It pins a completed parent receipt for an approved follow-on. |
| Agent capability and task selection | Hermes profiles/toolsets and board assignee or skills. Codex workspace/permissions limit its session. | A static registry and two named producer methods. Role and assignment are declared metadata, not credentials. |
| Repository/branch assignment | Resolve GitHub owner/repository, intended branch and exact SHA before local execution. Use a separate worktree per task and confirm its HEAD. | Persist the approved GitHub tuple. Never execute code or derive permissions merely from the tuple. |
| Heartbeat and interruption | Use Kanban heartbeat and stale-worker recovery for managed workers. | Broker `status`, first-commit-wins, immutable replay and transactional reconciliation. A replacement worker can rerun unfinished pure work. |
| Approval and completion | Operator owns human approval and controls model budgets; board records only task references and completion summary | Digest-bound approval and receipts. Close a board task after reviewing the reconciled receipt, not on a model's prose alone. |
| Context and token budget | Use fresh, scoped profiles and provider-enforced spend/token ceilings where available. Point agents to small local packets, rather than copying a prior conversation. | The fixture, ticket and submission reads are bounded. The request limits the deterministic worker duration. Commons cannot enforce model tokens or provider costs. |

Until the live gate is passed, leave Kanban dispatcher, external connectors, webhook and messaging integrations inactive for this workflow. Start with operator-driven CLI calls and tie a board task to its broker ID when supervised. This adds no queue service or second coordination database.

References: [Hermes Kanban](https://github.com/NousResearch/hermes-agent/blob/main/website/docs/user-guide/features/kanban.md) · [Codex non-interactive CLI](https://developers.openai.com/codex/noninteractive/) · [Local reproduction](README.md)
