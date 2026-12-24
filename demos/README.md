# Local demonstrations

## Proof of what an agent really did (under five minutes)

A manager asks for six refunds. A scripted agent asks a permit per action, then reports all six done; two
claims are false. An observer process, holding only its own key, reads the payment provider's signed ledger
and records what it can prove. AIS refuses the mission and signs that decision; a standalone verifier accepts the
certificate and refuses a copy with one changed word. Same database rules as below:

```powershell
$env:PYTHONPATH = (Resolve-Path sdk/python).Path
uv run --no-sync python -m demos.proof_of_actions --migrate
```

It prints eleven lines in about three seconds. `--json` prints everything; `--campaign 40` runs forty missions
with drawn faults and prints the checks of [the offer study](../research/commercial/PROOF-OFFER.md). The provider is
simulated on this machine and no model is called; one recorded answer of a local model illustrates the `promises`
prototype.

## Booking, failure and recovery

Run the API, independent producer and observer processes, and simulated booking provider on loopback.
Use a dedicated PostgreSQL database ending in `_test`. Set `TEST_DATABASE_URL` privately before running:

```powershell
uv sync --locked --extra observer
$env:PYTHONPATH = (Resolve-Path sdk/python).Path
uv run --no-sync python -m demos.recover_booking --migrate
```

The provider commits a single booking and crashes before its response. AIS preserves the unknown effect and the
10-credit reservation. A second agent takes over through Sync and checks the Transfer manifest and checkpoint.
An independent observer verifies the signed provider receipts. The manager settles seven DEMO credits,
reconstructs the economic journal and closes the contract. The JSON result includes the measured duration,
the number of bookings and blocked resends, the two lease epochs, and the final balance.

The demo requires no model or external account. It uses separate scoped credentials and processes under one
OS account. For extracted source bundles, see [distribution](../docs/distribution.md).

## Local invoice agent

Run a real model on synthetic invoices without provider accounts. Use a local test instance of PostgreSQL with the current migrations and a preinstalled Ollama model that supports structured JSON and disabling thinking. No model is downloaded. The model sees only invoice IDs, quantities and unit prices. The demonstration uses the local Python SDK and an ephemeral HTTP listener.

From the repository root in PowerShell, set `TEST_DATABASE_URL` to the loopback database ending in `_test`. Enter the exact name and tag of an already installed model when prompted.

```powershell
$model = Read-Host 'Installed Ollama model and tag'
uv run python -m demos.local_agent --model $model
```

The manager declares three invoices and a full-coverage contract before inference. The agent submits one JSON result per returned invoice. A separate observer credential records a digest only after independent integer arithmetic and schema validation. The manager closes the job and replays its events. A rejected contract is an expected outcome when the model gets any total wrong. Model answers can vary across hardware and runtimes.

The first local run returned A = 1150, B = 510 and C = 600 cents. Recalculation gave 975, 510 and 480. Only invoice B passed. The contract failed and replay matched. This is a demonstration of error detection on one run. It gives no estimate of the model's accuracy.

The harness starts a temporary local Ollama process with cloud use disabled and a separate Uvicorn server. It revokes its three temporary API keys on exit. Test records stay in PostgreSQL for inspection. Production observers should run in a separate trust domain. This demo separates credentials and verification logic inside one test process.
