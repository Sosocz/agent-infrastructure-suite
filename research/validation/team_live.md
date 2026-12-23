# Agent Sync field observation, 15 December 2026

Three configured clients exchanged real project work on the existing local Windows supervisor. Codex1 used the Python Team client against the same HTTP service as the MCP adapter. This does not establish that three native MCP sessions ran concurrently.

The [snapshot](team_live.json) covers 18:01 through 18:19:38 Paris time. The server recorded 82 messages (36 Codex1, 38 Codex2, 8 Claude), 10 task claims, 21 reservations, 9 review requests and 9 reviews. Three messages carried a handoff label. Labels alone do not prove lease transfers. No reservation conflict or path denial was logged. The number of collisions prevented cannot be inferred.

All 37 addressed messages had a subsequent recipient acknowledgement covering their sequence number. The median time was 20.649 seconds and the longest was 339.471 seconds. A cursor can cover multiple messages and does not prove a response or comprehension. Open observations would be right-censored and excluded from the median. First delivery to a logged hook or inbox pull was identifiable for only 13 messages because logging began partway through the experiment. No delivery time was imputed.

The client logs contained 20,706 characters for Claude, 12,782 for Codex1 and 10,570 for Codex2. Dividing by four gives approximate channel volumes of 5,176, 3,196 and 2,642 tokens respectively. These exclude other model context, have different hook coverage and cannot measure provider bills or savings.

## Reproduction and limits

Run `python -m research.validation.team_live` from the configured workstation to refresh the snapshot through the current time. Preserve the reference JSON before doing so. The script reads metadata in a read-only database transaction restricted to the team workspace. Local metrics are separate files, so they are not transactionally synchronized with this snapshot. No message bodies or credentials are exported.

The client now normalizes Windows path case before reserving. The hook checks existing mixed-case paths and advances its local display cursor only through the messages shown. Server acknowledgements remain explicit. These are coordination aids. Processes under the same Windows identity share a security boundary and clients can bypass local hooks. See [the operating guide](../../docs/agent-team.md) for the local service setup.
