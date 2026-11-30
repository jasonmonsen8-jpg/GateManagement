from __future__ import annotations

from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
from time import perf_counter

import pytest

from main import (
	AssignmentResult,
	DatabaseRepository,
	ExternalScheduleUpdate,
	Flight,
	FlightStatus,
	ExternalIntegrationGateway,
	Gate,
	GateRegulator,
	GateStatus,
	GroundsCrew,
	NotificationDeliveryAdapter,
	GateAssignmentService,
	FlightOperationsService,
	ReadinessManager,
	UpdateStatus,
)


def utc_now() -> datetime:
	return datetime.now(timezone.utc)


def test_architecture_package_exports_named_components() -> None:
	from gate_management.application import GateAssignmentService
	from gate_management.domain import Flight, Gate
	from gate_management.repositories import DatabaseRepository

	assert GateAssignmentService is not None
	assert Flight is not None
	assert Gate is not None
	assert DatabaseRepository is not None


def make_flight(flight_number: str = "WL101") -> Flight:
	now = utc_now()
	return Flight(
		flightNumber=flight_number,
		origin="SLC",
		scheduledArrival=now + timedelta(minutes=30),
		scheduledDeparture=now + timedelta(hours=2),
		airline="WL",
		destination="DEN",
	)


def make_gate(
	gate_number: str = "A1",
	status: GateStatus = GateStatus.AVAILABLE,
	terminal: str = "1",
) -> Gate:
	return Gate(
		gateNumber=gate_number,
		gateStatus=status,
		gateTerminal=terminal,
	)


def test_fr4_available_gate_assignment_updates_flight_and_gate() -> None:
	flight = make_flight()
	gate = make_gate()
	notifications = []
	regulator = GateRegulator(
		gates=[gate],
		flights=[flight],
		notifyGroundsCrew=lambda update: notifications.append(update) or True,
	)

	result = regulator.assignFlight(
		flight.flightNumber,
		gate.gateNumber,
		utc_now(),
	)

	assert result is AssignmentResult.ACCEPTED
	assert gate.gateStatus is GateStatus.OCCUPIED
	assert gate.currentFlight == flight.flightNumber
	assert flight.assignedGateId == gate.gateNumber
	assert flight.status is FlightStatus.GATE_ASSIGNED
	assert len(notifications) == 1


@pytest.mark.parametrize(
	"offset, expected",
	[
		(timedelta(minutes=-30, microseconds=-1), AssignmentResult.OUTSIDE_ARRIVAL_WINDOW),
		(timedelta(minutes=-30), AssignmentResult.ACCEPTED),
		(timedelta(), AssignmentResult.ACCEPTED),
		(timedelta(microseconds=1), AssignmentResult.OUTSIDE_ARRIVAL_WINDOW),
	],
)
def test_assignment_arrival_window_boundaries(offset: timedelta, expected: AssignmentResult) -> None:
	flight = make_flight()
	gate = make_gate()
	regulator = GateRegulator(gates=[gate], flights=[flight])
	result = regulator.assignFlight(
		flight.flightNumber, gate.gateNumber, flight.scheduledArrival + offset
	)
	assert result is expected
	assert (gate.gateStatus is GateStatus.OCCUPIED) == (expected is AssignmentResult.ACCEPTED)


def test_fr2_incoming_notification_payload_contains_required_values() -> None:
	flight = make_flight()
	gate = make_gate(gate_number="A1", terminal="1")
	notifications = []
	regulator = GateRegulator(
		gates=[gate],
		flights=[flight],
		notifyGroundsCrew=lambda update: notifications.append(update) or True,
	)

	regulator.assignFlight(flight.flightNumber, gate.gateNumber, utc_now(), crewId=7)

	payload = notifications[0].getNotificationPayload()
	assert payload["flightNumber"] == flight.flightNumber
	assert payload["terminal"] == gate.gateTerminal
	assert payload["gate"] == gate.gateNumber
	assert payload["eta"] == flight.scheduledArrival
	assert payload["recipientCrewId"] == 7
	assert payload["notificationId"] == notifications[0].updateId
	assert payload["sentAt"] == notifications[0].timestamp
	assert payload["status"] == "Succeeded"
	assert payload["acknowledged"] is False


def test_fr2_incoming_notification_delivered_within_five_seconds() -> None:
	flight = make_flight()
	gate = make_gate()
	deliveries = []

	def deliver(update: object) -> bool:
		delivered_at = update.timestamp + timedelta(seconds=4)
		deliveries.append(delivered_at)
		update.deliveredAt = delivered_at
		return True

	regulator = GateRegulator(
		gates=[gate],
		flights=[flight],
		notifyGroundsCrew=deliver,
	)

	result = regulator.assignFlight(
		flight.flightNumber,
		gate.gateNumber,
		utc_now(),
	)

	assert result is AssignmentResult.ACCEPTED
	update = regulator.gateUpdates[0]
	assert update.deliveredAt - update.timestamp <= timedelta(seconds=5)


def test_fr2_incoming_notification_over_five_seconds_is_failed() -> None:
	flight = make_flight()
	gate = make_gate()

	def deliver(update: object) -> bool:
		delivered_at = update.timestamp + timedelta(seconds=6)
		update.deliveredAt = delivered_at
		return True

	regulator = GateRegulator(
		gates=[gate],
		flights=[flight],
		notifyGroundsCrew=deliver,
	)

	result = regulator.assignFlight(
		flight.flightNumber,
		gate.gateNumber,
		utc_now(),
	)

	assert result is AssignmentResult.NOTIFICATION_FAILED
	update = regulator.gateUpdates[0]
	assert update.deliveredAt - update.timestamp > timedelta(seconds=5)


@pytest.mark.parametrize(
	"gate_status",
	[GateStatus.MAINTENANCE, GateStatus.OCCUPIED],
)
def test_fr4_unavailable_gate_is_rejected(gate_status: GateStatus) -> None:
	flight = make_flight()
	gate = make_gate(status=gate_status)
	notifications = []
	regulator = GateRegulator(
		gates=[gate],
		flights=[flight],
		notifyGroundsCrew=lambda update: notifications.append(update) or True,
	)

	result = regulator.assignFlight(
		flight.flightNumber,
		gate.gateNumber,
		utc_now(),
	)

	assert result is AssignmentResult.FAILED
	assert notifications == []
	assert flight.assignedGateId is None


def test_fr5_concurrent_assignments_allow_exactly_one_success() -> None:
	flight_one = make_flight("WL101")
	flight_two = make_flight("WL202")
	gate = make_gate()
	regulator = GateRegulator(
		gates=[gate],
		flights=[flight_one, flight_two],
	)
	now = utc_now()

	with ThreadPoolExecutor(max_workers=2) as executor:
		results = list(
			executor.map(
				lambda flight_id: regulator.assignFlight(
					flight_id,
					gate.gateNumber,
					now,
				),
				[flight_one.flightNumber, flight_two.flightNumber],
			)
		)

	assert sum(result is AssignmentResult.ACCEPTED for result in results) == 1
	assert gate.gateStatus is GateStatus.OCCUPIED


def test_persistent_concurrent_assignments_across_regulators(tmp_path) -> None:
	path = tmp_path / "concurrent.sqlite3"
	regulators = [
		GateRegulator(
			gates=[make_gate()],
			flights=[make_flight(flight_id)],
			repository=DatabaseRepository(path),
		)
		for flight_id in ("WL101", "WL202")
	]
	with ThreadPoolExecutor(max_workers=2) as executor:
		results = list(executor.map(
			lambda item: item[1].assignFlight(
				("WL101", "WL202")[item[0]], "A1", utc_now()
			),
			enumerate(regulators),
		))
	assert results.count(AssignmentResult.ACCEPTED) == 1
	assert results.count(AssignmentResult.FAILED) == 1
	assert len(DatabaseRepository(path).getAssignments()) == 1


def test_concurrent_departure_and_reassignment_preserve_gate_state(tmp_path) -> None:
	from threading import Barrier

	path = tmp_path / "departure-race.sqlite3"
	regulators = [
		GateRegulator(
			gates=[make_gate("A1"), make_gate("B2", terminal="2")],
			flights=[make_flight()],
			repository=DatabaseRepository(path),
		)
		for _ in range(2)
	]
	assert regulators[0].assignFlight("WL101", "A1", utc_now()) is AssignmentResult.ACCEPTED
	barrier = Barrier(2)

	def depart():
		barrier.wait()
		return regulators[0].departFlight("WL101", "A1", utc_now())

	def reassign():
		barrier.wait()
		return regulators[1].assignFlight("WL101", "B2", utc_now())

	with ThreadPoolExecutor(max_workers=2) as executor:
		departure = executor.submit(depart)
		assignment = executor.submit(reassign)
		departed, assigned = departure.result(), assignment.result()

	repository = DatabaseRepository(path)
	if departed:
		assert assigned is not AssignmentResult.ACCEPTED
		assert repository.getAssignments() == ()
		assert repository.getDepartedFlights() == ("WL101",)
	else:
		assert assigned is AssignmentResult.ACCEPTED
		assert repository.getAssignments() == (("B2", "WL101", "2"),)
		assert repository.getDepartedFlights() == ()


def test_assignment_storage_error_does_not_change_flight_or_gate(tmp_path, monkeypatch) -> None:
	repository = DatabaseRepository(tmp_path / "failure.sqlite3")
	flight = make_flight()
	gate = make_gate()
	regulator = GateRegulator(gates=[gate], flights=[flight], repository=repository)

	def fail(_update):
		raise RuntimeError("storage unavailable")

	monkeypatch.setattr(repository, "saveAssignment", fail)
	with pytest.raises(RuntimeError, match="storage unavailable"):
		regulator.assignFlight(flight.flightNumber, gate.gateNumber, utc_now())
	assert flight.status is FlightStatus.SCHEDULED
	assert flight.assignedGateId is None
	assert gate.gateStatus is GateStatus.AVAILABLE


def test_fr1_public_schedule_contains_terminal_and_gate_after_assignment() -> None:
	flight = make_flight()
	gate = make_gate(gate_number="A1", terminal="1")
	regulator = GateRegulator(gates=[gate], flights=[flight])

	regulator.assignFlight(flight.flightNumber, gate.gateNumber, utc_now())
	regulator.schedule.refreshSchedule()

	schedule = regulator.getPublicSchedule()
	assert len(schedule) == 1
	assert schedule[0].flightNumber == flight.flightNumber
	assert schedule[0].airline == "WL"
	assert schedule[0].origin == "SLC"
	assert schedule[0].destination == "DEN"
	assert schedule[0].scheduledArrival == flight.scheduledArrival
	assert schedule[0].scheduledDeparture == flight.scheduledDeparture
	assert schedule[0].terminal == "1"
	assert schedule[0].gateId == gate.gateNumber


def test_us3_grounds_crew_can_acknowledge_arrival() -> None:
	readiness = ReadinessManager(
		activeReadinessChecklists="deboarding complete",
		lastSignOffTime=None,
		groundCrewId="crew-1",
	)
	crew = GroundsCrew(
		crewId=1,
		assignedTerminal="1",
		readinessManager=readiness,
	)

	assert crew.acknowledgeArrival()
	assert crew.readinessManager._arrivalAcknowledged


def test_fr3_readiness_signal_reaches_flight_deck_and_flight_control() -> None:
	recipients = []
	readiness = ReadinessManager(
		activeReadinessChecklists="deboarding complete",
		lastSignOffTime=None,
		groundCrewId="crew-1",
	)
	crew = GroundsCrew(
		crewId=7,
		assignedTerminal="2",
		readinessManager=readiness,
		notifyFlightDeck=lambda message: recipients.append(("flight_deck", message)) or True,
		notifyFlightControl=lambda message: recipients.append(("flight_control", message)) or True,
	)

	assert crew.signalReadiness()
	readiness.recordFlightDeckReadiness()

	assert readiness.signalDepartureReady(
		crew.crewId, crew.notifyFlightDeck, crew.notifyFlightControl,
	)
	assert {recipient for recipient, _message in recipients} == {
		"flight_deck",
		"flight_control",
	}


def test_fr3_readiness_fails_when_one_recipient_rejects_it() -> None:
	readiness = ReadinessManager(
		activeReadinessChecklists="deboarding complete",
		lastSignOffTime=None,
		groundCrewId="crew-1",
	)
	crew = GroundsCrew(
		crewId=7,
		assignedTerminal="2",
		readinessManager=readiness,
		notifyFlightDeck=lambda _message: True,
		notifyFlightControl=lambda _message: False,
	)

	crew.recordGroundCrewReadiness()
	crew.recordFlightDeckReadiness()

	assert not crew.signalDepartureReady()


def test_fr3_one_hundred_readiness_events_meet_five_second_threshold() -> None:
	completed_within_limit = 0

	for event_index in range(100):
		readiness = ReadinessManager(
			activeReadinessChecklists=f"checklist-{event_index}",
			lastSignOffTime=None,
			groundCrewId=f"crew-{event_index}",
		)
		deliveries = []
		crew = GroundsCrew(
			crewId=event_index,
			assignedTerminal="1",
			readinessManager=readiness,
			notifyFlightDeck=lambda message: deliveries.append(("flight_deck", message)) or True,
			notifyFlightControl=lambda message: deliveries.append(("flight_control", message)) or True,
		)

		crew.recordGroundCrewReadiness()
		crew.recordFlightDeckReadiness()
		started = perf_counter()
		succeeded = crew.signalDepartureReady()
		elapsed = perf_counter() - started

		if succeeded and elapsed <= 5.0:
			recipients = {recipient for recipient, _message in deliveries}
			if recipients == {"flight_deck", "flight_control"}:
				completed_within_limit += 1

	assert completed_within_limit >= 95


def test_fr7_unacknowledged_notification_creates_failure_and_alerts_control() -> None:
	alerts = []
	readiness = ReadinessManager(
		activeReadinessChecklists="deboarding complete",
		lastSignOffTime=None,
		groundCrewId="crew-1",
	)
	crew = GroundsCrew(
		crewId=7,
		assignedTerminal="2",
		readinessManager=readiness,
		notifyFlightControl=lambda message: alerts.append(message) or True,
	)
	sent_at = utc_now()
	checked_at = sent_at + timedelta(minutes=3)

	failure = crew.checkIncomingNotificationAcknowledgment(
		notificationId="notification-123",
		sentAt=sent_at,
		checkedAt=checked_at,
	)

	assert failure is not None
	assert failure.notificationId == "notification-123"
	assert failure.reason == "Notification not acknowledged within 3 minutes"
	assert len(alerts) == 1


def test_fr7_acknowledged_notification_does_not_create_failure() -> None:
	readiness = ReadinessManager(
		activeReadinessChecklists="deboarding complete",
		lastSignOffTime=None,
		groundCrewId="crew-1",
	)
	readiness.acknowledgeArrival()
	crew = GroundsCrew(
		crewId=7,
		assignedTerminal="2",
		readinessManager=readiness,
	)
	sent_at = utc_now()

	failure = crew.checkIncomingNotificationAcknowledgment(
		notificationId="notification-123",
		sentAt=sent_at,
		checkedAt=sent_at + timedelta(minutes=3),
	)

	assert failure is None


def test_fr7_notification_is_not_failed_before_three_minutes() -> None:
	readiness = ReadinessManager(
		activeReadinessChecklists="deboarding complete",
		lastSignOffTime=None,
		groundCrewId="crew-1",
	)
	crew = GroundsCrew(
		crewId=7,
		assignedTerminal="2",
		readinessManager=readiness,
	)
	sent_at = utc_now()

	failure = crew.checkIncomingNotificationAcknowledgment(
		notificationId="notification-123",
		sentAt=sent_at,
		checkedAt=sent_at + timedelta(minutes=2, seconds=59),
	)

	assert failure is None


def test_fr6_valid_external_schedule_update_refreshes_local_snapshot() -> None:
	flight = make_flight()
	gate = make_gate()
	regulator = GateRegulator(gates=[gate], flights=[flight])
	updated_arrival = utc_now() + timedelta(minutes=45)
	updated_departure = updated_arrival + timedelta(hours=2)
	update = ExternalScheduleUpdate(
		flightNumber=flight.flightNumber,
		airline="WL",
		origin="SLC",
		destination="DEN",
		scheduledArrival=updated_arrival,
		scheduledDeparture=updated_departure,
		terminal="1",
		gateId=gate.gateNumber,
		updateTimestamp=utc_now(),
	)

	assert regulator.applyExternalScheduleUpdate(update)

	schedule = regulator.getPublicSchedule()
	assert len(schedule) == 1
	assert schedule[0].scheduledArrival == updated_arrival
	assert schedule[0].scheduledDeparture == updated_departure
	assert schedule[0].gateId == gate.gateNumber


def test_fr6_invalid_external_schedule_update_does_not_change_local_state() -> None:
	flight = make_flight()
	regulator = GateRegulator(gates=[make_gate()], flights=[flight])
	regulator.schedule.refreshSchedule()
	original_arrival = flight.scheduledArrival
	original_departure = flight.scheduledDeparture
	update = ExternalScheduleUpdate(
		flightNumber=flight.flightNumber,
		airline="WL",
		origin="SLC",
		destination="DEN",
		scheduledArrival=utc_now() + timedelta(hours=2),
		scheduledDeparture=utc_now() + timedelta(hours=1),
		terminal="1",
		gateId="A1",
		updateTimestamp=utc_now(),
	)

	assert not regulator.applyExternalScheduleUpdate(update)

	schedule = regulator.getPublicSchedule()
	assert schedule[0].scheduledArrival == original_arrival
	assert schedule[0].scheduledDeparture == original_departure


def test_fr6_stale_external_schedule_update_is_rejected() -> None:
	flight = make_flight()
	regulator = GateRegulator(gates=[make_gate()], flights=[flight])
	regulator.schedule.refreshSchedule()
	original_arrival = flight.scheduledArrival
	update_timestamp = utc_now()

	accepted = ExternalScheduleUpdate(
		flightNumber=flight.flightNumber,
		airline="WL",
		origin="SLC",
		destination="DEN",
		scheduledArrival=utc_now() + timedelta(minutes=40),
		scheduledDeparture=utc_now() + timedelta(hours=2),
		terminal="1",
		gateId="A1",
		updateTimestamp=update_timestamp,
	)
	assert regulator.applyExternalScheduleUpdate(accepted)

	stale = ExternalScheduleUpdate(
		flightNumber=flight.flightNumber,
		airline="WL",
		origin="SLC",
		destination="DEN",
		scheduledArrival=utc_now() + timedelta(minutes=20),
		scheduledDeparture=utc_now() + timedelta(hours=1),
		terminal="1",
		gateId="A1",
		updateTimestamp=update_timestamp - timedelta(seconds=1),
	)
	assert not regulator.applyExternalScheduleUpdate(stale)

	assert regulator.getPublicSchedule()[0].scheduledArrival != original_arrival


def test_nfr1_schedule_updates_finish_within_five_seconds_in_90_percent() -> None:
	flight = make_flight()
	gate = make_gate()
	regulator = GateRegulator(gates=[gate], flights=[flight])
	regulator.schedule.refreshSchedule()
	start_timestamp = utc_now()
	completion_times = []

	for index in range(1000):
		arrival = utc_now() + timedelta(minutes=30 + index)
		update = ExternalScheduleUpdate(
			flightNumber=flight.flightNumber,
			airline="WL",
			origin="SLC",
			destination="DEN",
			scheduledArrival=arrival,
			scheduledDeparture=arrival + timedelta(hours=2),
			terminal="1",
			gateId=gate.gateNumber,
			updateTimestamp=start_timestamp + timedelta(microseconds=index + 1),
		)
		started = perf_counter()
		assert regulator.applyExternalScheduleUpdate(update)
		completion_times.append(perf_counter() - started)

	within_limit = sum(elapsed < 5.0 for elapsed in completion_times)
	assert within_limit >= 900


def test_nfr3_gate_activity_record_is_retained_for_five_years() -> None:
	flight = make_flight()
	gate = make_gate()
	regulator = GateRegulator(gates=[gate], flights=[flight])
	regulator.assignFlight(flight.flightNumber, gate.gateNumber, utc_now())
	record = regulator.gateUpdates[0]
	record.timestamp = utc_now().replace(year=utc_now().year - 5)
	as_of = utc_now()

	assert regulator.isGateActivityRetained(record, as_of)
	assert record in regulator.getRetainedGateActivity(as_of)


def test_nfr3_gate_activity_record_remains_retained_before_deletion_window() -> None:
	flight = make_flight()
	gate = make_gate()
	regulator = GateRegulator(gates=[gate], flights=[flight])
	regulator.assignFlight(flight.flightNumber, gate.gateNumber, utc_now())
	record = regulator.gateUpdates[0]
	record.timestamp = utc_now().replace(year=utc_now().year - 4)
	as_of = utc_now()

	assert regulator.isGateActivityRetained(record, as_of)
	assert record in regulator.getRetainedGateActivity(as_of)


def test_gate_activity_older_than_five_years_survives_database_recreation(tmp_path) -> None:
	from main import GateUpdate

	path = tmp_path / "retention.sqlite3"
	record = GateUpdate.createUpdate("WL101", "A1", "1")
	record.timestamp = utc_now() - timedelta(days=6 * 366)
	assert DatabaseRepository(path).saveGateUpdate(record)

	reloaded = GateRegulator(gates=[], flights=[], repository=DatabaseRepository(path))
	assert reloaded.isGateActivityRetained(record, utc_now())
	assert reloaded.getRetainedGateActivity(utc_now())[0].updateId == record.updateId


def test_existing_sqlite_gate_updates_are_preserved_when_adding_crew_id(tmp_path) -> None:
	import sqlite3
	from main import GateUpdate

	path = tmp_path / "legacy.sqlite3"
	now = utc_now()
	with sqlite3.connect(path) as connection:
		connection.execute("""
			CREATE TABLE gate_updates (
				update_id TEXT PRIMARY KEY, previous_gate_id TEXT NOT NULL,
				timestamp TEXT NOT NULL, update_type TEXT NOT NULL, status TEXT NOT NULL,
				flight_id TEXT NOT NULL, gate_id TEXT NOT NULL, terminal TEXT NOT NULL,
				eta TEXT, delivered_at TEXT
			)
		""")
		connection.execute(
			"INSERT INTO gate_updates VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
			("legacy", "", now.isoformat(), "Assignment", "Succeeded", "WL101", "A1", "1", None, None),
		)
	repository = DatabaseRepository(path)
	legacy = repository.getGateUpdates()[0]
	assert legacy.updateId == "legacy"
	assert legacy.crewId is None
	new = GateUpdate.createUpdate("WL202", "B2", "2", crewId=7)
	assert repository.saveGateUpdate(new)
	assert DatabaseRepository(path).getGateUpdates()[-1].crewId == 7


def test_unknown_flight_assignment_is_rejected() -> None:
	flight = make_flight()
	gate = make_gate()
	regulator = GateRegulator(gates=[gate], flights=[flight])

	assert regulator.assignFlight("UNKNOWN", gate.gateNumber, utc_now()) is AssignmentResult.FAILED


def test_unknown_gate_assignment_is_rejected() -> None:
	flight = make_flight()
	gate = make_gate()
	regulator = GateRegulator(gates=[gate], flights=[flight])

	assert regulator.assignFlight(flight.flightNumber, "UNKNOWN", utc_now()) is AssignmentResult.FAILED


def test_gate_without_regulator_is_rejected() -> None:
	gate = make_gate()

	assert gate.assignFlight("WL101", gate.gateNumber, utc_now()) is AssignmentResult.FAILED


def test_maintenance_gate_can_be_replaced_by_available_alternate() -> None:
	flight = make_flight()
	maintenance_gate = make_gate("A1", GateStatus.MAINTENANCE, "1")
	alternate_gate = make_gate("B2", GateStatus.AVAILABLE, "2")
	regulator = GateRegulator(
		gates=[maintenance_gate, alternate_gate],
		flights=[flight],
		selectAlternateGate=lambda _flight_id, candidates: next(
			candidate.gateNumber
			for candidate in candidates
			if candidate.gateNumber == "B2"
		),
	)

	result = regulator.assignFlight(
		flight.flightNumber,
		maintenance_gate.gateNumber,
		utc_now(),
	)

	assert result is AssignmentResult.ACCEPTED
	assert flight.assignedGateId == "B2"
	assert alternate_gate.gateStatus is GateStatus.OCCUPIED


def test_no_alternate_gate_selection_callback_is_rejected() -> None:
	flight = make_flight()
	maintenance_gate = make_gate("A1", GateStatus.MAINTENANCE, "1")
	regulator = GateRegulator(
		gates=[maintenance_gate],
		flights=[flight],
	)

	assert regulator.assignFlight(
		flight.flightNumber,
		maintenance_gate.gateNumber,
		utc_now(),
	) is AssignmentResult.FAILED


def test_notification_callback_exception_keeps_assignment() -> None:
	flight = make_flight()
	gate = make_gate()

	def raise_delivery_error(_update: object) -> bool:
		raise RuntimeError("notification service unavailable")

	regulator = GateRegulator(
		gates=[gate],
		flights=[flight],
		notifyGroundsCrew=raise_delivery_error,
	)

	assert regulator.assignFlight(
		flight.flightNumber,
		gate.gateNumber,
		utc_now(),
	) is AssignmentResult.NOTIFICATION_FAILED
	assert gate.currentFlight == flight.flightNumber


def test_gate_update_details_include_assignment_values() -> None:
	flight = make_flight()
	gate = make_gate()
	regulator = GateRegulator(gates=[gate], flights=[flight])

	regulator.assignFlight(flight.flightNumber, gate.gateNumber, utc_now())
	update = regulator.gateUpdates[0]
	details = update.getUpdateDetails()

	assert "Assignment" in details
	assert flight.flightNumber in details
	assert gate.gateNumber in details
	assert "status=" in details


def test_gate_update_notification_payload_uses_timestamp_eta_fallback() -> None:
	update = __import__("main").GateUpdate.createUpdate("WL101", "A1", "1")

	payload = update.getNotificationPayload()

	assert payload["flightNumber"] == "WL101"
	assert payload["terminal"] == "1"
	assert payload["gate"] == "A1"
	assert payload["eta"] == update.timestamp


def test_invalid_terminal_is_rejected() -> None:
	with pytest.raises(ValueError, match="Terminal must be one"):
		make_gate(gate_number="A1", terminal="5")


def test_gate_status_change_clears_current_flight() -> None:
	gate = make_gate()
	gate.gateStatus = GateStatus.OCCUPIED
	gate.currentFlight = "WL101"

	response = gate.postStatus(GateStatus.MAINTENANCE, "scheduled work")

	assert gate.gateStatus is GateStatus.MAINTENANCE
	assert gate.currentFlight == ""
	assert response.reason == "scheduled work"


def test_flight_post_status_rejects_wrong_flight_or_empty_actor() -> None:
	flight = make_flight()

	assert not flight.postStatus("OTHER", FlightStatus.ARRIVED, "Flight Control")
	assert not flight.postStatus(flight.flightNumber, FlightStatus.ARRIVED, "")


def test_blank_readiness_checklist_is_rejected() -> None:
	readiness = ReadinessManager(
		activeReadinessChecklists=" ",
		lastSignOffTime=None,
		groundCrewId="crew-1",
	)

	assert not readiness.signalReadiness()


def test_departure_ready_requires_both_readiness_signoffs() -> None:
	readiness = ReadinessManager(
		activeReadinessChecklists="checklist",
		lastSignOffTime=None,
		groundCrewId="crew-1",
	)
	crew = GroundsCrew(
		crewId=1,
		assignedTerminal="1",
		readinessManager=readiness,
	)

	assert not crew.signalDepartureReady()
	crew.recordGroundCrewReadiness()
	assert not crew.signalDepartureReady()


def test_repeated_timeout_check_returns_existing_failure() -> None:
	readiness = ReadinessManager(
		activeReadinessChecklists="checklist",
		lastSignOffTime=None,
		groundCrewId="crew-1",
	)
	crew = GroundsCrew(
		crewId=1,
		assignedTerminal="1",
		readinessManager=readiness,
	)
	sent_at = utc_now()
	checked_at = sent_at + timedelta(minutes=3)

	first = crew.checkIncomingNotificationAcknowledgment(
		"notification-1",
		sent_at,
		checked_at,
	)
	second = crew.checkIncomingNotificationAcknowledgment(
		"notification-1",
		sent_at,
		checked_at,
	)

	assert second is first
	assert len(crew.notificationFailures) == 1


@pytest.mark.parametrize(
	("field", "value"),
	[
		("airline", ""),
		("origin", ""),
		("destination", ""),
	],
)
def test_external_schedule_rejects_blank_required_text(field: str, value: str) -> None:
	flight = make_flight()
	regulator = GateRegulator(gates=[make_gate()], flights=[flight])
	values = {
		"flightNumber": flight.flightNumber,
		"airline": "WL",
		"origin": "SLC",
		"destination": "DEN",
		"scheduledArrival": utc_now() + timedelta(minutes=30),
		"scheduledDeparture": utc_now() + timedelta(hours=2),
		"terminal": "1",
		"gateId": "A1",
		"updateTimestamp": utc_now(),
	}
	values[field] = value
	update = ExternalScheduleUpdate(**values)

	assert not regulator.applyExternalScheduleUpdate(update)


def test_external_schedule_rejects_unknown_flight_gate_and_terminal() -> None:
	flight = make_flight()
	regulator = GateRegulator(gates=[make_gate()], flights=[flight])
	now = utc_now()

	unknown_flight = ExternalScheduleUpdate(
		"UNKNOWN", "WL", "SLC", "DEN",
		now + timedelta(minutes=30), now + timedelta(hours=2),
		"1", "A1", now,
	)
	unknown_gate = ExternalScheduleUpdate(
		flight.flightNumber, "WL", "SLC", "DEN",
		now + timedelta(minutes=30), now + timedelta(hours=2),
		"1", "UNKNOWN", now,
	)
	invalid_terminal = ExternalScheduleUpdate(
		flight.flightNumber, "WL", "SLC", "DEN",
		now + timedelta(minutes=30), now + timedelta(hours=2),
		"5", "A1", now,
	)

	assert not regulator.applyExternalScheduleUpdate(unknown_flight)
	assert not regulator.applyExternalScheduleUpdate(unknown_gate)
	assert not regulator.applyExternalScheduleUpdate(invalid_terminal)


def test_alternate_gate_callback_cannot_return_unknown_gate() -> None:
	flight = make_flight()
	occupied = make_gate("A1", GateStatus.OCCUPIED, "1")
	available = make_gate("B2", GateStatus.AVAILABLE, "2")
	regulator = GateRegulator(
		gates=[occupied, available],
		flights=[flight],
		selectAlternateGate=lambda _flight_id, _candidates: "UNKNOWN",
	)

	assert regulator.assignFlight(
		flight.flightNumber,
		occupied.gateNumber,
		utc_now(),
	) is AssignmentResult.FAILED


def test_alternate_gate_callback_cannot_return_none() -> None:
	flight = make_flight()
	occupied = make_gate("A1", GateStatus.OCCUPIED, "1")
	available = make_gate("B2", GateStatus.AVAILABLE, "2")
	regulator = GateRegulator(
		gates=[occupied, available],
		flights=[flight],
		selectAlternateGate=lambda _flight_id, _candidates: None,
	)

	assert regulator.assignFlight(
		flight.flightNumber,
		occupied.gateNumber,
		utc_now(),
	) is AssignmentResult.FAILED


def test_future_helper_returns_false_when_future_raises() -> None:
	from concurrent.futures import Future
	from main import _successful_result

	future = Future()
	future.set_exception(RuntimeError("callback failed"))

	assert not _successful_result(future)


def test_gate_activity_retention_handles_leap_year_date() -> None:
	leap_day = datetime(2024, 2, 29, tzinfo=timezone.utc)
	record = __import__("main").GateUpdate(
		updateId="leap-update",
		previousGateId="",
		timestamp=leap_day,
		updateType=__import__("main").UpdateType.ASSIGNMENT,
		status=__import__("main").UpdateStatus.SUCCEEDED,
		flightId="WL101",
		gateId="A1",
	)

	deadline = GateRegulator.getGateActivityRetentionDeadline(record)

	assert deadline.year == 2029


def test_flight_status_post_failure_marks_gate_update_failed() -> None:
	flight = make_flight()
	gate = make_gate()
	flight.postStatus = lambda _flight_id, _status, _updated_by: False
	regulator = GateRegulator(gates=[gate], flights=[flight])

	assert regulator.assignFlight(
		flight.flightNumber,
		gate.gateNumber,
		utc_now(),
	) is AssignmentResult.FAILED
	assert regulator.gateUpdates[0].status is UpdateStatus.FAILED


def test_readiness_callback_timeout_returns_false() -> None:
	readiness = ReadinessManager(
		activeReadinessChecklists="checklist",
		lastSignOffTime=None,
		groundCrewId="crew-1",
	)

	def slow_delivery(_message: str) -> bool:
		from time import sleep
		sleep(5.1)
		return True

	crew = GroundsCrew(
		crewId=1,
		assignedTerminal="1",
		readinessManager=readiness,
		notifyFlightDeck=slow_delivery,
		notifyFlightControl=lambda _message: True,
	)
	crew.recordGroundCrewReadiness()
	crew.recordFlightDeckReadiness()

	assert not crew.signalDepartureReady()


def test_main_entry_point_prints_ready_message(capsys) -> None:
	import runpy

	runpy.run_path("main.py", run_name="__main__")

	assert "Westlake Airplane Gate Regulator backend ready" in capsys.readouterr().out


def test_internal_assignment_rejects_unknown_gate() -> None:
	flight = make_flight()
	regulator = GateRegulator(gates=[make_gate()], flights=[flight])

	assert regulator._assignFlight(
		flight.flightNumber,
		"UNKNOWN",
		utc_now(),
	) is AssignmentResult.FAILED


def test_assignment_cancels_notification_future_that_exceeds_wait() -> None:
	flight = make_flight()
	gate = make_gate()

	def slow_notification(_update: object) -> bool:
		from time import sleep
		sleep(5.1)
		return True

	regulator = GateRegulator(
		gates=[gate],
		flights=[flight],
		notifyGroundsCrew=slow_notification,
	)

	assert regulator.assignFlight(
		flight.flightNumber,
		gate.gateNumber,
		utc_now(),
	) is AssignmentResult.NOTIFICATION_FAILED


def test_database_repository_persists_and_reloads_gate_updates(tmp_path) -> None:
	database_path = tmp_path / "gate-management.sqlite3"
	repository = DatabaseRepository(database_path)
	update = __import__("main").GateUpdate.createUpdate(
		"WL101",
		"A1",
		"1",
		utc_now() + timedelta(minutes=30),
	)

	repository.saveGateUpdate(update)

	reloaded = DatabaseRepository(database_path).getGateUpdates()

	assert len(reloaded) == 1
	assert reloaded[0].updateId == update.updateId
	assert reloaded[0].flightId == "WL101"
	assert reloaded[0].gateId == "A1"
	assert reloaded[0].terminal == "1"
	assert reloaded[0].eta == update.eta


def test_database_repository_rejects_duplicate_update_id(tmp_path) -> None:
	database_path = tmp_path / "gate-management.sqlite3"
	repository = DatabaseRepository(database_path)
	update = __import__("main").GateUpdate.createUpdate("WL101", "A1", "1")

	repository.saveGateUpdate(update)

	assert not repository.saveGateUpdate(update)
	assert len(repository.getGateUpdates()) == 1


def test_gate_regulator_persists_assignment_history(tmp_path) -> None:
	database_path = tmp_path / "gate-management.sqlite3"
	flight = make_flight()
	gate = make_gate()
	repository = DatabaseRepository(database_path)
	regulator = GateRegulator(
		gates=[gate],
		flights=[flight],
		repository=repository,
	)

	assert regulator.assignFlight(
		flight.flightNumber,
		gate.gateNumber,
		utc_now(),
	) is AssignmentResult.ACCEPTED

	reloaded = DatabaseRepository(database_path).getGateUpdates()
	assert len(reloaded) == 1
	assert reloaded[0].flightId == flight.flightNumber
	assert reloaded[0].gateId == gate.gateNumber
	assert reloaded[0].status is UpdateStatus.SUCCEEDED


def test_database_repository_persists_notification_acknowledgement(tmp_path) -> None:
	database_path = tmp_path / "gate-management.sqlite3"
	repository = DatabaseRepository(database_path)
	acknowledged_at = utc_now()

	assert repository.saveNotificationAcknowledgement(
		"notification-123",
		7,
		acknowledged_at,
	)

	reloaded = DatabaseRepository(database_path).getAcknowledgedNotifications()
	assert reloaded == ("notification-123",)


def test_database_repository_persists_grounds_crew_readiness(tmp_path) -> None:
	database_path = tmp_path / "gate-management.sqlite3"
	repository = DatabaseRepository(database_path)
	recorded_at = utc_now()

	assert repository.saveGroundsCrewReadiness(
		7,
		"deboarding complete",
		recorded_at,
	)

	reloaded = DatabaseRepository(database_path).getGroundsCrewReadiness()
	assert reloaded == ((7, "deboarding complete", recorded_at.isoformat()),)


def test_existing_readiness_table_is_migrated_without_losing_records(tmp_path) -> None:
	import sqlite3

	database_path = tmp_path / "existing.sqlite3"
	with sqlite3.connect(database_path) as connection:
		connection.execute(
			"CREATE TABLE grounds_crew_readiness (crew_id INTEGER PRIMARY KEY, checklist TEXT NOT NULL, recorded_at TEXT NOT NULL)"
		)
		connection.execute(
			"INSERT INTO grounds_crew_readiness VALUES (?, ?, ?)",
			(7, "Ready", "2026-01-01T00:00:00+00:00"),
		)
	repository = DatabaseRepository(database_path)
	assert repository.getGroundsCrewReadiness() == ((7, "Ready", "2026-01-01T00:00:00+00:00"),)
	with repository._connect() as connection:
		assert connection.execute("SELECT notification_id FROM grounds_crew_readiness").fetchone() == (None,)


def test_sqlite_backup_and_restore_preserve_history_without_overwriting(tmp_path) -> None:
	from main import GateUpdate
	from sqlite_backup import copy_database

	source = tmp_path / "source.sqlite3"
	backup = tmp_path / "backup.sqlite3"
	restored = tmp_path / "restored.sqlite3"
	repository = DatabaseRepository(source)
	update = GateUpdate.createUpdate("WL101", "A1", "1")
	assert repository.saveGateUpdate(update)
	copy_database(source, backup)
	copy_database(backup, restored)
	assert DatabaseRepository(restored).getGateUpdates()[0].updateId == update.updateId
	with pytest.raises(FileExistsError):
		copy_database(source, backup)
	assert DatabaseRepository(backup).getGateUpdates()[0].updateId == update.updateId


def test_sqlite_backup_rejects_missing_or_invalid_source(tmp_path) -> None:
	import sqlite3
	from sqlite_backup import copy_database

	destination = tmp_path / "backup.sqlite3"
	with pytest.raises(sqlite3.OperationalError):
		copy_database(tmp_path / "missing.sqlite3", destination)
	assert not destination.exists()
	invalid = tmp_path / "invalid.sqlite3"
	invalid.write_text("not a database", encoding="utf-8")
	with pytest.raises(sqlite3.DatabaseError):
		copy_database(invalid, destination)
	assert not destination.exists()


def test_sqlite_backup_cli_copies_the_requested_database(tmp_path) -> None:
	from pathlib import Path
	import subprocess
	import sys
	from main import GateUpdate

	source = tmp_path / "gate-management.sqlite3"
	update = GateUpdate.createUpdate("WL101", "A1", "1")
	assert DatabaseRepository(source).saveGateUpdate(update)
	script = Path(__file__).resolve().parent.parent / "sqlite_backup.py"
	subprocess.run(
		[sys.executable, str(script), source.name, "backup.sqlite3"],
		cwd=tmp_path, check=True, capture_output=True, text=True,
	)
	assert DatabaseRepository(tmp_path / "backup.sqlite3").getGateUpdates()[0].updateId == update.updateId


def test_gate_assignment_service_assigns_available_gate() -> None:
	flight = make_flight()
	gate = make_gate()
	regulator = GateRegulator(gates=[gate], flights=[flight])
	service = GateAssignmentService(regulator)

	result = service.assign(
		flight.flightNumber,
		gate.gateNumber,
		utc_now(),
	)

	assert result is AssignmentResult.ACCEPTED
	assert gate.gateStatus is GateStatus.OCCUPIED
	assert service.getAvailableGates("1") == ()


def test_flight_operations_service_returns_public_schedule() -> None:
	flight = make_flight()
	gate = make_gate()
	regulator = GateRegulator(gates=[gate], flights=[flight])
	service = FlightOperationsService(regulator)

	schedule = service.getPublicSchedule()

	assert len(schedule) == 1
	assert schedule[0].flightNumber == flight.flightNumber


def test_external_integration_gateway_applies_schedule_update() -> None:
	flight = make_flight()
	regulator = GateRegulator(gates=[make_gate()], flights=[flight])
	gateway = ExternalIntegrationGateway(regulator)
	arrival = utc_now() + timedelta(minutes=45)
	update = ExternalScheduleUpdate(
		flightNumber=flight.flightNumber,
		airline="WL",
		origin="SLC",
		destination="DEN",
		scheduledArrival=arrival,
		scheduledDeparture=arrival + timedelta(hours=2),
		terminal="1",
		gateId="A1",
		updateTimestamp=utc_now(),
	)

	assert gateway.applyScheduleUpdate(update)
	assert regulator.getPublicSchedule()[0].scheduledArrival == arrival


def test_notification_delivery_adapter_without_webhook_is_accepted() -> None:
	update = __import__("main").GateUpdate.createUpdate("WL101", "A1", "1")

	assert NotificationDeliveryAdapter().deliver(update)


def test_notification_delivery_adapter_posts_payload_to_webhook() -> None:
	from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
	from threading import Thread

	received = {}

	class Handler(BaseHTTPRequestHandler):
		def do_POST(self) -> None:
			import json

			length = int(self.headers.get("Content-Length", "0"))
			received["payload"] = json.loads(self.rfile.read(length).decode("utf-8"))
			received["contentType"] = self.headers.get("Content-Type")
			self.send_response(204)
			self.end_headers()

		def log_message(self, _format: str, *args: object) -> None:
			return

	server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
	thread = Thread(target=server.serve_forever, daemon=True)
	thread.start()
	try:
		update = __import__("main").GateUpdate.createUpdate("WL101", "A1", "1", crewId=7)
		adapter = NotificationDeliveryAdapter(
			f"http://127.0.0.1:{server.server_port}/notifications"
		)
		assert adapter.deliver(update)
	finally:
		server.shutdown()
		server.server_close()
		thread.join(timeout=2)

	assert received["payload"]["flightNumber"] == "WL101"
	assert received["payload"]["gate"] == "A1"
	assert received["payload"]["recipientCrewId"] == 7
	assert received["payload"]["notificationId"] == update.updateId
	assert received["contentType"] == "application/json"


def test_notification_delivery_adapter_rejects_webhook_500() -> None:
	from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
	from threading import Thread

	class Handler(BaseHTTPRequestHandler):
		def do_POST(self) -> None:
			self.send_response(500)
			self.end_headers()

		def log_message(self, _format: str, *args: object) -> None:
			return

	server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
	thread = Thread(target=server.serve_forever, daemon=True)
	thread.start()
	try:
		update = __import__("main").GateUpdate.createUpdate("WL101", "A1", "1")
		adapter = NotificationDeliveryAdapter(
			f"http://127.0.0.1:{server.server_port}/notifications"
		)
		assert not adapter.deliver(update)
	finally:
		server.shutdown()
		server.server_close()
		thread.join(timeout=2)


def test_notification_delivery_adapter_rejects_invalid_url() -> None:
	update = __import__("main").GateUpdate.createUpdate("WL101", "A1", "1")

	assert not NotificationDeliveryAdapter("not-a-url").deliver(update)


def test_notification_delivery_adapter_retries_then_succeeds() -> None:
	from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
	from threading import Thread

	attempts = []

	class Handler(BaseHTTPRequestHandler):
		def do_POST(self) -> None:
			attempts.append(self.requestline)
			status = 500 if len(attempts) == 1 else 204
			self.send_response(status)
			self.end_headers()

		def log_message(self, _format: str, *args: object) -> None:
			return

	server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
	thread = Thread(target=server.serve_forever, daemon=True)
	thread.start()
	try:
		update = __import__("main").GateUpdate.createUpdate("WL101", "A1", "1")
		adapter = NotificationDeliveryAdapter(
			f"http://127.0.0.1:{server.server_port}/notifications"
		)
		assert adapter.deliver(update)
	finally:
		server.shutdown()
		server.server_close()
		thread.join(timeout=2)
	assert len(attempts) == 2
