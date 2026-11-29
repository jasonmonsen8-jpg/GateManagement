# GateManagement
This is a model system of how communication between gate managers and grounds crew could look for quick efficient communication at an airport.

## Requirements

The normalized and reconciled requirements are maintained in
[Requirements Reconciliation](./REQUIREMENTS_RECONCILIATION.md).

## API Configuration

Start the API on port 8000:

```powershell
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

Use the following optional environment variables:

- `GATE_MANAGEMENT_DATABASE`: SQLite database file path. Defaults to
  `gate-management.sqlite3`.
- `GATE_POSTGRES_CONNECTION`: optional PostgreSQL connection string. The
  development server is available at `127.0.0.1:5432` when the Docker container
  is running.
- `GATE_NOTIFICATION_WEBHOOK_URL`: optional HTTPS endpoint receiving incoming
  flight notification JSON. If omitted, local prototype delivery is accepted.
- `GATE_DEMO_MODE`: set to `1` to load one demo flight and three available
  gates for local UI demonstrations.

Webhook delivery uses an HTTP/HTTPS URL, a five-second timeout, and 2xx success
responses. Invalid URLs and non-2xx or timed-out responses are delivery
failures. Automatic retry/backoff should be added before production use.

## API Endpoints

Read endpoints:

- `GET /health`
- `GET /api/schedule`
- `GET /api/gates/available`
- `GET /api/notifications`
- `GET /api/notifications/acknowledgements`
- `GET /api/grounds-crew/readiness`

Mutation endpoints:

- `POST /api/gates/{gateId}/assign`
- `POST /api/notifications/{notificationId}/acknowledge`
- `POST /api/grounds-crew/{crewId}/readiness`
- `POST /api/integrations/schedule-updates`

FastAPI's interactive Swagger documentation is available at
`http://127.0.0.1:8000/docs` while the server is running.

## PostgreSQL Migration and Backups

Run the SQLite-to-PostgreSQL migration:

```powershell
python migrate_to_postgresql.py
```

Create a timestamped PostgreSQL backup:

```powershell
python backup_postgresql.py
```

Backups are written under `backups/` and excluded from Git.

Restore a PostgreSQL backup:

```powershell
python restore_postgresql.py <backup.sql>
```

Restore operations should be run only against a stopped or maintenance-mode
API instance and verified against a test database before production use.

For scheduled local backups:

```powershell
$env:GATE_BACKUP_INTERVAL_SECONDS = "86400"
python scheduled_backup.py
```

## HTTP Load Test

With the API running on port 8000:

```powershell
python load_test.py --requests 100 --concurrency 10
```

## Passenger TypeScript UI

Build the production bundle:

```powershell
Set-Location frontend\passenger
$env:Path = "C:\Program Files\nodejs;" + $env:Path
npm.cmd run build
Set-Location ..\..
```

Run the Vite development server:

```powershell
Set-Location frontend\passenger
$env:Path = "C:\Program Files\nodejs;" + $env:Path
npm.cmd run dev
```

The Vite server runs on port 5173 and proxies `/api` to
`http://127.0.0.1:8000`. The production build is served by FastAPI at
`http://127.0.0.1:8000/passenger/`.

## Flight Control TypeScript UI

Build the production bundle:

```powershell
Set-Location frontend\flight-control
$env:Path = "C:\Program Files\nodejs;" + $env:Path
npm.cmd run build
Set-Location ..\..
```

Run the development server:

```powershell
Set-Location frontend\flight-control
$env:Path = "C:\Program Files\nodejs;" + $env:Path
npm.cmd run dev
```

The Vite server runs on port 5174 and proxies `/api` to
`http://127.0.0.1:8000`. The production build is served at
`http://127.0.0.1:8000/flight-control/`.

## Grounds Crew TypeScript UI

Build the production bundle:

```powershell
Set-Location frontend\grounds-crew
$env:Path = "C:\Program Files\nodejs;" + $env:Path
npm.cmd run build
Set-Location ..\..
```

Run the development server:

```powershell
Set-Location frontend\grounds-crew
$env:Path = "C:\Program Files\nodejs;" + $env:Path
npm.cmd run dev
```

The Vite server runs on port 5175 and proxies `/api` to
`http://127.0.0.1:8000`. The production build is served at
`http://127.0.0.1:8000/grounds-crew/`.

## Verification

See [TESTING_REPORT.md](./TESTING_REPORT.md) for the test summary and remaining
deployment work.

See [ARCHITECTURE_VERIFICATION.md](./ARCHITECTURE_VERIFICATION.md) for the
documented A2/A3 architecture comparison and remaining gaps.

## Secure Local Credential Setup

PostgreSQL credentials are kept in the ignored `.env.postgres` file. The
password is not printed or committed. To load the connection values into
PowerShell for the API:

```powershell
$values = @{}
Get-Content .env.postgres | ForEach-Object {
  if ($_ -match '^([^=]+)=(.*)$') {
    $values[$matches[1]] = $matches[2]
  }
}
$env:GATE_POSTGRES_CONNECTION = "host=127.0.0.1 port=$($values.POSTGRES_PORT) dbname=$($values.POSTGRES_DB) user=$($values.POSTGRES_USER) password=$($values.POSTGRES_PASSWORD)"
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

