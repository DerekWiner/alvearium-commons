# Intel MacBook Air migration

Target: **2020 Intel MacBook Air (A2179 / MacBookAir9,1), macOS Sequoia 15, 8 GB RAM**. Apple lists Sequoia for this model. The Codex CLI has an Intel macOS target. Hermes publishes a macOS CLI installer; verify its current runtime supports this specific Mac with the preflight, and use cloud inference. No physical Mac verification was performed here.

## Bootstrap

1. Back up the existing broker, note the exact Commons Git commit, and use a fresh user account or dedicated workspace on the Mac. Install Xcode Command Line Tools if Git needs them and a native Intel Python 3.11–3.13. Install only reviewed official Intel-compatible Hermes and Codex CLI builds. Verify version and vendor checksums. Avoid a Homebrew requirement on this Intel target.
2. Clone Commons from GitHub at the reviewed branch/commit. Run `bash handoff/macos/bootstrap-macos.sh --preflight`. It checks Sequoia, native Intel hardware, model, minimum RAM, Python and SQLite, and reports available CLI versions. No installation happens in this mode.
3. Only after the target passes preflight, run `bash handoff/macos/bootstrap-macos.sh --prepare`. The script creates an owner-only local workspace, pins public REA checkouts, creates a virtual environment and runs the broker tests. It does not install agent CLIs, load credentials, or start services. Dependencies may need an Internet connection during prepare.
4. Migrate the encrypted broker backup into an unused path under the state directory and verify its integrity. Start with manual CLI runs and the synthetic case. Use only separately confirmed cloud inference budgets, one producer or reviewer process at a time, no local model weights, no external browser tools, and explicit wall-clock and token caps. Set provider limits outside the broker.

## Optional persistent operation

Use Hermes's native gateway service for the **one** long-running agent scheduler if one is needed. Confirm the target's `hermes gateway install --help` documents the macOS LaunchAgent path, then use `hermes gateway install` and `hermes gateway status` only after explicitly choosing the profile and consenting to scheduling and inference. Review the generated agent plist before activation. Run as the signed-in user, with no root daemon or public listener. Validate restart via the gateway status tool and `launchctl`. The broker and Codex remain short-lived CLI processes; do not run a second queue daemon.

Keep credentials in macOS Keychain or the agent's supported credential store, using a separate least-privilege credential per provider. Do not copy Windows credential/config blobs into the checkout, shell history or LaunchAgent environment. Keep logs under the owner-only state directory, rotate logs on a size/age schedule chosen by the operator, and redact task data and usage identifiers before sharing. Prefer built-in local network SSH with keys and firewall restrictions if remote administration is needed. Do not enable Internet forwarding or a new tunnel automatically.

Use SQLite's online backup API or stop writers briefly and copy the SQLite database via a consistent backup. Encrypt backups at rest. Transfer only the broker data, reviewed non-secret configuration, and needed artifact hashes. Check a restore with `PRAGMA integrity_check`, then compare known task commitment hashes using the agent harness. Retain the original backup and use a fresh restore path. Back up any Hermes Kanban state separately under Hermes's documented process. Never restore a running queue in a way that can repeat side effects.

References: [Apple Sequoia compatibility](https://support.apple.com/en-us/120282) · [Intel Codex CLI distribution](https://github.com/openai/codex/blob/main/scripts/install/install.sh) · [Hermes Gateway and CLI](https://hermes-agent.nousresearch.com/docs/)
