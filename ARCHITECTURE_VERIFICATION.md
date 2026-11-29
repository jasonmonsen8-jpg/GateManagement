# Architecture Verification

## Sources Compared

- Assignment 2 UML class/component and traceability diagrams
- Assignment 3 architecture decisions and four views
- Current Python implementation and FastAPI UI routes

## Overall Result

**Near architectural match.** The named application components now exist, and
the prototype preserves client-server, REST, repository, and persistence ideas.
Explicit package surfaces exist for domain, application, repositories, and
presentation, while `main.py` compatibility remains for existing imports.

## Pattern Match

| A3 Pattern | Current Result | Verification |
|---|---|---|
| Client-server | Matched | TypeScript browser apps and Passenger/Flight Control/Grounds Crew clients call FastAPI |
| REST API communication | Matched | Read and mutation endpoints are defined in `api.py` |
| Repository | Matched | `DatabaseRepository` and `PostgreSQLRepository` isolate persistence |
| Layered architecture | Partial | Domain/state logic remains in `main.py`; API presentation is separate, but not all layers are folders/packages |
| MVC | Partial | FastAPI routes act as presentation/controller behavior; no formal MVC framework/client-state separation |
| External integration boundary | Partial | `ExternalScheduleUpdate` and `applyExternalScheduleUpdate` exist, but there is no named `ExternalIntegrationGateway` class |

## Component Match

| A3 Component | Current Equivalent | Status |
|---|---|---|
| `FlightControlUI` | Flight Control Vite application | Matched at UI level |
| `GateAssignmentService` | Dedicated wrapper around gate assignment and available-gate lookup | Matched |
| `FlightOperationsService` | Public schedule refresh and retrieval | Matched |
| `ExternalIntegrationGateway` | External schedule update adapter | Matched |
| `DatabaseRepository` | SQLite `DatabaseRepository` and PostgreSQL repository | Matched with two implementations |

## View Match

| A3 View | Current Match |
|---|---|
| Logical view | Flight, Gate, Schedule, ReadinessManager, GroundsCrew, and GateUpdate domain classes exist |
| Process view | Assignment and notification callbacks use futures/thread pools; HTTP requests use FastAPI |
| Development view | The prototype has a monolithic `main.py`, `api.py`, tests, frontends, migration, and backup scripts; strict downward folder dependencies are not complete |
| Physical view | FastAPI runs locally, static UI bundles are served by FastAPI, SQLite is local, PostgreSQL runs in Docker; external schedule/passenger/notification services are not live external deployments |

## Gaps Requiring Change

1. Extract `GateAssignmentService`, `FlightOperationsService`, and
   `ExternalIntegrationGateway` so component names match the A3 design.
2. Split `main.py` into domain, application, repository, and presentation
   package folders while preserving behavior.
3. Replace callback-only notification delivery with a real notification
   delivery adapter.
4. Replace JWT prototype secret verification with managed identity or
   asymmetric JWT/OIDC verification.
5. Make the API use PostgreSQL deliberately when `GATE_POSTGRES_CONNECTION`
   is set, including acknowledgement/readiness tables.
6. Add scheduled backup execution and restore verification.

## Credentials and Ports

No database password or secret is stored in source or printed in documentation.
The local environment file is [.env.postgres](/C:/Users/Jason%20Monsen/OneDrive/Desktop/SoftwareProject/.env.postgres)
and is excluded from Git.

Local development values:

- API port: `8000`
- Passenger UI: `5173` in Vite development mode
- Flight Control UI: `5174`
- Grounds Crew UI: `5175`
- PostgreSQL port: `5432`
- PostgreSQL database: `gate_management`
- PostgreSQL application user: `gate_app`
- PostgreSQL password: read through `.env.postgres`; never paste it into source,
  chat, logs, or Git
