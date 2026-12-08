# GateManagement

A local airport gate-management prototype: Flight Control assigns a gate to a
flight, Grounds Crew receives and acknowledges the notification, and the
Passenger board displays the assignment. Flight Control and Flight Deck can
also view in-app readiness alerts.

**Repository:** [github.com/jasonmonsen8-jpg/GateManagement](https://github.com/jasonmonsen8-jpg/GateManagement)

## Quick Start: Run locally in 5 steps

1. **Install:** [Git](https://git-scm.com/downloads),
   [Python 3.12](https://www.python.org/downloads/) with `venv` and `pip`, and
   [Node.js with npm](https://nodejs.org/en/download) (Node 20.19+ in the 20.x
   line, or 22.12+). On Windows, install the Python launcher and add Python to
   PATH. On Linux, install the distribution's Python venv package if needed.
   No separate database server or Docker is required.

2. **Clone the repository:**

   ```sh
   cd ~
   git clone https://github.com/jasonmonsen8-jpg/GateManagement.git
   cd GateManagement
   ```

3. **Install the Python dependencies** from the repository root:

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
   -ExecutionPolicy Bypass` in this terminal and retry. On macOS or Linux:

   ```sh
   python3.12 -m venv venv
   source venv/bin/activate
   python -m pip install -r requirements-dev.txt
   ```

4. **Install and build the three frontends.** First clear any split-deployment
   API URL in this terminal:

   Windows PowerShell:

   ```powershell
   $env:VITE_API_BASE_URL = ""
   ```

   macOS/Linux:

   ```sh
   export VITE_API_BASE_URL=""
   ```

   Then run these commands from the repository root in either shell:

   ```sh
   npm --prefix flight_control_ui/passenger install
   npm --prefix flight_control_ui/passenger run build
   npm --prefix flight_control_ui/flight-control install
   npm --prefix flight_control_ui/flight-control run build
   npm --prefix flight_control_ui/grounds-crew install
   npm --prefix flight_control_ui/grounds-crew run build
   ```

   The API serves these builds and needs all three `dist` directories at
   startup. If PowerShell blocks npm, run `Set-ExecutionPolicy -Scope Process
   -ExecutionPolicy Bypass` in this terminal.

5. **Start the app.** From the repository root, with the virtual environment
   active, use the commands for your shell. They start `api:app` from
   [`api.py`](./api.py), seed demo flights, and clear deployment-specific
   authentication, database, and webhook settings for this terminal:

   Windows PowerShell:

   ```powershell
   foreach ($name in @("API_ONLY", "DATABASE_PATH", "GATE_SEEDED_SCHEDULE", "GATE_API_TOKEN", "GATE_JWT_SECRET", "GATE_JWT_PUBLIC_KEY", "FLIGHT_CONTROL_API_TOKEN", "FLIGHT_DECK_API_TOKEN", "GROUNDS_CREW_API_TOKEN", "SCHEDULE_SYSTEM_API_TOKEN", "GATE_NOTIFICATION_WEBHOOK_URL")) { Remove-Item "Env:$name" -ErrorAction SilentlyContinue }
   $env:GATE_DEMO_MODE = "1"
   $env:GATE_MANAGEMENT_DATABASE = "gate-management.sqlite3"
   python -m uvicorn api:app --host 127.0.0.1 --port 8000
   ```

   macOS/Linux (bash/zsh):

   ```sh
   unset API_ONLY DATABASE_PATH GATE_SEEDED_SCHEDULE GATE_API_TOKEN GATE_JWT_SECRET GATE_JWT_PUBLIC_KEY FLIGHT_CONTROL_API_TOKEN FLIGHT_DECK_API_TOKEN GROUNDS_CREW_API_TOKEN SCHEDULE_SYSTEM_API_TOKEN GATE_NOTIFICATION_WEBHOOK_URL
   export GATE_DEMO_MODE=1
   export GATE_MANAGEMENT_DATABASE=gate-management.sqlite3
   python -m uvicorn api:app --host 127.0.0.1 --port 8000
   ```

   Keep the terminal open and visit:

   - [Flight Control](http://127.0.0.1:8000/flight-control/)
   - [Grounds Crew](http://127.0.0.1:8000/grounds-crew/)
   - [Passenger Flight Board](http://127.0.0.1:8000/passenger/)
   - [Flight Deck](http://127.0.0.1:8000/flight-deck/)

   [Health](http://127.0.0.1:8000/health) should report
   `{"status":"ok","database":"sqlite"}`. Stop the app with Ctrl+C.

For frontend development, optionally start each Vite dev server in a separate
terminal from the repository root using `npm --prefix flight_control_ui/passenger
run dev`, `npm --prefix flight_control_ui/flight-control run dev`, or
`npm --prefix flight_control_ui/grounds-crew run dev`. Keep the API running;
Vite proxies `/api` to port 8000. The dev servers normally use ports 5173,
5174, and 5175 respectively and may select other ports if those are occupied.

## Core Use Case Walkthrough

With the API running, the demo provides flights `WL101` (SLC to DEN),
`WL202` (SLC to PHX), and `WL303` (SLC to LAS), with gates `A1`, `B2`,
`C3`, and `D4` at API startup. Existing database assignments and maintenance
reports determine which gates are available. For this walkthrough, use a fresh
database; each flight can be assigned only until it has departed.

1. Open [Flight Control](http://127.0.0.1:8000/flight-control/). Under **Prepare
   the assignment**, select gate `A1 — Terminal 1`, enter `1` for **Grounds
   Crew ID**, and check **I confirm landing conditions** for `WL101`. Under
   **Select and send**, select `WL101` and click **Assign gate**. Expect
   `Assigned A1 to WL101` and the flight row to show terminal 1 and gate A1.
2. Open [Grounds Crew](http://127.0.0.1:8000/grounds-crew/). The notification
   shows flight WL101, terminal 1, gate A1, and ETA. With Crew ID `1`, click
   **Acknowledge arrival**; the button changes to **Acknowledged**. Under
   **Departure readiness**, confirm the **Flight and gate assignment** shows
   WL101, terminal 1, and gate A1. Click **Signal readiness** with the
   prefilled checklist and see `Crew 1 marked ready`.
3. Open the [Passenger Flight Board](http://127.0.0.1:8000/passenger/); the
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
6. **Maintenance exception:** in Grounds Crew, with Crew ID `1` and the WL101
   assignment selected, click **Report gate unavailable**. The page confirms
   that A1 was reported and Flight Control alerted. Flight Control and Flight
   Deck display an alert identifying A1 and WL101. Grounds Crew shows
   **Gate Unavailable - Reassign**, and Flight Control shows **Needs Reassignment**.
   Only active assignments can be selected for reporting; historical
   notifications show **Assignment ended**. The A1 assignment stays in
   place until Flight Control selects a replacement: in Flight Control select
   `B2 — Terminal 2`, check the landing confirmation, select `WL101` if
   necessary, and click **Assign gate**. The assignment moves to B2; A1 remains
   under maintenance and cannot be selected. After the gate is repaired, Grounds
   Crew can select it under **Clear gate maintenance** and click **Mark gate
   clear**. If a flight is still assigned, the gate remains occupied; otherwise
   it becomes available. Maintenance and clearance persist across API restarts.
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

SQLite retains reported gate maintenance, gate assignments, departures, notification updates, page
receipts, acknowledgements, readiness records, and alerts across API restarts. The default three demo
flights are recreated on startup; changes to their schedules are not persisted.
The optional seeded schedule described below stores its flight details in SQLite.
A fresh clone starts with no database. To repeat the walkthrough
with an empty history, stop the API and start it with a new database path; keep
the previous database if its history is needed. See the split deployment reset
instructions below. Databases created by older versions retain their history,
but existing history is not converted into current gate assignments.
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
- `flight_control_ui/passenger`, `flight_control_ui/flight-control`, `flight_control_ui/grounds-crew`:
  independent TypeScript/Vite applications. The unused `counter.ts` files and
  template assets are Vite scaffolding, not product features.
- `frontend/flight-deck`: a simple static page served by FastAPI.
- `tests/`: Python and Playwright tests; `requirements-dev.txt` contains the
  Python dependencies; each frontend has its own npm manifest.
- `sqlite_backup.py`: optional SQLite backup and recovery copy utility.
- `seed_flights.py`: optional one-year demo flight seeding command.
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

The demo does not require authentication by default. Its legacy optional
role-token/JWT settings protect selected mutations only; there is no sign-in
flow in the application. Do not expose this configuration on an untrusted
network.

- Read: `GET /health`, `/api/schedule`, `/api/gates/available`, `/api/gates/maintenance`,
  `/api/notifications`, `/api/notifications/acknowledgements`,
  `/api/grounds-crew/readiness`, `/api/flight-deck/readiness`,
  `/api/notifications/manual-fallback`,
  `/api/alerts?recipient=flight_control` or `flight_deck`.
- Write: `POST /api/gates/{gateId}/assign`,
  `/api/flights/{flightId}/departure`, `/api/flight-deck/{flightId}/approaching`,
  `/api/notifications/{notificationId}/acknowledge`,
  `/api/notifications/receipts`,
  `/api/grounds-crew/{crewId}/readiness`, `/api/flight-deck/{flightId}/ready`,
  `/api/grounds-crew/{crewId}/gate-issue`,
  `/api/grounds-crew/{crewId}/gates/{gateId}/clear`,
  `/api/notifications/{notificationId}/manual-fallback`,
  `/api/integrations/schedule-updates`.

Use [Swagger UI](http://127.0.0.1:8000/docs) for request schemas. The builds
from Quick Start are also served by FastAPI at
`http://127.0.0.1:8000/passenger/`, `/flight-control/`, and `/grounds-crew/`;
they do not require the Vite servers. Flight Deck is always served at
`http://127.0.0.1:8000/flight-deck/`.

### Split deployment: Render and Oracle

This course demo runs the Flight Control and Grounds Crew static sites on
Render, and FastAPI with SQLite on an Oracle Ubuntu VM. A Cloudflare Quick
Tunnel provides a temporary HTTPS address without a domain or Cloudflare
account:

```
Browser -> Render site -> Cloudflare HTTPS tunnel -> VM localhost:8000 -> SQLite
```

**Security and availability:** This is not a production deployment. There is
no application sign-in: anyone with the tunnel URL can read and modify demo
data. HTTPS and CORS do not provide authorization. Use only synthetic data and
do not expose the API without independently verified access controls. Quick
Tunnels have no uptime guarantee; their hostname changes when recreated.
See [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/).
The Passenger and Flight Deck pages are not included in this API-only
deployment.

#### 1. Prepare the Oracle VM

SSH into the Ubuntu VM using your Oracle-provided SSH key and public IP. Do not
share the private key. Use Python 3.12 with `venv` and `pip`; the Ubuntu 20.04
system Python 3.8 is too old for this project. Ubuntu 20.04 is past standard
security support and needs a separate security-maintenance or migration plan.
Do not replace Ubuntu's system Python.

Clone the repository if needed, or update an existing clean checkout:

```sh
cd ~
git clone https://github.com/jasonmonsen8-jpg/GateManagement.git
cd GateManagement
```

For an existing checkout, use `cd ~/GateManagement` and `git pull --ff-only`
instead. Make sure the deployment branch contains the intended changes.

If Python 3.12 is already installed, create the virtual environment and
install dependencies. If `venv312` already exists, confirm it uses Python
3.12 before reusing it rather than overwriting it:

```sh
cd ~/GateManagement
python3.12 -m venv venv312
source venv312/bin/activate
python --version
python -m pip install -r requirements-dev.txt
```

If `python3.12` is not on `PATH`, use its full path. In the tested Ubuntu
20.04 VM, it was built from the
[official Python 3.12.16 source](https://www.python.org/downloads/release/python-31216/)
into `~/.local/python-3.12.16`, so the venv command was:

```sh
~/.local/python-3.12.16/bin/python3.12 -m venv venv312
```

For that older VM, the following is one way to build Python without changing
the system interpreter. A build may take a long time; use tmux so an SSH
disconnect does not stop it. Review the official release page for a newer
security release and its checksum before repeating this later.

```sh
sudo apt update
sudo apt install -y build-essential curl xz-utils tmux libssl-dev zlib1g-dev libbz2-dev libreadline-dev libsqlite3-dev libffi-dev liblzma-dev
tmux new -s python-build
```

Inside that session:

```sh
BUILD_DIR="$(mktemp -d "$HOME/python-build-XXXXXXXX")" &&
cd "$BUILD_DIR" &&
curl -fsSLO https://www.python.org/ftp/python/3.12.16/Python-3.12.16.tar.xz &&
echo "b5796915dc45ff745cfb4e990a7e7c93d6f546328a102ce31448d69ebc37575c  Python-3.12.16.tar.xz" | sha256sum -c - &&
tar -xf Python-3.12.16.tar.xz &&
cd Python-3.12.16 &&
./configure --prefix="$HOME/.local/python-3.12.16" &&
make &&
make install &&
~/.local/python-3.12.16/bin/python3.12 --version
```

After it finishes, exit the build session and create the `venv312` environment
as shown above. If an install fails, resolve the reported error before starting
the API. `No module named uvicorn` means the active Python environment does not
have the required dependencies.

#### 2. Start the backend

Install `tmux` if needed, then create a backend session:

```sh
sudo apt install -y tmux
tmux new -s gate-api
```

Inside it, start the API from the repository root:

```sh
cd ~/GateManagement
source venv312/bin/activate
mkdir -p ~/gate-management-data
export API_ONLY=true
export GATE_DEMO_MODE=1
export DATABASE_PATH="$HOME/gate-management-data/gate-management.sqlite3"
export CORS_ORIGINS="https://groundscrew.onrender.com,https://gatemanagement-4glx.onrender.com"
python -m uvicorn api:app --host 127.0.0.1 --port 8000 --workers 1
```

Keep the process running. `API_ONLY=true` skips frontend mounts and disables
API documentation, so frontend builds are not needed on the VM. Use one worker:
some state is process-local. `DATABASE_PATH` selects the SQLite file outside the
checkout and takes precedence over `GATE_MANAGEMENT_DATABASE`. If you change
it for a reset, use the new path for subsequent restarts. Add other exact
frontend origins to `CORS_ORIGINS` as a comma-separated list if needed.

In another SSH session, verify the backend:

```sh
curl -i --max-time 5 http://127.0.0.1:8000/health
curl -i --max-time 5 -H "Origin: https://groundscrew.onrender.com" http://127.0.0.1:8000/api/notifications?crewId=1
```

Health should report `{"status":"ok","database":"sqlite"}`. The API response
should include `Access-Control-Allow-Origin` matching the requested Render
origin. The `/health` response identifies the configured repository; it does
not by itself verify a complete read/write workflow.

#### 3. Start the HTTPS tunnel

Keep the backend listening on `127.0.0.1`. Do not open port 8000 in the Oracle
VCN or VM firewall; the tunnel connects outbound. Use a separate SSH session
and tmux session for the tunnel:

```sh
tmux new -s gate-tunnel
```

If `cloudflared` is not installed, download the official binary for the VM's
architecture:

```sh
case "$(uname -m)" in x86_64) ARCH=amd64 ;; aarch64|arm64) ARCH=arm64 ;; *) echo "Unsupported architecture"; ARCH="" ;; esac
if [ -n "$ARCH" ]; then mkdir -p ~/bin && curl -fL "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-$ARCH" -o ~/bin/cloudflared && chmod +x ~/bin/cloudflared; fi
```

Start the tunnel and leave it running:

```sh
~/bin/cloudflared tunnel --url http://127.0.0.1:8000
```

Copy the `https://...trycloudflare.com` address printed near the beginning of
the output, and open `<tunnel-url>/health` in a browser. A registered tunnel
connection confirms the Cloudflare connection; check `/health` separately to
confirm the backend responds. If provisioning returns 429, wait briefly and
retry; Quick Tunnels are not guaranteed to be available.

To find a URL that has scrolled out of view, in a separate SSH session run:

```sh
tmux list-panes -a -F '#{pane_id} #{pane_current_command}' | while read -r pane cmd; do if [ "$cmd" = "cloudflared" ]; then tmux capture-pane -p -t "$pane" -S -2000 | grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' | sort -u; fi; done
```

This may show old URLs as well as the current one. Test each `/health` and use
the one that responds for this VM. Do not restart the tunnel just to find its
URL.

#### 4. Configure Render

Create two Render Static Sites from this repository:

| Site | Root directory | Build command | Publish directory |
| --- | --- | --- | --- |
| Flight Control | `flight_control_ui/flight-control` | `npm install && npm run build` | `dist` |
| Grounds Crew | `flight_control_ui/grounds-crew` | `npm install && npm run build` | `dist` |

For **each** site, under Environment set `VITE_API_BASE_URL` to the current
plain tunnel URL, for example `https://example.trycloudflare.com`. Do not include
`/health`, quotation marks, a Markdown link, or `VITE_API_BASE_URL=` in the
value field. Save and redeploy both sites: Vite embeds the value at build time.
The value is public and must not contain credentials. An unset value keeps
same-origin local behavior.

The builds use relative asset URLs for both Render roots and FastAPI's local
subpaths. Both sites import `flight_control_ui/shared/`; include it in any
Render build filters. If legacy API token or JWT settings are enabled on the
VM, selected mutations require tokens, which these frontends do not supply.

#### 5. Operate, test, and reset

Before a demo, verify local and tunnel `/health`, open both Render sites, and
test a Flight Control gate assignment and its Grounds Crew notification and
readiness response. A successful health check alone does not establish that
the workflow or browser CORS works.

The demo arrivals are generated approximately 30 minutes after backend
startup; the browser displays them in its local time zone. Restarting the
backend refreshes these times, but existing assignments, departures,
notifications, and other SQLite records remain. Assignments are allowed only
from 30 minutes before arrival through arrival.

For a complete reset, stop the backend gracefully, **leave the tunnel running**,
and restart the backend using a new database file. For example, in the backend
session after stopping Uvicorn with Ctrl+C:

```sh
DATABASE_PATH="$(mktemp "$HOME/gate-management-data/demo-XXXXXXXX.sqlite3")" &&
export DATABASE_PATH &&
echo "$DATABASE_PATH"
```

Record the new path and use it on later backend restarts. If using the seeded
schedule, run `python seed_flights.py --database "$DATABASE_PATH"` before
restarting. The other environment variables from step 2 must still be set.
Then run `python -m uvicorn api:app --host 127.0.0.1 --port 8000 --workers 1`.
This creates a fresh database and preserves the previous file; it does not
delete or back up that file. For a consistent backup and restore test, use
`sqlite_backup.py` as described above. SQLite WAL is not enabled
automatically; verify the deployed SQLite library has the WAL-reset fix
before considering it.

To detach from tmux without stopping a running process, press Ctrl+B, then D.
Use `tmux ls` and `tmux attach -t <session-name>` to reconnect. An SSH
disconnect does not stop processes running in tmux, but a VM reboot does.
After a reboot, restart the backend with the intended database path, then
start a new tunnel, update `VITE_API_BASE_URL` on both Render sites, and
redeploy. Restarting only the backend does not require a new tunnel URL.

Troubleshooting:

- A blank site with `Invalid URL` means the Render value is not a plain valid
  URL; correct it and redeploy. Asset 404s under a subpath can indicate an old
  build or incorrect publish directory.
- `Failed to fetch` can mean the backend or tunnel is unavailable, the tunnel
  URL changed, or CORS is not configured for the site. Check local `/health`,
  tunnel `/health`, and the browser console and network response.
- `Address already in use` means another process is listening on port 8000.
  Inspect it with `sudo ss -lntp 'sport = :8000'` and verify its identity before
  stopping it; do not start a second worker or kill an unrelated process.
- If health requests hang despite a listening process, inspect its status with
  `ps -p <PID> -o pid,ppid,stat,etime,args`. A `T` status indicates a suspended
  process. Resume the verified backend with `kill -CONT <PID>` or use `fg` in
  the shell that suspended it. Ctrl+Z suspends a foreground process; Ctrl+C
  stops it.

### Optional: one-year seeded schedule

The default demo still uses three startup-generated flights. To opt in to a
larger SQLite-backed schedule, seed the intended database once and set
`GATE_SEEDED_SCHEDULE=1` before starting the API:

1. Stop the backend gracefully and leave the tunnel running. In the backend
   shell, check `echo "$DATABASE_PATH"` and confirm it is the database you
   intend to use. Activate the Python environment and `cd ~/GateManagement`.
2. Back up the database, then seed it. Replace the path only if necessary;
   never point these commands at an unrelated database:

   ```sh
   test -f "$DATABASE_PATH" &&
   python sqlite_backup.py "$DATABASE_PATH" "$DATABASE_PATH.before-seed-$(date +%Y%m%d-%H%M%S).sqlite3" &&
   python seed_flights.py --database "$DATABASE_PATH"
   ```

   The backup is a consistent SQLite copy and does not overwrite existing
   files. If any command fails, resolve the error before continuing. The seed
   command can also create a new database if its parent directory exists;
   the example above deliberately requires the current database to exist.
3. In the same backend shell, retain the API, demo, CORS, and database
   variables from the split deployment instructions, then run:

   ```sh
   export GATE_SEEDED_SCHEDULE=1
   python -m uvicorn api:app --host 127.0.0.1 --port 8000 --workers 1
   ```

   Keep this variable and the same database path for subsequent restarts.
   The API fails explicitly if seeded mode is enabled without a complete seed.
   Verify `/health`, both Render pages, and an assignment/crew workflow. No
   frontend rebuild is needed if the tunnel URL hasn't changed.

The seed creates exactly 35,040 unique flights: two per half-hour for 365 days,
starting at the next UTC half-hour (or the current half-hour if exactly
aligned). The dates are fixed rather than rolling; browsers display them in
their local time zone. Re-running the seed leaves existing records and
assignments unchanged. To create a fresh year, use a **new** database as
described in the reset instructions; doing so starts with empty history.

In seeded mode the API returns flights with arrivals from two hours before
now through the next 24 hours, plus active assigned flights outside that
window. The three legacy demo flights are also included when `GATE_DEMO_MODE=1`,
so their old assignments remain accessible. The seeded records and changes
to their schedules persist across restarts; legacy demo flight details remain
startup-generated. Each seeded flight can be assigned only from 30 minutes
before its arrival through arrival.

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

To test the split deployment locally with real CORS, use isolated
demo data. From the repository root in PowerShell, build both frontends for
the local test API:

```powershell
$env:VITE_API_BASE_URL = "http://127.0.0.1:8767/"
npm --prefix flight_control_ui\flight-control run build
npm --prefix flight_control_ui\grounds-crew run build
```

In a second terminal at the repository root, start the isolated backend:

```powershell
$env:API_ONLY = "true"
$env:GATE_DEMO_MODE = "1"
$env:DATABASE_PATH = Join-Path ([System.IO.Path]::GetTempPath()) ("gate-split-" + [guid]::NewGuid().ToString() + ".sqlite3")
$env:CORS_ORIGINS = "http://127.0.0.1:8765,http://127.0.0.1:8766"
python -m uvicorn api:app --host 127.0.0.1 --port 8767 --workers 1
```

In two more terminals at the repository root, serve the two builds:

```powershell
python -m http.server 8765 --bind 127.0.0.1 --directory flight_control_ui\flight-control\dist
```

```powershell
python -m http.server 8766 --bind 127.0.0.1 --directory flight_control_ui\grounds-crew\dist
```

In another terminal run:

```powershell
$env:GATE_RUN_SPLIT_TESTS = "1"
npm run test:e2e -- split.spec.ts --workers=1
```

For the seeded workflow too, stop the isolated backend, seed its test database
with `python seed_flights.py --database "$env:DATABASE_PATH"`, set
`$env:GATE_SEEDED_SCHEDULE = "1"`, and restart it before running the same
browser command. Use a fresh isolated database for each run.

Stop the three servers afterward. Rebuild both frontends with
`VITE_API_BASE_URL` unset before using the regular local demo.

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
