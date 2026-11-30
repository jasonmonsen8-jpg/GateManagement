# GateManagement

A local airport gate-management prototype: Flight Control assigns a gate to a
flight, Grounds Crew receives and acknowledges the notification, and the
Passenger board displays the assignment. Flight Control and Flight Deck can
also view in-app readiness alerts.

## Quick Start

1. **Install prerequisites:** [Git](https://git-scm.com/downloads),
   [Python 3.12](https://www.python.org/downloads/) (including `venv` and `pip`),
   and [Node.js with npm](https://nodejs.org/en/download) (Node 20.19+ in the
   20.x line, or 22.12+). On Windows, install the Python launcher and select
   the option to add Python to PATH. On Linux, install your distribution's
   Python venv package if necessary. Open a new terminal after installation.
   Use a browser and ensure ports 8000, 5173, 5174, and 5175 are free.
   No separate database server or Docker is needed.

2. **Clone and enter the repository** (PowerShell or bash/zsh):

   ```sh
   cd ~
   git clone https://github.com/jasonmonsen8-jpg/GateManagement.git
   cd GateManagement
   ```

3. **Create and activate a virtual environment and install Python dependencies**
   from the repository root. Choose the commands for your shell:

   Windows PowerShell:

   ```powershell
   py -3.12 -m venv venv
   .\venv\Scripts\Activate.ps1
   python -m pip install -r requirements-dev.txt
   ```

   If `py` is not available, first verify `python --version` reports Python
   3.12, then use `python -m venv venv` instead of `py -3.12 -m venv venv`
   and continue with the activation and install commands.

   If PowerShell blocks activation, run `Set-ExecutionPolicy -Scope Process
   -ExecutionPolicy Bypass` in this terminal and retry activation. On macOS or
   Linux (bash/zsh):

   ```sh
   python3.12 -m venv venv
   source venv/bin/activate
   python -m pip install -r requirements-dev.txt
   ```

4. **Install and build all three frontends** from the repository root. The API
   mounts their `dist` directories at startup, so even when using Vite's dev
   servers all three builds must exist first. These `cd` and `npm` commands work
   in PowerShell and bash/zsh. If PowerShell blocks `npm`, run
   `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` in that terminal:

   ```sh
   cd frontend
   cd passenger
   npm install
   npm run build
   cd ..
   cd flight-control
   npm install
   npm run build
   cd ..
   cd grounds-crew
   npm install
   npm run build
   cd ..
   cd ..
   ```

5. **Start the SQLite API** from the repository root in the activated Python
   terminal and leave it running. SQLite is the only supported database. The
   commands below also clear any authentication
   and webhook settings in this terminal for the local demo.

   Windows PowerShell:

   ```powershell
   foreach ($name in @("GATE_API_TOKEN", "GATE_JWT_SECRET", "GATE_JWT_PUBLIC_KEY", "FLIGHT_CONTROL_API_TOKEN", "FLIGHT_DECK_API_TOKEN", "GROUNDS_CREW_API_TOKEN", "SCHEDULE_SYSTEM_API_TOKEN", "GATE_NOTIFICATION_WEBHOOK_URL")) { Remove-Item "Env:$name" -ErrorAction SilentlyContinue }
   $env:GATE_DEMO_MODE = "1"
   $env:GATE_MANAGEMENT_DATABASE = "gate-management.sqlite3"
   python -m uvicorn api:app --host 127.0.0.1 --port 8000
   ```

   macOS/Linux (bash/zsh):

   ```sh
   unset GATE_API_TOKEN GATE_JWT_SECRET GATE_JWT_PUBLIC_KEY FLIGHT_CONTROL_API_TOKEN FLIGHT_DECK_API_TOKEN GROUNDS_CREW_API_TOKEN SCHEDULE_SYSTEM_API_TOKEN GATE_NOTIFICATION_WEBHOOK_URL
   export GATE_DEMO_MODE=1
   export GATE_MANAGEMENT_DATABASE=gate-management.sqlite3
   python -m uvicorn api:app --host 127.0.0.1 --port 8000
   ```

   Check [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health):
   it should report `{"status":"ok","database":"sqlite"}`. Keep the terminal
   open; stop the server with Ctrl+C.

6. **Start the three frontend dev servers** in three additional terminals,
   each starting in a new terminal. If needed, use the same PowerShell
   execution-policy command in each new terminal. Leave each running (Ctrl+C
   stops it).

   ```sh
   cd ~
   cd GateManagement
   cd frontend
   cd passenger
   npm run dev
   ```

   ```sh
   cd ~
   cd GateManagement
   cd frontend
   cd flight-control
   npm run dev
   ```

   ```sh
   cd ~
   cd GateManagement
   cd frontend
   cd grounds-crew
   npm run dev
   ```

   Vite proxies `/api` to port 8000. If a port is already in use Vite may pick
   another port; free the listed ports and restart to use the URLs below.

## Core Use Case Walkthrough

With all four servers running, the demo seeds flights `WL101` (SLC to DEN),
`WL202` (SLC to PHX), and `WL303` (SLC to LAS), available gates `A1`, `B2`,
and `C3`, and maintenance gate `D4` at API startup. Use either additional
flight to repeat the assignment and maintenance exception with a different
flight; each flight can be assigned only until it has departed.

1. Open [Flight Control](http://localhost:5174/flight-control/). Under **Prepare
   the assignment**, select gate `A1 — Terminal 1`, enter `1` for **Grounds
   Crew ID**, and check **I confirm landing conditions** for `WL101`. Under
   **Select and send**, select `WL101` and click **Assign gate**. Expect
   `Assigned A1 to WL101` and the flight row to show terminal 1 and gate A1.
2. Open [Grounds Crew](http://localhost:5175/grounds-crew/). The notification
   shows flight WL101, terminal 1, gate A1, and ETA. With Crew ID `1`, click
   **Acknowledge arrival**; the button changes to **Acknowledged**. Under
   **Departure readiness**, confirm the **Flight and gate assignment** shows
   WL101, terminal 1, and gate A1. Click **Signal readiness** with the
   prefilled checklist and see `Crew 1 marked ready`.
3. Open the [Passenger Flight Board](http://localhost:5173/passenger/); the
   WL101 row shows terminal 1 and gate A1. Use **Flight direction** to switch
   between arrival and departure times, and click a column heading to sort.
   Open pages refresh every second; reload to see changes immediately.
4. Open [Flight Deck](http://127.0.0.1:8000/flight-deck/) and see `Crew 1
   reports departure readiness for flight WL101, terminal 1, gate A1.` The same alert appears in Flight Control
   under **Readiness and notification alerts**. Reload either page to see it
   immediately.
5. **Handled error in the UI:** in Grounds Crew, clear the **Readiness
   checklist** and click **Signal readiness**. The page displays `Enter a
   readiness checklist` instead of crashing. Restore the checklist and click
   **Signal readiness** to continue.
6. **Maintenance exception:** after assigning A1, open
   [API docs](http://127.0.0.1:8000/docs), expand `POST
   /api/gates/{gateId}/assign`, click **Try it out**, enter `D4` for `gateId`
   and `{"flightNumber":"WL101","landingConditionsConfirmed":true,"crewId":1}`
   as the request body, then click **Execute**.
   The gate is rejected with HTTP `409` and
   `{"detail":"Gate is unavailable. Select another available gate."}`.
   On Flight Deck, reload if necessary and see the alert identifying `D4` and
   `WL101`. No new assignment is made. Return to Flight Control, select
   `B2 — Terminal 2`, check the landing confirmation, select `WL101` if
   necessary, and click **Assign gate**. The assignment succeeds and the
   existing A1 assignment is replaced. Maintenance gates do not appear in the
   normal selection list; the API request demonstrates the exception.
7. **Approach signal:** on Flight Deck, select `WL101` under **Report approaching
   airport** and click **Report approaching**. Flight Control shows `Flight
   WL101 reports approaching the airport.` in its alerts, normally within a
   second. This is a manual signal, not automatic location tracking.
8. **Departure signal:** in Flight Control, select `WL101` under **Select and
   send** if it is not already selected. Click **Report departure** and confirm
   that the flight has left gate B2. The flight shows `Departed`, B2 returns to
   the available-gate list, and the earlier assignment remains in history.
   The same flight cannot be assigned again after departure.

Assignments require confirmed landing conditions and must occur from 30
minutes before the scheduled arrival through the arrival time. Each demo flight
is scheduled 30 minutes ahead when the API starts; if it is past arrival,
restart the API before attempting an assignment.

SQLite retains gate assignments, departures, notification updates, page
receipts, acknowledgements, readiness records, and alerts across API restarts. Demo flight details are
recreated on startup; external schedule time and airline changes are not
persisted. A fresh
clone starts with no database. To repeat the walkthrough with an empty history,
stop the API and delete `gate-management.sqlite3` before restarting. Do not
delete a database containing data you need. Databases created by older versions
retain their history, but existing history is not converted into current gate
assignments.
Grounds Crew sees notifications for the Crew ID entered on its page. Legacy
notifications created before crew IDs were stored remain available through
the unfiltered API but do not appear in a crew-specific list.

## Project Structure & Unbuilt Features

- `api.py`: FastAPI endpoints, configuration, and static frontend mounts.
- `gate_assignment_service/`: gates, gate updates, assignment service, and
  shared gate regulator.
- `flight_operations_service/`: flights, schedules, crew, readiness, and flight
  operations service.
- `database_repository/`: SQLite persistence.
- `external_integration_gateway/`: schedule integration and notification
  delivery adapters.
- `common/`: types shared by the backend components. `main.py` and
  `gate_management/` preserve compatibility imports.
- `frontend/passenger`, `frontend/flight-control`, `frontend/grounds-crew`:
  independent TypeScript/Vite applications. The unused `counter.ts` files and
  template assets are Vite scaffolding, not product features.
- `frontend/flight-deck`: a simple static page served by FastAPI.
- `tests/`: Python and Playwright tests; `requirements-dev.txt` contains the
  Python dependencies; each frontend has its own npm manifest.
- `sqlite_backup.py`: optional SQLite backup and recovery copy utility.
- `load_test.py`: optional API load-testing tool.

This is not a production airport system. The demo has no live external schedule
feed (only an integration endpoint), and with no webhook configured notification
"delivery" succeeds locally rather than contacting a crew service. Readiness
and missing-receipt alerts are in-app records, not external push
notifications. A maintenance rejection creates a Flight Deck in-app alert;
Flight Control currently selects the replacement manually. Crew filtering is
routing, not authentication: the local demo
does not verify a user's crew identity. When the crew page displays a
notification, it records a page receipt separately from acknowledgement; this
does not prove a person read it. The API checks for missing receipts every
five seconds and alerts Flight Control after three minutes; existing timely
acknowledgements also count as receipt evidence. A failed webhook delivery is
reported separately. The readiness selector can include older notifications;
the API rejects an assignment-specific readiness signal if the flight has
moved, departed, or belongs to another crew. For compatibility, API callers
that omit `notificationId` can still send a crew-only readiness signal; the
Grounds Crew UI uses the assignment-specific form. Pages poll every second. There is no UI
login for optional API authentication. The manual-fallback and Flight Deck
readiness endpoints store process-local flags. Gate history is kept without
automatic deletion; operational backups and long-term retention must still
be managed. End-to-end timing
requirements have not been established for a production deployment. See
[Requirements Reconciliation](./REQUIREMENTS_RECONCILIATION.md),
[Architecture Verification](./ARCHITECTURE_VERIFICATION.md), and
[Testing Report](./TESTING_REPORT.md) for design and test context; those reports
may describe planned requirements rather than current end-to-end behavior.
The approach and departure signals are manually reported; no external aircraft
location or departure feed is connected.
The passenger board is an external-system demonstration: each schedule record
is shown in both directions, using its arrival time for incoming and departure
time for outgoing. The current feed does not classify separate flight legs.

### Next steps

- Stop any running API and restart it using Quick Start to load the SQLite-only
  code.
- Commit and push all required changes, including the Flight Deck page and
  test files, before a grader clones the repository.
- SQLite is the selected database. Existing PostgreSQL databases, backups and
  local configuration were not modified or migrated to SQLite; the application
  no longer connects to them. If historical PostgreSQL data is needed, plan and
  verify a separate export to SQLite; no import is provided.
- Set up a backup schedule and verify recovery for the actual deployment before
  relying on the prototype for data that must be retained. The local backup
  and restore check does not prove operational five-year retention.

## Optional / Advanced Configuration

### SQLite backup and recovery

From the repository root with the Python environment activated, make a
consistent SQLite copy (even if the API is running):

```sh
python sqlite_backup.py gate-management.sqlite3 gate-management-backup.sqlite3
```

The destination must not already exist. To test recovery, stop the API and
copy the backup to a **new** file:

```sh
python sqlite_backup.py gate-management-backup.sqlite3 gate-management-recovered.sqlite3
```

Start the API using Quick Start, but replace `gate-management.sqlite3` in the
`GATE_MANAGEMENT_DATABASE` command with `gate-management-recovered.sqlite3`.
Check the expected history before relying on the copy. Neither command
overwrites the original database or an existing backup; choose a different
destination for each backup. Store backups separately and establish a real
backup schedule for any data that must be retained.

### API configuration and endpoint reference

`GATE_MANAGEMENT_DATABASE` selects the SQLite path (default
`gate-management.sqlite3`). `GATE_DEMO_MODE=1` seeds the demo. Optional
`GATE_NOTIFICATION_WEBHOOK_URL` sends notification JSON to an HTTP/HTTPS
endpoint; the adapter retries failures up to three attempts with short backoff
and a five-second timeout per request. Assignment waits at most five seconds
for delivery; a timed-out request may still complete in the background. If
delivery fails, the assignment remains in place and the API returns status
`NotificationFailed` so Flight Control can follow up manually. An unavailable
gate returns HTTP 409; a maintenance conflict also records a Flight Deck in-app
alert. Delivery is not a production-grade queue. With no
webhook, delivery is accepted locally.

The API supports optional bearer-token/JWT configuration through environment
variables in `api.py`. With no tokens or JWT keys configured, mutation endpoints
do not require authentication. The current browser UIs do not send bearer
credentials; do not expose this demo on an untrusted network.

- Read: `GET /health`, `/api/schedule`, `/api/gates/available`,
  `/api/notifications`, `/api/notifications/acknowledgements`,
  `/api/grounds-crew/readiness`, `/api/flight-deck/readiness`,
  `/api/notifications/manual-fallback`, `/api/auth/config`,
  `/api/alerts?recipient=flight_control` or `flight_deck`.
- Write: `POST /api/gates/{gateId}/assign`,
  `/api/flights/{flightId}/departure`, `/api/flight-deck/{flightId}/approaching`,
  `/api/notifications/{notificationId}/acknowledge`,
  `/api/notifications/receipts`,
  `/api/grounds-crew/{crewId}/readiness`, `/api/flight-deck/{flightId}/ready`,
  `/api/notifications/{notificationId}/manual-fallback`,
  `/api/integrations/schedule-updates`, `/api/auth/logout`,
  `/api/auth/callback`, `/api/auth/refresh`.

Use [Swagger UI](http://127.0.0.1:8000/docs) for request schemas. The builds
from Quick Start are also served by FastAPI at
`http://127.0.0.1:8000/passenger/`, `/flight-control/`, and `/grounds-crew/`;
they do not require the Vite servers. Flight Deck is always served at
`http://127.0.0.1:8000/flight-deck/`.

### Load testing

With the API running, this benchmark sends 100 concurrent-limited requests to
`/health` (not the assignment workflow):

```sh
python load_test.py --requests 100 --concurrency 10
```

### Tests

With the Quick Start frontend builds in place and the virtual environment
active, run the Python suite from the repository root:

```sh
python -m pytest
```

The Python tests use isolated temporary SQLite databases and do not modify the
demo database.

For browser tests, stop the Quick Start API first. From the repository root,
install the root test dependencies and Chromium:

```sh
npm install
npx playwright install chromium
```

Start a fresh, isolated demo API in one terminal. On Windows PowerShell:

```powershell
$env:GATE_DEMO_MODE = "1"
$env:GATE_MANAGEMENT_DATABASE = Join-Path ([System.IO.Path]::GetTempPath()) ("gate-e2e-" + [guid]::NewGuid().ToString() + ".sqlite3")
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

On macOS/Linux (bash/zsh):

```sh
export GATE_DEMO_MODE=1
export GATE_MANAGEMENT_DATABASE="$(mktemp -d)/gate-e2e.sqlite3"
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

In another terminal at the repository root:

```sh
npm run test:e2e -- --workers=1
```

Stop the test API with Ctrl+C. The browser suite uses the FastAPI-served builds,
not the Vite dev servers.

To run the longer timing checks, start a separate isolated API in one terminal
with the virtual environment active and the frontend builds in place:

```sh
python -m uvicorn tests.timing_api:app --host 127.0.0.1 --port 8765
```

In another terminal at the repository root, run the browser timing tests.
Windows PowerShell:

```powershell
$env:GATE_RUN_TIMING_TESTS = "1"
npm run test:e2e -- timing.spec.ts --workers=1
```

macOS/Linux (bash/zsh):

```sh
export GATE_RUN_TIMING_TESTS=1
npm run test:e2e -- timing.spec.ts --workers=1
```

The checks measure 1,000 schedule updates on both schedule boards, 100 incoming
notifications against five seconds, and 100 readiness notifications on both recipient pages. They
use a temporary SQLite database and may take several minutes. Stop the timing
API with Ctrl+C afterward. Results characterize the local test environment;
they do not guarantee timing under other deployment or network conditions.
