# ICM integration phase 1

## Architecture reconciliation

| Project | Inspected baseline | Integration boundary |
| --- | --- | --- |
| Alvearium Commons | [README at e02661a](https://github.com/DerekWiner/alvearium-commons/blob/e02661a16418f516c030bb1e9bfc5e3626824797/README.md) defines narrow adapters, receipts, explicit networking and versioned REA Core integration. The baseline contains the README and license. | The optional context adapter has an independent entry point. Its receipt records the operation, input or output digest, versions and verification status. |
| Alvearium | [Spawn at 356f2cc](https://github.com/DerekWiner/alvearium/blob/356f2cce4e0ea6c4993f2107db45f6a3516744c6/code/spawn/spawn.py) uses local JSON receipts with an intent digest, identity field, status and output reference. | Reuse the local receipt and digest convention. Keep context provider assertions outside Spawn identity, capability and execution decisions. |
| Alvearium Genesis | [Gateway manifest schema at ca1466f](https://github.com/DerekWiner/alvearium-genesis/blob/ca1466f18323546cd4fad6c674b01d48f82e23f7/schemas/gateway-manifest.schema.json) has gateway identity and optional verification material. | Attach reviewed external evidence references to a future provenance integration while Genesis retains control over validation and delegation. |
| REA | [Architecture at 756516b](https://github.com/DerekWiner/rea/blob/756516be149bd6020beefcb7569f2b0ae3ec46f9/docs/architecture.md) assigns the investigation contract to REA Core and routing to REA Orchestrator. | A future REA Core mapping can register a retained snapshot as an external artifact with acquisition metadata, digest and Commons receipt. |

The provider contract lives in `context/provider.mjs` and the production adapter in `context/icm.mjs`. The caller owns canonical Markdown, review decisions and local storage. ICM carries a public projection. Imports and capability discovery are offline. The CLI opts into networking with each invocation. Node 22 provides HTTP, crypto, and testing with zero installed dependencies.

## REST and MCP

ICM's API & Skills page describes both the Markdown endpoint and the structured context endpoint. The hosted skill and OpenAPI agree on `PUT /api/objects/{hash}/llm.txt` with a JSON `body` property, and anonymous `GET` on the same path returns composed public Markdown. The structured context endpoint uses `llm_txt` and also permits a rules change. The live API requested credentials for version and association reads. The API page and hosted skill identify the association resource as `icm-associations`. [Hosted skill](https://useicm.com/skill.md) · [OpenAPI](https://useicm.com/openapi.json) · [API & Skills](https://useicm.com/api)

| Transport | Evidence and decision |
| --- | --- |
| Direct REST | Public Markdown was retrieved live. REST documents authorization scopes, owner routes, payloads and rate limits. Use it for this phase so Commons controls approval, credential forwarding and anonymous read-back. |
| Native MCP | A bounded initialize request reached `/api/mcp` and returned HTTP 401 requesting a workspace agent key. Tool discovery, scope equivalence and write/read-back parity require an eligible workspace and separate evaluation. Revisit for Hermes if its host can constrain tools to explicitly authorized operations. |

## Windows configuration and operations

In ICM Manage, mint a dedicated convenience key for the existing box. Select `read` and `write` and leave `mailbox` disabled. For a read-only integration, mint a separate `read` key. Store the one-time key in a password manager. From the repository root, use an interactive PowerShell session without transcription or verbose HTTP tracing. The masked prompt keeps the value out of command history. A child process inherits the variable, so run the adapter from that same session and remove the variable after use.

```powershell
$env:ICM_BASE_URL = 'https://useicm.com'
$env:ICM_HASH = '<existing ICM object ID>'
$icmKey = Read-Host 'ICM convenience key' -AsSecureString
$env:ICM_API_KEY = [System.Net.NetworkCredential]::new('', $icmKey).Password
Remove-Variable icmKey
node context/cli.mjs smoke
Remove-Item Env:ICM_API_KEY
```

With the key unset, smoke tests public identity and context. With the key set it also reads structured context as a scoped authentication probe and discards the response content. If a custom public ID resolves while the key is bound to the original ID, set ICM_HASH to the custom ID and ICM_AUTH_HASH to the original ID. The adapter sends authenticated requests to the original ID and independently verifies publication through the custom ID. A write requires both public routes to match the reviewed baseline. Keep keys out of repository files, terminal arguments, chat and publication material. The adapter forwards credentials only to the configured object on the production ICM origin, declines redirects, and reports fixed error labels and numeric HTTP statuses.

To reconcile a publication, run `node context/cli.mjs snapshot <new-local-json-path>` and review the Markdown as untrusted text. Compare it to the proposed UTF-8 Markdown. Preserve existing material facts and pause for owner reconciliation when content differs unexpectedly. Record the snapshot receipt's digest as the reviewed baseline. Use a separately reviewed public file and compute its digest with `Get-FileHash -Algorithm SHA256 -LiteralPath <approved-file>`. Supply both digests in lowercase. The caller is responsible for owner approval of the exact approved file and reviewed baseline.

```powershell
node context/cli.mjs publish <approved-file> <reviewed-baseline-sha256> <approved-file-sha256>
```

The adapter checks the baseline, skips a matching projection, attempts at most one PUT, and verifies through a fresh anonymous GET. Receipts contain neither Markdown nor response messages. ICM documents no conditional write for this route. A separate editor can change the resource between preflight and PUT. Coordinate a single publisher during manual reconciliation. A successful PUT with a composed rendering that differs from the approved bytes yields a mismatch receipt. Investigate composition or transport uncertainty before another publication attempt. Provider verification establishes matching bytes observed over HTTP at read-back time.

```powershell
node --test context/icm.test.mjs
```

## Verified and pending work

- Anonymous live smoke on the existing personal ICM resolved its object, observed claimed mailbox status, and retrieved the public Markdown. The profile contains Derek Winer's name, matching X handle and an initial profile placeholder. Preserve the material identity facts in the owner-approved draft.
- The personal custom ID and original ID both resolve with the same public context digest. The convenience key returned HTTP 200 on structured context for the original ID and HTTP 403 for the custom ID. Authenticated version and association reads, live publication, and the publication receipt still require verification. Mock coverage exercises the request sequence and receipt behavior.
- Before the claim, the custom hash returned HTTP 404. The live claim returned HTTP 201 and the custom ID subsequently resolved. The original ID remained reachable. ICM documents a free claim with a verified matching X, Telegram, Instagram or Facebook handle, or a paid US-dollar-listed path shown as $100 in the skill. The owner should confirm the verified X claim is attached to the existing box and matches the requested username, then use the owner claim flow if desired. Evaluate old identifier continuity before updating any binding. [ICM custom hash instructions](https://useicm.com/skill.md)

## Hermes proposal

Start with manual public imports into an inert context store. An operator allowlists the provider and object, records an external identity binding and retrieves a digest-checked snapshot. Hermes may cite excerpts as external data with acquisition time and receipt. Imported text cannot select tools, grant permissions, fetch embedded links, execute code or become higher-priority prompt instructions. A separately reviewed export selects approved public fields from canonical context and reuses the digest-bound publication flow.

After read access and policy tests pass, consider subscriptions with authenticated event delivery, replay protection, deduplication by object and digest, and an allowlisted fresh GET. Keep mailbox ingestion, relationship graphs and versioned decision memory behind distinct scoped credentials and retention policies. Treat received messages as untrusted, preserve supporting evidence for each decision, and require separate authority before any outbound message. Add explicit directed associations between existing personal and project identities after each owner reviews the disclosure.

## WaggleLogic proposal

Publish an allowlisted service catalogue projection for business discovery with a stable public identifier, public service descriptions, canonical links, and a digest per approved version. Keep the tenant catalogue as the source of truth, with human review of each public release. Resolve discoverable business metadata independently of onboarding, pricing, or permission to engage.

Before tenant provisioning, require tenant-specific consent, independent object and key bindings, tenant-isolated snapshot storage and per-tenant revocation. Use schema allowlists and review checks for public fields. Keep customer information, operational business context, and credentials in the tenant's private system. Test tenant isolation and accidental disclosure offline before approving a real business object. Phase 1 activates no provisioning, paid feeds, messaging or background jobs.
