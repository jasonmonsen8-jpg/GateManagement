# Testing Report

## Latest local verification

After adding Grounds Crew gate-issue reporting on November 29, 2026:

- The full Python suite passed: 147 tests, with one Starlette/httpx deprecation
  warning. The Grounds Crew production build and all 13 browser workflows
  passed against an isolated SQLite demo.
- Gate-issue tests cover the reporting crew, duplicate and stale reports,
  maintenance persistence across restarts, retained assignments, alerts,
  reassignment, departure, and rejection of subsequent assignments to the reported gate.

After the assignment-specific readiness change on November 29, 2026:

- On Windows, a clean local source snapshot installed the README's Python and
  frontend dependencies, passed `pip check`, and built all three frontends.
  The README walkthrough passed using its SQLite demo and Vite servers, including
  the Swagger maintenance conflict and retry. This was not a fresh Git clone.
- The backend was split into component folders while preserving the `main.py`
  imports. The full Python suite passed: 142 tests and one Starlette/httpx
  deprecation warning.
- Fourteen focused readiness and SQLite migration tests passed, and the Grounds
  Crew production build passed.
- All 12 browser workflows passed against a fresh isolated demo database.
  An earlier run exposed a test-order dependency after the readiness test
  changed the active gate; the test was adjusted and the suite passed on rerun.
- A focused local timing run measured 100/100 assignment-specific readiness
  alerts on both recipient pages within five seconds. The broader schedule and
  incoming-notification timing checks below were not repeated in this run.
- SQLite backup and recovery tests use temporary databases and cover preserving
  history, refusing an existing destination, and rejecting a missing or invalid
  source. This does not establish a deployed backup schedule or five-year retention.

On November 29, 2026, using Windows:

- Python: 136 passed, 1 Starlette/httpx
  deprecation warning.
- A fresh Python virtual environment installed `requirements-dev.txt` without
  the PostgreSQL driver; `pip check` and the full SQLite test suite passed.
  An earlier concurrent run had one webhook-retry test failure; it passed both
  in isolation and on the subsequent full run without competing workloads.
- All three TypeScript production builds completed.
- Twelve Playwright workflow tests passed against FastAPI-served builds and a
  separate SQLite demo database, including passenger sorting, page receipt,
  the maintenance conflict and retry, and the manual approach/departure signals.
  The demo API reported SQLite even with a legacy PostgreSQL connection setting.
  The README walkthrough was also previously exercised against the Vite
  development servers. See the README for setup and commands.
- In a separate local timing run during this verification, 1,000/1,000 schedule updates appeared on both
  schedule boards within five seconds, 100/100 incoming notifications appeared
  for the selected crew within five seconds, and 100/100 readiness alerts appeared
  on both recipient pages within five seconds.

The application and tests use SQLite only. Tests use temporary databases rather
than the demo database. Legacy PostgreSQL data and local configuration were
not modified or imported.

## Coverage and limitations

- Python tests cover schedule and gate behavior, concurrent SQLite assignment,
  restart recovery, notification failure, page receipts, acknowledgements, readiness,
  in-app alerts, authentication, and API responses. The maintenance test
  verifies Flight Deck alerts survive a SQLite restart, a different gate can be
  assigned, and departures release gates atomically while preserving history.
- Playwright tests cover the three main interfaces, preserving an in-progress
  selection, crew-specific assignment propagation, acknowledgement, readiness,
  and readiness alerts in Flight Control and the Flight Deck page.
- Timing tests use an isolated local SQLite API and browser pages, not an
  external delivery service or a production network. The schedule timing test
  checks the Passenger and Flight Control boards, not every possible consumer.
- A SQLite test reloads a gate activity record dated over five years ago. The
  application does not automatically delete this history, but the test does not
  prove operational retention, backups, or recovery over five years.
- macOS and Linux were not verified in this local run.
- Previous load measurements were local observations, not current deployment
  guarantees.

## Outstanding requirements and optional production work

All-interface timing, meeting records, and operational five-year retention
have not been established. Crew-page receipt is a prototype proxy and does not
prove that a person read a notification. The passenger demo shows each record
in both directions; the data feed does not classify separate flight legs.
Approach and departure are manually reported, not connected to an aircraft feed.

For production, possible improvements include a live external schedule feed and production-grade
delivery integration, authenticated UI flows, operational backup and restore
verification, and performance and retention validation in deployment. In-app
alerts are not external push notifications. Selecting and sending a flight
takes two actions after the gate, crew, and landing confirmation are prepared;
the complete workflow requires additional preparation actions. The README lists
exact setup, walkthrough, and test commands.
