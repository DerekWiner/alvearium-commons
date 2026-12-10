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
$env:ICM_HASH = 'icm_derekwiner'
$env:ICM_AUTH_HASH = 'icm_iRSokOKTxt6SkwUdi0I-EA'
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

The adapter checks the exact baseline on both routes, skips an equivalent projection, attempts at most one PUT, and uses a fresh anonymous GET for read-back. ICM documents no conditional write for this route. Coordinate a single publisher during reconciliation.

The receipts retain the exact approved and observed SHA-256 digests, the transport acknowledgement and HTTP status when observable, a response schema classification, and a verification result. Semantic equivalence is true for identical bytes or when read-back differs only by the removal of a single final LF from the approved document. Other whitespace, line ending, content and composition differences are mismatches. Receipts exclude raw response bodies, Markdown and credentials. Publication validates the exact approved digest and rejects recognised ICM owner, convenience, workspace and listener credential formats before networking.

## Live migration and publication reconciliation

- The custom hash claim returned HTTP 201. Both the custom and original public IDs subsequently returned HTTP 200 and the same creation timestamp and public context. The profile links to the expected X handle; confirmation of the X verification badge in Manage is pending.
- An authenticated structured-context read returned HTTP 200 against the original ID and HTTP 403 against the custom ID. Keep the two environment variables above until the provider's credential binding is resolved. Version and association operations have mock coverage.
- The approved profile was published on 2026-12-10 UTC. Independent GETs from both public URLs returned HTTP 200 and identical bytes. The approved SHA-256 is `5062e29800b69dc919596148157d8c3667ec3a633fdbb7cc621c34ae4352985c`. The observed SHA-256 is `32672c0baa39280eb8b68232b67bffb896497fecb2b672f2772a6baedc795155`. Removing the final LF from the approved bytes reproduces the observed bytes exactly. The result is semantically equivalent and byte-different. The live profile requires no further publication attempt.
- The historical PUT acknowledgement is indeterminate. No HTTP status, headers or body were retained for that PUT, so its actual response schema remains unknown. The separate claim's HTTP 201 and the public GETs' HTTP 200 do not establish the PUT status. OpenAPI documents HTTP 200 JSON and shows `ok: true`, integer `version`, and date-time `updated_at` as its example. Future attempts classify that shape, partial acknowledgements, and empty, unrecognised or unreadable bodies without storing their contents. HTTP success and public content verification remain independent. [ICM OpenAPI](https://useicm.com/openapi.json)

## Tests and scope

```powershell
node --test context/icm.test.mjs
```

GitHub Actions runs the same mocked suite on Node 22 for pull requests and pushes to main. It exercises acknowledgement and read-back paths without credentials or live ICM requests. Hermes, mailbox automation, project-object provisioning and WaggleLogic integration belong in separate work.
