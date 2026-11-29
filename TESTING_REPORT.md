# Testing Report

## Summary

- Test runner: pytest
- Result: 106 tests passed
- Domain and API suites: passing
- Remaining warning: Starlette test-client deprecation for `httpx`

## Test Areas

| Area | Requirement | Verification |
|---|---|---|
| Public flight schedule | FR-1 | Tests flight number, airline, origin, destination, times, terminal, gate, and status |
| Incoming notifications | FR-2 | Tests required payload fields, 14-second success, and 16-second failure |
| Readiness notifications | FR-3 | Tests both recipients and a 100-event threshold sample |
| Gate assignment | FR-4 | Tests available, occupied, maintenance, and alternate-gate behavior |
| Atomic assignment | FR-5 | Tests concurrent assignment to one gate |
| External schedule updates | FR-6 | Tests valid, invalid, stale, unknown-flight, unknown-gate, and invalid-terminal updates |
| Notification failure | FR-7 | Tests before-timeout, acknowledgment, repeated-failure, and three-minute timeout behavior |
| Latency | NFR-1 | Tests 1,000 schedule updates against a five-second completion threshold |
| Retention | NFR-3 | Tests five-year and four-year gate activity fixtures |
| SQLite persistence | FR-5, FR-7, NFR-3 | Tests assignment, acknowledgment, readiness, and reload behavior |
| HTTP API | UC-1 | Tests health, schedule, gates, assignment, acknowledgment, readiness, notifications, and schedule integration |
| TypeScript UI | US-1, US-3, US-4 | Tests Passenger, Flight Control, and Grounds Crew production routes |
| Authorization | System security | Tests missing tokens, valid tokens, and role separation |
| JWT authentication | System security | Tests valid HS256 role claims, expired JWTs, wrong roles, and required claims |
| RS256 OIDC authentication | System security | Tests valid role/issuer/audience claims plus wrong issuer, audience, role, and expiry behavior |
| PostgreSQL persistence | Database migration | Tests save, reload, duplicate rejection, and Docker PostgreSQL connectivity |
| HTTP load benchmark | Performance | 100 `/health` requests at concurrency 10 completed with 100 successes; p95 0.4058 seconds |
| Authenticated PostgreSQL load | Concurrency | 100 concurrent assignments: 1 accepted and 99 rejected after gate occupancy; 1.1231 seconds total |
| PostgreSQL backup/restore | Recovery | Latest SQL dump restored into an isolated database; 3 gate update records verified |
| Browser workflows | UC-1 | 6 Playwright tests cover all three UI routes, assignment propagation, acknowledgement, and readiness |

## HTTP API Results

The API tests verify:

- `401` for missing configured bearer authentication
- `403` for a valid token assigned to the wrong role
- `404` for unknown flights or gates
- `409` for unavailable gates or invalid/stale schedule updates
- Successful assignment and persisted state behavior

## SQLite Persistence Results

SQLite tests verify:

- Gate updates survive repository recreation
- Duplicate update IDs are rejected
- Final assignment status replaces pending status
- Notification acknowledgements survive recreation
- Grounds Crew readiness survives recreation

## Command

Run the complete suite:

```powershell
python -m pytest
```

Run coverage analysis:

```powershell
python -m pytest --cov=main --cov-report=term-missing
```

## Remaining Product Work

The current prototype is not yet a production deployment. Before deployment:

1. Replace the prototype bearer token configuration with a managed identity or JWT/OIDC provider.
2. Replace SQLite with a dedicated server database for multi-instance use.
3. Build Flight Control, Grounds Crew, and Passenger-facing clients.
4. Add real notification delivery integration.
5. Add automated scheduled backups and restore procedures.
6. Run load testing against the actual HTTP deployment.
