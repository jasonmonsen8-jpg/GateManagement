# Requirements Reconciliation

Status: reconciled draft

## Purpose

Westlake Airport Gate Management is a communication and gate-assignment system for
Flight Control, Grounds Crew, and the Flight Deck. It publishes schedule and gate
information to passenger-facing UI systems and receives authoritative flight-time
and schedule data from an External Schedule System.

This document resolves the scope differences found in the existing SRS, UML, and
system-design materials.

## Scope Decisions

1. Flight Control owns gate assignment decisions.
2. The External Schedule System owns scheduled arrival and departure times.
3. The Gate Management System consumes schedule updates and maintains local flight
   and gate state.
4. Passenger UI Systems consume schedule and gate information from the Gate
   Management System.
5. The Passenger UI Systems and External Schedule System are external actors, not
   internal components owned by this project.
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
  to select another gate.
- **A3, at step 7:** Grounds Crew does not acknowledge within three minutes.
  The system records a notification-failure event and signals Flight Control to
  use an alternative manual method.

**Success postconditions:**

- The assignment is persisted.
- The gate is occupied for the assigned flight.
- Grounds Crew has received and acknowledged the flight, gate, terminal, and ETA.

**Failure postconditions:**

- No assignment is persisted when validation fails.
- The notification-failure event is logged when delivery or acknowledgment
  expires.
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
| FR-1 | The system shall display incoming and outgoing flights with flight number, airline, origin/destination, scheduled time, terminal, and gate. | US-1 | Test the returned flight-table data and verify all six fields are present. |
| FR-2 | The system shall send an incoming-flight notification containing flight number, terminal, gate, and ETA within 15 seconds of Flight Control submitting it. | US-2; UC-1 | Submit 100 notification requests and verify at least 95 arrive within 15 seconds. |
| FR-3 | The system shall send Grounds Crew readiness notifications to the Flight Deck and Flight Control within five seconds. | US-3 | Test both recipients for 100 readiness events and verify at least 95 receive both notifications within five seconds. |
| FR-4 | The system shall allow Flight Control to assign an unoccupied gate from terminals 1 through 4 to an incoming flight. | US-4 | Verify maintenance and occupied gates are excluded and a valid assignment changes the gate status to occupied. |
| FR-5 | The system shall atomically persist a gate assignment and prevent the same gate from being assigned to two flights. | US-4 | Simulate concurrent assignments to one gate and verify exactly one succeeds. |
| FR-6 | The system shall accept schedule updates from the External Schedule System and refresh local flight times and gate data. | US-1; US-2 | Feed a test schedule update and verify the flight snapshot is updated only after the update is accepted. |
| FR-7 | The system shall record a notification-failure event when Grounds Crew does not acknowledge an incoming-flight notification within three minutes. | UC-1 | Send a notification with no acknowledgment and verify the failure event and Flight Control alert are created. |

## Non-Functional Requirements

| ID | Requirement | Type | Verification |
|---|---|---|---|
| NFR-1 | The system shall deliver 90% of schedule updates across all interfaces within five seconds. | Product | Run 1,000 controlled schedule updates and verify at least 900 complete within five seconds. |
| NFR-2 | The development team shall conduct a 30-minute Scrum status meeting every Monday at 9:00 AM throughout the project lifecycle. | Organizational | Verify the meeting record, date, attendance, and duration for each Monday. |
| NFR-3 | The system shall retain flight gate activity logs for at least five years. | External | Verify the retention policy and test that records remain queryable for a fixture older than five years. |

## NFR-2 Scrum Process

### Meeting schedule

- Cadence: every Monday throughout the project lifecycle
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

NFR-2 is satisfied only when the record proves that a 30-minute meeting occurred
on the applicable Monday at 9:00 AM. Holiday or schedule exceptions must be
documented with the rescheduled date and reason.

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
- `FR-2` supersedes the earlier 15-second notification language and 90-second
  interpretation if they differ.
- Passenger UI Systems and External Schedule Systems remain external actors.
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
| UC-1 | US-2, US-3, US-4 | Gate Assignment Service; Notification Queue; Database Repository | API, gate, acknowledgement, readiness, and persistence tests |
