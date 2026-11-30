# Architecture Verification

## Sources Compared

- Assignment 2 UML class/component and traceability diagrams
- Assignment 3 architecture decisions and four views
- Current Python implementation and FastAPI UI routes

## Overall Result

The prototype has folders named for the A3 backend components and
`flight_control_ui/flight-control` for Flight Control. A shared `common/` folder
holds types used across components. `main.py` and `gate_management/` retain
compatibility imports. Folder names largely follow the A3 package labels, but
the diagram labels the repository `DatabaseRepository` while the folder is
`database_repository`. Dependency directions also differ from the diagram.

The original A2 diagram assigns `signalReadiness` and `acknowledgeArrival` to
`GroundsCrew`, and the readiness-recording/notification methods to
`ReadinessManager`. Both classes expose those methods; older entry points remain
available for compatibility. The original A2 PDF has not been modified.

## Pattern Match

| A3 Pattern | Current Result | Verification |
|---|---|---|
| Client-server | Matched | TypeScript browser apps and Passenger/Flight Control/Grounds Crew clients call FastAPI |
| REST API communication | Matched | Read and mutation endpoints are defined in `api.py` |
| Repository | Matched | SQLite `DatabaseRepository` isolates persistence |
| Layered architecture | Partial | Components have separate folders, but the regulator coordinates domain and repository behavior rather than enforcing strict layers |
| MVC | Partial | FastAPI routes act as presentation/controller behavior; no formal MVC framework/client-state separation |
| External integration boundary | Partial | `ExternalIntegrationGateway` accepts schedule updates; there is no live external schedule feed |

## Component Match

| A3 Component | Current Equivalent | Status |
|---|---|---|
| `FlightControlUI` | `flight_control_ui/flight-control/` | Matched at UI level |
| `GateAssignmentService` | `gate_assignment_service/` | Matched at component level |
| `FlightOperationsService` | `flight_operations_service/` | Matched at component level |
| `ExternalIntegrationGateway` | `external_integration_gateway/` | Matched at component level |
| `DatabaseRepository` | `database_repository/` | Matched at component level |

## View Match

| A3 View | Current Match |
|---|---|
| Logical view | Flight, Gate, Schedule, ReadinessManager, GroundsCrew, and GateUpdate domain classes exist |
| Process view | Assignment and notification callbacks use futures/thread pools; HTTP requests use FastAPI |
| Development view | Folder names largely follow the A3 package labels; `flight_control_ui/` contains all frontend apps, the repository folder uses `database_repository`, `common/` contains shared types, and `api.py` wires components together. Flight Operations and the external gateway depend on the gate regulator rather than following all A3 dependency arrows. |
| Physical view | FastAPI serves the local UI bundles and Flight Deck page; SQLite is local; external schedule and notification services are not live deployments |

## Updated Views for the Prototype

These views describe the implemented changes to the earlier A2/A3 design:
SQLite is local, the regulator coordinates services, and compatibility methods
remain in addition to the A2 class methods.

```mermaid
classDiagram
  namespace GateAssignmentService {
    class Gate {
      +assignFlight()
      +postStatus()
    }
    class GateUpdate {
      +createUpdate()
      +getUpdateDetails()
    }
  }
  namespace FlightOperationsService {
    class Flight {
      +getSchedule()
      +postStatus()
    }
    class Schedule {
      +refreshSchedule()
    }
    class ReadinessManager {
      +signalReadiness()
      +acknowledgeArrival()
      +recordGroundCrewReadiness()
      +recordFlightDeckReadiness()
      +signalDepartureReady()
    }
    class GroundsCrew {
      +signalReadiness()
      +acknowledgeArrival()
      +recordGroundCrewReadiness()
      +recordFlightDeckReadiness()
      +signalDepartureReady()
    }
  }
  Gate "1" --> "0..1" Flight
  GateUpdate "*" --> "1" Gate
  GateUpdate "*" --> "1" Flight
  Schedule "1" --> "*" Flight
  GroundsCrew --> ReadinessManager
```

The process view follows the same core assignment use case:

```mermaid
sequenceDiagram
  actor Control as Flight Control
  participant UI as FlightControlUI
  participant API as FastAPI
  participant Gate as GateAssignmentService
  participant DB as DatabaseRepository
  participant Crew as Grounds Crew page
  Control->>UI: Select flight and available gate; assign
  UI->>API: POST gate assignment
  API->>Gate: Validate and assign
  alt Gate available
    Gate->>DB: Save assignment and notification
    API-->>UI: Assignment accepted
    Crew->>API: Retrieve notification
    Crew->>API: Acknowledge notification
    API->>DB: Save acknowledgement
  else Gate in maintenance
    API->>DB: Save Flight Deck alert
    API-->>UI: Gate unavailable; select another gate
  end
```

```mermaid
flowchart TD
  UI["flight_control_ui/flight-control: FlightControlUI"] --> API["api.py: FastAPI"]
  API --> Gate["gate_assignment_service"]
  API --> Flight["flight_operations_service"]
  API --> External["external_integration_gateway"]
  Gate --> DB["database_repository"]
  Gate --> FlightModels["flight_operations_service/models.py"]
  Flight --> Gate
  External --> Gate
  DB --> GateModels["gate_assignment_service/models.py"]
  Gate --> Shared["common/"]
  Flight --> Shared
  DB --> Shared
```

The original A3 physical diagram depicts a separate database server and HTTPS;
the README starts a local SQLite file and loopback HTTP for the prototype.
The original PDFs remain historical documents, not updated deliverables.

## Potential Further Work

These are production or architecture improvements, not established requirements
for the current core prototype:

1. Integrate and operate real external schedule and notification services.
   The existing webhook adapter and in-app alerts are prototype mechanisms.
2. Integrate a managed identity provider and add authenticated UI workflows.
   RS256 verification and OIDC token-exchange endpoints already exist.
3. Establish SQLite backups and verify recovery for an actual deployment.
4. Verify production timing and retention requirements end to end.

## Credentials and Ports

No database password or secret is stored in source or printed in documentation.
Legacy database configuration files remain excluded from Git.

Local development values:

- API port: `8000`
- Passenger UI: `5173` in Vite development mode
- Flight Control UI: `5174`
- Grounds Crew UI: `5175`
