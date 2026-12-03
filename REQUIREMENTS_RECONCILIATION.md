# Requirements Reconciliation

Status: working draft; selected prototype interpretations are recorded below

This document describes intended requirements, not a claim that every
requirement is implemented. For the current runnable prototype and its
limitations, see [README.md](./README.md). In particular, delivery and
escalation use local in-app alerts, not external push services. Controlled
local browser timing checks measure FR-2, FR-3 and NFR-1 on the tested pages only; they do
not establish NFR-1 across all interfaces or guarantee deployment performance. A SQLite record
older than five years was reloaded in a test, but operational retention is not
verified. Gate assignments persist, but external schedule details are not
restored on restart. Flight Control confirms landing conditions when assigning
a gate; assignments are accepted from 30 minutes before the scheduled arrival
through arrival. Once the gate, crew, and landing confirmation are prepared,
selecting the flight and sending the assignment takes two actions; preparation
itself requires additional actions. See [Testing Report](./TESTING_REPORT.md)
for results.

## Purpose

Westlake Airport Gate Management is a communication and gate-assignment system for
Flight Control, Grounds Crew, and the Flight Deck. It publishes schedule and gate
information to passenger-facing UI systems and receives authoritative flight-time
and schedule data from an External Schedule System.

This document records prototype interpretations of differences between the SRS,
UML, and system-design materials.

## Scope Decisions

1. Flight Control owns gate assignment decisions.
2. The External Schedule System owns scheduled arrival and departure times.
3. The Gate Management System consumes schedule updates and maintains local flight
   and gate state.
4. Passenger UI Systems consume schedule and gate information from the Gate
   Management System.
5. Assignment 2 treats the Passenger UI System as external; this repository's
   passenger board is an external-system demonstration of FR-1. The External
   Schedule System is also represented as an external actor.
6. Grounds Crew can acknowledge incoming flights and signal departure readiness.
7. The system must preserve an audit record for gate assignments and status
   changes.

The External Schedule System is not required to be implemented by this prototype.
It will be represented by a stable integration boundary and a test double.

## Actors

| Actor | Responsibility |
|---|---|
| Flight Control Attendant | Reviews flight information and assigns gates |
| Grounds Crew Member | Receives assignments, acknowledges arrivals, and signs off readiness |
| Flight Deck | Receives readiness notifications |
| Passenger UI System | Displays terminal and gate information |
| External Schedule System | Supplies or updates authoritative flight schedules |

## Core Use Case

### UC-1: Notify Grounds Crew of an Incoming Flight

**Primary actor:** Flight Control Attendant

**Supporting actors:** Grounds Crew Member, External Schedule System

**Preconditions:**

- The flight exists in the local schedule.
- The flight is within the 30-minute preparation window.
- Flight Control has confirmed the landing conditions.
- A terminal and gate have been selected.
- The notification service and target crew are available.

**Main flow:**

1. Flight Control selects an incoming flight.
2. Flight Control requests the available gates for terminals 1 through 4.
3. The system shows only available, non-maintenance gates.
4. Flight Control selects a gate and submits the assignment.
5. The system validates that the flight exists and the gate is available.
6. The system records the assignment and changes the gate status to occupied.
7. The system sends a notification containing flight number, terminal, gate, and
   ETA to the assigned Grounds Crew.
8. Grounds Crew acknowledges the notification.
9. The system records the acknowledgment and makes the assignment visible to
   Flight Control and Passenger UI Systems.

**Alternative flows:**

- **A1, at step 3:** No gate is available. The system displays no assignment
  option and requires Flight Control to wait or select another terminal.
- **A2, at step 5:** The selected gate becomes occupied or enters maintenance
  before assignment. The system rejects the assignment and asks Flight Control
  to select another gate. For maintenance, it also records a Flight Deck in-app
  alert. The SRS says Flight Deck selects another location; Assignment 2 depicts
  Flight Control doing so. The selected prototype interpretation is a manual
  Flight Control retry.
- Grounds Crew can report a problem with its current assigned gate. The gate
  remains assigned but is marked under maintenance, and Flight Control and
  Flight Deck receive in-app alerts. Flight Control manually selects another
  gate; the reported gate stays unavailable until maintenance is resolved
  outside this prototype (there is no repair/reset UI).
- **A3, at step 7:** No crew-page receipt is recorded within three minutes.
  The system alerts Flight Control to use an alternative manual method.
  Page receipt records that the page displayed the notification, not that a
  person read it. A timely acknowledgement also counts as receipt evidence.

**Success postconditions:**

- The assignment is persisted.
- The gate is occupied for the assigned flight.
- Grounds Crew has received and acknowledged the flight, gate, terminal, and ETA.

**Failure postconditions:**

- No assignment is persisted when validation fails.
- A failed webhook delivery is returned immediately; a missing crew-page
  receipt generates a separate alert after three minutes.
- Flight Control has an explicit failed or pending status for manual follow-up.

## Reconciled User Stories

| ID | User story | Stakeholder | Acceptance criteria |
|---|---|---|---|
| US-1 | As a Passenger, I want to view my terminal and gate, so that I can get to the correct boarding location. | Passenger | An outgoing-flight row includes both terminal and gate; both values match the assigned flight. |
| US-2 | As Flight Control, I want to notify the assigned Grounds Crew of an incoming flight, so that they can prepare for deboarding. | Flight Control | Selecting an incoming flight and sending the notification requires no more than two actions; the payload includes flight number, terminal, gate, and ETA. |
| US-3 | As Grounds Crew, I want to acknowledge an incoming flight and signal readiness, so that Flight Control and the Flight Deck can proceed. | Grounds Crew | One acknowledgement action records receipt; one readiness action sends results to both recipients. |
| US-4 | As Flight Control, I want to assign only an available gate, so that gates are not double-booked. | Flight Control | The gate list contains only available gates; maintenance or occupied gates cannot be assigned. |

## Functional Requirements

| ID | Requirement | Source | Test |
|---|---|---|---|
| FR-1 | The system shall display a sortable table of incoming and outgoing flights with flight number, airline, origin/destination, scheduled time, terminal, and gate. | US-1 | Verify sorting, both flight directions, and all listed fields. |
| FR-2 | The prototype shall make an incoming-flight notification containing flight number, terminal, gate, and ETA visible to the crew page within five seconds of Flight Control submitting it. | US-2; UC-1 | Submit 100 notification requests and verify all appear within five seconds. |
| FR-3 | The system shall send Grounds Crew readiness notifications to the Flight Deck and Flight Control within five seconds. | US-3 | Test both recipients for 100 readiness events and verify all receive both notifications within five seconds. |
| FR-4 | The system shall allow Flight Control to assign an unoccupied gate from terminals 1 through 4 to an incoming flight. | US-4 | Verify maintenance and occupied gates are excluded and a valid assignment changes the gate status to occupied. |
| FR-5 | The system shall atomically persist a gate assignment and prevent the same gate from being assigned to two flights. | US-4 | Simulate concurrent assignments to one gate and verify exactly one succeeds. |
| FR-6 | The system shall accept schedule updates from the External Schedule System and refresh local flight times and gate data. | US-1; US-2 | Feed a test schedule update and verify the flight snapshot is updated only after the update is accepted. |
| FR-7 | Record a Flight Control alert when no timely crew-page receipt or acknowledgement is recorded within three minutes. | UC-1 | Verify timely and late page receipts, acknowledgement, and missing-receipt alerts separately. |

## Non-Functional Requirements

| ID | Requirement | Type | Verification |
|---|---|---|---|
| NFR-1 | The system shall deliver 90% of schedule updates across all interfaces within five seconds. | Product | Run 1,000 controlled schedule updates and verify at least 900 complete within five seconds. |
| NFR-2 | The development team shall conduct a 30-minute Scrum status meeting every Monday at 9:00 AM throughout the project's first lifecycle. | Organizational | Verify the meeting record, date, attendance, and duration for each applicable Monday. |
| NFR-3 | The system shall retain flight gate activity logs for at least five years. | External | Verify the retention policy and test that records remain queryable for a fixture older than five years. |

## NFR-2 Scrum Process

### Meeting schedule

- Cadence: every Monday throughout the project's first lifecycle
- Start time: 9:00 AM
- Duration: 30 minutes
- Purpose: review sprint progress, blockers, decisions, and the next work items

### Required evidence

For each meeting, retain a dated status record containing:

- Meeting date and start time
- Actual duration
- Attendee names
- Work completed since the prior meeting
- Current sprint goals and progress
- Active blockers
- Decisions and assigned follow-up actions

No supporting meeting records were found during the review. Historical meetings
cannot be verified without actual records.

## Integration Contract

### Inbound contract: External Schedule System

An external schedule update must provide:

- Flight number
- Airline
- Origin or destination
- Scheduled arrival and departure
- Terminal and gate, if already assigned
- Update timestamp

Schedule updates must be validated before replacing the local snapshot.

### Outbound contract: Passenger UI System

Passenger UI consumers may read:

- Flight number
- Airline
- Origin or destination
- Scheduled time
- Terminal
- Gate
- Flight status

The passenger UI does not assign gates or publish authoritative schedule changes.

### Internal notification contract

An incoming-flight notification must include:

- Notification ID
- Flight number
- Terminal
- Gate
- ETA
- Sent timestamp
- Recipient crew ID
- Delivery and acknowledgment state

## Reconciliation Rules

- `UC-1` replaces the inconsistent use-case label `US-GroundsCrew`.
- `US-2` is the incoming-flight notification user story.
- `US-3` is the Grounds Crew readiness and acknowledgment user story.
- `US-4` is the gate-selection and double-booking prevention story.
- FR-2: the SRS and Assignment 2 state 15 seconds; Assignment 3's traceability
  table states five seconds. The selected prototype target is five seconds.
- The repository's passenger board is an external-system demonstration. It
  displays each supplied flight record in both directions with the corresponding
  arrival or departure time; the feed does not identify separate flight legs.
- The original scope names a captain's nearby-airport signal and Flight
  Control's aircraft-left-gate signal without specifying their effects. The
  chosen prototype interpretation is a manual Flight Deck approach report
  that alerts Flight Control, and a confirmed Flight Control departure that
  releases the assigned gate and records the departure.
- The selected interpretation counts the two actions after gate, crew, and
  landing confirmation are prepared; the complete workflow needs more actions.
- Database-backed audit history is required for FR-5 and NFR-3.

## Traceability Summary

| Requirement | User story / use case | Component | Acceptance-test area |
|---|---|---|---|
| FR-1, FR-6 | US-1, US-2 | Flight Operations Service; External Integration Gateway | Schedule display and update tests |
| FR-2, FR-7 | US-2, UC-1 | Flight Operations Service; Notification Delivery Service | Notification delivery and timeout tests |
| FR-3 | US-3 | Grounds Crew UI; Readiness Manager | Readiness notification tests |
| FR-4, FR-5 | US-4, UC-1 | Gate Assignment Service; Database Repository | Gate availability and concurrency tests |
| NFR-1 | FR-6 | External Integration Gateway; Schedule cache | 1,000-update latency test |
| NFR-2 | Project process | Sprint record | Monday meeting records |
| NFR-3 | FR-5 | Database Repository | Retention and audit-log tests |
| UC-1 | US-2, US-3, US-4 | Gate Assignment Service; notification adapter; Database Repository | API, gate, acknowledgement, readiness, and persistence tests |

### Assignment 4: extended functional traceability

The first four rows carry forward the functional requirements and other columns
from the [Assignment 3 table](./Documentation/A3.pdf) (page 8), with a Code
column added. The SRS contains four numbered functional requirements; FR-5
through FR-7 below are additional reconciled requirements, not original SRS
requirements. Component and class names in the first four rows are the A3
design names, not necessarily the actual implementation names; see
[Architecture Verification](./ARCHITECTURE_VERIFICATION.md).

Code cells identify the prototype implementation and use **not yet** for
specific missing behavior. Timing is a target, not a guarantee: the local
measurements and their limits are recorded in the
[Testing Report](./TESTING_REPORT.md).

| Requirement | Use case | Classes | Component | Diagrams | Code |
|---|---|---|---|---|---|
| FR-1: Track flight information including flight number, airline, origin/destination, scheduled time, terminal, and gate; display sortable incoming and outgoing flights. | Flight Information | Flight, Gate, Schedule | FlightControlUI, FlightOperationsService, GateAssignmentService, DatabaseRepository | Class, sequence, activity | `api.py` → `get_schedule`; `flight_operations_service/service.py` → `FlightOperationsService.getPublicSchedule`; `flight_control_ui/passenger/src/main.ts` → `loadFlights`, `renderFlights`, `sortValue`. Separate flight-leg classification: **not yet**; the demo displays each record in both directions. |
| FR-2: Send an incoming-flight notification when indicated by Flight Control, including flight number, terminal, gate, and ETA, within five seconds. | Notifying Grounds Crew | Gate, GateUpdate, GroundsCrew | FlightControlUI, GateAssignmentService, FlightOperationsService | Use case, class, sequence, activity | `flight_control_ui/flight-control/src/main.ts` → `assignGate`; `api.py` → `assign_gate`, `get_notifications`; `gate_assignment_service/service.py` → `GateRegulator._assignFlight`; `flight_control_ui/grounds-crew/src/main.ts` → `loadNotifications`. External push to crew devices: **not yet**; the crew page polls for in-app notifications. |
| FR-3: Send notifications from Grounds Crew to Flight Deck and Flight Control within five seconds. | Notifying Flight Deck | ReadinessManager, GroundsCrew | FlightControlUI, FlightOperationsService | Use case, class, sequence, activity | `flight_control_ui/grounds-crew/src/main.ts` → readiness button click handler; `api.py` → `record_readiness`; `database_repository/repository.py` → `DatabaseRepository.saveGroundsCrewReadiness`; `flight_control_ui/flight-control/src/main.ts` and `flight_control_ui/flight-deck/index.html` → `loadAlerts`. External push: **not yet**; recipients use polling pages. |
| FR-4: Allow Flight Control to select an unoccupied gate from a dropdown filtering terminals 1–4 and assign it to an incoming flight. | Gate Selection | Gate, Schedule, GateUpdate | FlightControlUI, GateAssignmentService, FlightOperationsService, DatabaseRepository | Use case, class, sequence, activity | `flight_control_ui/flight-control/src/main.ts` → `loadGates`, `assignGate`; `api.py` → `get_available_gates`, `assign_gate`; `gate_assignment_service/service.py` → `GateAssignmentService.getAvailableGates`, `GateAssignmentService.assign`. |
| FR-5 (additional): Atomically persist an assignment and prevent a gate from being assigned to two flights. | Gate Selection | Gate, GateUpdate | GateAssignmentService, DatabaseRepository | Not in the original A3 table | `gate_assignment_service/service.py` → `GateRegulator._assignFlight`; `database_repository/repository.py` → `DatabaseRepository.saveAssignment`. |
| FR-6 (additional): Accept external schedule updates and refresh local flight times and gate data. | Flight Information | Flight, Schedule | FlightOperationsService, ExternalIntegrationGateway | Not in the original A3 table | `api.py` → `apply_schedule_update`; `external_integration_gateway/gateway.py` → `ExternalIntegrationGateway.applyScheduleUpdate`; `gate_assignment_service/service.py` → `GateRegulator.applyExternalScheduleUpdate`. Live external feed and restoration of external schedule details after restart: **not yet**. |
| FR-7 (additional): Alert Flight Control when no timely crew-page receipt or acknowledgement is recorded within three minutes. | Notifying Grounds Crew | GateUpdate | DatabaseRepository | Not in the original A3 table | `flight_control_ui/grounds-crew/src/main.ts` → `loadNotifications`; `api.py` → `record_notification_receipts`; `database_repository/repository.py` → `DatabaseRepository.recordOverdueNotifications`; `api.py` → `get_alerts`. Verification that a person actually read the message: **not yet**; page receipt is a technical proxy. |

A3 specifies five seconds for FR-2; the [SRS](./Documentation/SRS.pdf) specifies
15 seconds. The selected prototype target is five seconds. FR-3's UI reports
against a selected crew assignment; the legacy crew-only API remains available
for compatibility. The updated logical view in Architecture Verification also
shows the legacy methods retained alongside the original A2 class methods.

### Current implementation and test evidence

| Requirement | Code | Focused evidence / limitation |
|---|---|---|
| FR-1 | `api.py` schedule endpoint; `flight_control_ui/passenger/src/main.ts` | `tests/e2e/ui.spec.ts` tests direction, fields, time sorting and refresh; the demonstration uses the same flight records for both directions. |
| FR-2 | `gate_assignment_service/service.py` `GateRegulator._assignFlight`; `external_integration_gateway/gateway.py` `NotificationDeliveryAdapter`; `api.py` notifications endpoint | `tests/test_gate_management.py::test_fr2_incoming_notification_payload_contains_required_values`; `tests/e2e/timing.spec.ts` measures the local crew page against five seconds. |
| FR-3 | `api.py` readiness endpoint; repository readiness methods; Grounds Crew assignment selector | `tests/test_api.py::test_assignment_readiness_identifies_gate_and_rejects_stale_or_other_crew` verifies both persistent and in-memory paths; `tests/e2e/timing.spec.ts` measures assignment-linked alerts on both local recipient pages. |
| FR-4, FR-5 | `gate_assignment_service/service.py` assignment methods; `database_repository/repository.py` | `tests/test_api.py::test_maintenance_conflict_alerts_flight_deck_and_allows_retry`; `tests/test_gate_management.py::test_persistent_concurrent_assignments_across_regulators`. |
| FR-6 | `api.py` integration endpoint; `external_integration_gateway/gateway.py` `ExternalIntegrationGateway` | `tests/test_api.py::test_external_schedule_endpoint_accepts_valid_update`; no live schedule feed. |
| FR-7 / UC-1 failure | `database_repository/repository.py` `recordOverdueNotifications`; `api.py` receipt endpoint; Grounds Crew page | `tests/test_api.py::test_overdue_alert_distinguishes_receipt_from_acknowledgement`, `test_receipt_deadline_is_exact_to_the_microsecond`, and `test_page_receipts_are_crew_specific_and_persist_without_acknowledgement`; receipt is a page-level proxy, not proof of human reading. |
| NFR-1 | Schedule endpoint and browser boards | `tests/e2e/timing.spec.ts` measures two boards, not all interfaces or deployments. |
| NFR-2 | Team process | No meeting records found; not verified. |
| NFR-3 | `database_repository/repository.py` gate activity repository | `tests/test_gate_management.py::test_gate_activity_older_than_five_years_survives_database_recreation`; not five years of operational retention or recovery. |
| Original scope: approach and departure signals | `api.py` approach and departure endpoints; `gate_assignment_service/service.py` `GateRegulator.departFlight`; Flight Deck and Flight Control pages | `tests/test_api.py::test_flight_deck_approach_alert_reaches_flight_control_and_persists`, `test_departure_releases_gate_and_preserves_history`, and the manual-signals workflow in `tests/e2e/ui.spec.ts`. Both signals are manual; no real aircraft feed is connected. |
