# MCP security: local stdio today, Streamable HTTP for T53 (Claude, 15 Dec 2026)

Normative source: the MCP specification 2025-11-25 (transports, authorization, security best practices), read on
15 Dec 2026. The transport roadmap post of 19 Dec 2025 plans stateless requests, explicit sessions and server cards
for a later version. Whether that version shipped was not verified, so T53 must pin the protocol version it
supports and test the official SDK against it. Quotes below are short; check the spec text before using them in
customer documentation.

## 1. Local servers today (stdio)

| Server | Credentials | Conformance | Gap |
|---|---|---|---|
| `sdk/python/ais_client/mcp.py` | `AIS_API_URL`, `AIS_API_KEY` from the environment | Matches the spec: stdio servers take credentials from the environment and do not use OAuth | `docs/mcp.md` shows the key pasted into the client's JSON config. That file is plaintext and often synced or committed. Recommend an environment variable set outside the file, or the OS secret store, and a per-product observer or agent key, never a manager key |
| `integrations/agent_team/server.py` | `AIS_TEAM_CONFIG` → DPAPI-sealed config | Keys sealed at rest, owner-only ACL | DPAPI with the current user does not separate processes of the same Windows account (see `security-v6.md`) |

Both servers must write nothing to stdout except MCP messages; logs go to stderr. The tests cover the team
server. Keep a test for the SDK server too.

## 2. Requirements for a remote endpoint (T53, Codex1)

**Transport (spec, transports §Security Warning).**
- Validate `Origin` on every request and answer 403 when it is invalid. This is the DNS-rebinding defence and
  also applies to a "local" HTTP server.
- Bind to 127.0.0.1 for local use. Authenticate every connection.
- Reject an unsupported `MCP-Protocol-Version` with 400.

**Sessions (spec, best practices §Session hijacking).** A session ID is not an authentication factor. Verify the
token on every request. Generate IDs from a CSPRNG and bind them to the authenticated principal, so a stolen ID is
useless with another token. After the server ends a session, answer 404.

**Authorization.**
- Choose one of two profiles and document it:
  - (a) *API-key profile*: our existing `X-API-Key` with roles and product grants, for server-to-server and CI use.
    This is outside the MCP OAuth profile, so the documentation must say so plainly.
  - (b) *MCP OAuth profile*: OAuth 2.1 with PKCE, Protected Resource Metadata (RFC 9728), resource indicators
    (RFC 8707) and strict audience validation.
- Under both profiles: no tokens in the URL query string, 401 for an invalid token, and 403 `insufficient_scope`
  for a missing product grant.
- **Never forward the client's token to another service** ("token passthrough" is forbidden by the spec).

**Least privilege.**
- One scope per product (`verify:observe`, `audit:prepare`, `sync:agent`, …), never `*`.
- The producer agent's token must not carry the observer scope (D-14).
- Manager-only operations (prepare, finalize, key management) are not exposed on the agent's endpoint by default.

**Abuse.**
- Keep the existing per-second admission, monthly quota and 16 MiB body cap.
- Add per-organization concurrency caps for expensive tools (Topology). Never hold a DB transaction across a
  solver call if avoidable (F-V6-02).

**SSRF.** No tool may fetch a caller-supplied URL server-side. If one is ever needed, require HTTPS and block
private and reserved ranges, as the spec advises for clients.

**Idempotence.** Every mutating tool keeps `request_id`, so a retried HTTP request after a lost response returns
the original receipt (Sync and Verify already do this).

## 3. Tests T53 must ship (proposed acceptance)

1. Bad or absent `Origin` → 403; a request from an allowed origin → 200.
2. Valid session ID with another principal's token → refused; session ID without a token → 401.
3. Token for another audience → 401. Observer token calling a manager tool → 403 `insufficient_scope`.
4. Unsupported protocol version → 400.
5. Lost response, then a replay with the same `request_id` → identical receipt, no double effect.
6. A real client (Claude Code or Codex) connects with the official SDK. Compatibility is announced only after that
   test, as the V6 counter-expertise requires.
7. Static check: no log line contains `X-API-Key`, `Authorization` or a session ID.
