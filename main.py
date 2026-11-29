from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
import sqlite3
import psycopg
import json
import time
import urllib.parse
import urllib.request
from threading import RLock
from typing import Callable, Iterable
from uuid import uuid4


class GateStatus(str, Enum):
	AVAILABLE = "Available"
	MAINTENANCE = "Maintenance"
	OCCUPIED = "Occupied"


class AssignmentResult(str, Enum):
	ACCEPTED = "Accepted"
	FAILED = "Failed"


class UpdateType(str, Enum):
	ASSIGNMENT = "Assignment"
	STATUS_CHANGE = "StatusChange"


class UpdateStatus(str, Enum):
	PENDING = "Pending"
	SUCCEEDED = "Succeeded"
	FAILED = "Failed"


class FlightStatus(str, Enum):
	SCHEDULED = "Scheduled"
	GATE_ASSIGNED = "GateAssigned"
	ARRIVED = "Arrived"
	READY_FOR_DEPARTURE = "ReadyForDeparture"
	DEPARTED = "Departed"


@dataclass(frozen=True)
class ExternalScheduleUpdate:
	flightNumber: str
	airline: str
	origin: str
	destination: str
	scheduledArrival: datetime
	scheduledDeparture: datetime
	terminal: str | None
	gateId: str | None
	updateTimestamp: datetime


@dataclass(frozen=True)
class NotificationFailureEvent:
	notificationId: str
	crewId: int
	reason: str
	timestamp: datetime


def _validate_terminal(terminal: str) -> str:
	if terminal not in {"1", "2", "3", "4"}:
		raise ValueError("Terminal must be one of 1, 2, 3, or 4")
	return terminal


@dataclass(frozen=True)
class GateStatusResponse:
	status: GateStatus
	reason: str
	timestamp: datetime


@dataclass(frozen=True)
class FlightSchedule:
	flightNumber: str
	origin: str
	scheduledArrival: datetime
	scheduledDeparture: datetime
	gateId: str | None
	status: FlightStatus
	airline: str = ""
	destination: str = ""
	terminal: str | None = None


@dataclass
class Flight:
	flightNumber: str
	origin: str
	scheduledArrival: datetime
	scheduledDeparture: datetime
	status: FlightStatus = FlightStatus.SCHEDULED
	assignedGateId: str | None = None
	airline: str = ""
	destination: str = ""
	assignedTerminal: str | None = None

	def getSchedule(self) -> FlightSchedule:
		return FlightSchedule(
			flightNumber=self.flightNumber,
			origin=self.origin,
			scheduledArrival=self.scheduledArrival,
			scheduledDeparture=self.scheduledDeparture,
			gateId=self.assignedGateId,
			status=self.status,
			airline=self.airline,
			destination=self.destination,
			terminal=self.assignedTerminal,
		)

	def postStatus(
		self, flightId: str, status: FlightStatus, updatedBy: str
	) -> bool:
		if flightId != self.flightNumber or not updatedBy:
			return False
		self.status = status
		return True


@dataclass
class GateUpdate:
	updateId: str
	previousGateId: str
	timestamp: datetime
	updateType: UpdateType
	status: UpdateStatus
	flightId: str
	gateId: str
	terminal: str = ""
	eta: datetime | None = None
	deliveredAt: datetime | None = None

	@classmethod
	def createUpdate(
		cls,
		flightId: str,
		gateId: str,
		terminal: str = "",
		eta: datetime | None = None,
	) -> GateUpdate:
		return cls(
			updateId=str(uuid4()),
			previousGateId="",
			timestamp=datetime.now(timezone.utc),
			updateType=UpdateType.ASSIGNMENT,
			status=UpdateStatus.PENDING,
			flightId=flightId,
			gateId=gateId,
			terminal=terminal,
			eta=eta,
		)

	def getUpdateDetails(self) -> str:
		return (
			f"{self.updateType.value} {self.flightId} at gate {self.gateId}; "
			f"previous gate={self.previousGateId or 'none'}; "
			f"status={self.status.value}; timestamp={self.timestamp.isoformat()}"
		)

	def getNotificationPayload(self) -> dict[str, str | datetime]:
		return {
			"flightNumber": self.flightId,
			"terminal": self.terminal,
			"gate": self.gateId,
			"eta": self.eta or self.timestamp,
		}


class DatabaseRepository:
	def __init__(self, databasePath: str | Path = "gate-management.sqlite3") -> None:
		self.databasePath = str(databasePath)
		self._initializeDatabase()

	def _connect(self) -> sqlite3.Connection:
		return sqlite3.connect(self.databasePath)

	def _initializeDatabase(self) -> None:
		with self._connect() as connection:
			connection.execute(
				"""
				CREATE TABLE IF NOT EXISTS gate_updates (
					update_id TEXT PRIMARY KEY,
					previous_gate_id TEXT NOT NULL,
					timestamp TEXT NOT NULL,
					update_type TEXT NOT NULL,
					status TEXT NOT NULL,
					flight_id TEXT NOT NULL,
					gate_id TEXT NOT NULL,
					terminal TEXT NOT NULL,
					eta TEXT,
					delivered_at TEXT
				)
				"""
			)
			connection.execute(
				"""
				CREATE TABLE IF NOT EXISTS notification_acknowledgements (
					notification_id TEXT PRIMARY KEY,
					crew_id INTEGER NOT NULL,
					acknowledged_at TEXT NOT NULL
				)
				"""
			)
			connection.execute(
				"""
				CREATE TABLE IF NOT EXISTS grounds_crew_readiness (
					crew_id INTEGER PRIMARY KEY,
					checklist TEXT NOT NULL,
					recorded_at TEXT NOT NULL
				)
				"""
			)

	def saveGateUpdate(self, update: GateUpdate) -> bool:
		try:
			with self._connect() as connection:
				connection.execute(
					"""
					INSERT INTO gate_updates (
						update_id, previous_gate_id, timestamp, update_type,
						status, flight_id, gate_id, terminal, eta, delivered_at
					) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
					""",
					(
						update.updateId,
						update.previousGateId,
						update.timestamp.isoformat(),
						update.updateType.value,
						update.status.value,
						update.flightId,
						update.gateId,
						update.terminal,
						update.eta.isoformat() if update.eta is not None else None,
						update.deliveredAt.isoformat()
						if update.deliveredAt is not None
						else None,
					),
				)
			return True
		except sqlite3.IntegrityError:
			return False

	def updateGateUpdate(self, update: GateUpdate) -> bool:
		with self._connect() as connection:
			cursor = connection.execute(
				"""
				UPDATE gate_updates
				SET status = ?, eta = ?, delivered_at = ?
				WHERE update_id = ?
				""",
				(
					update.status.value,
					update.eta.isoformat() if update.eta is not None else None,
					update.deliveredAt.isoformat()
					if update.deliveredAt is not None
					else None,
					update.updateId,
				),
			)
		return cursor.rowcount == 1

	def getGateUpdates(self) -> tuple[GateUpdate, ...]:
		with self._connect() as connection:
			rows = connection.execute(
				"""
				SELECT update_id, previous_gate_id, timestamp, update_type,
				       status, flight_id, gate_id, terminal, eta, delivered_at
				FROM gate_updates
				ORDER BY timestamp
				"""
			).fetchall()

		return tuple(
			GateUpdate(
				updateId=row[0],
				previousGateId=row[1],
				timestamp=datetime.fromisoformat(row[2]),
				updateType=UpdateType(row[3]),
				status=UpdateStatus(row[4]),
				flightId=row[5],
				gateId=row[6],
				terminal=row[7],
				eta=datetime.fromisoformat(row[8]) if row[8] else None,
				deliveredAt=datetime.fromisoformat(row[9]) if row[9] else None,
			)
			for row in rows
		)

	def saveNotificationAcknowledgement(
		self,
		notificationId: str,
		crewId: int,
		acknowledgedAt: datetime,
	) -> bool:
		with self._connect() as connection:
			connection.execute(
				"""
				INSERT INTO notification_acknowledgements (
					notification_id, crew_id, acknowledged_at
				) VALUES (?, ?, ?)
				ON CONFLICT(notification_id) DO UPDATE SET
					crew_id = excluded.crew_id,
					acknowledged_at = excluded.acknowledged_at
				""",
				(notificationId, crewId, acknowledgedAt.isoformat()),
			)
		return True

	def getAcknowledgedNotifications(self) -> tuple[str, ...]:
		with self._connect() as connection:
			rows = connection.execute(
				"""
				SELECT notification_id
				FROM notification_acknowledgements
				ORDER BY acknowledged_at
				"""
			).fetchall()
		return tuple(row[0] for row in rows)

	def saveGroundsCrewReadiness(
		self,
		crewId: int,
		checklist: str,
		recordedAt: datetime,
	) -> bool:
		with self._connect() as connection:
			connection.execute(
				"""
				INSERT INTO grounds_crew_readiness (
					crew_id, checklist, recorded_at
				) VALUES (?, ?, ?)
				ON CONFLICT(crew_id) DO UPDATE SET
					checklist = excluded.checklist,
					recorded_at = excluded.recorded_at
				""",
				(crewId, checklist.strip(), recordedAt.isoformat()),
			)
		return True

	def getGroundsCrewReadiness(
		self,
	) -> tuple[tuple[int, str, str], ...]:
		with self._connect() as connection:
			rows = connection.execute(
				"""
				SELECT crew_id, checklist, recorded_at
				FROM grounds_crew_readiness
				ORDER BY crew_id
				"""
			).fetchall()
		return tuple(rows)


class PostgreSQLRepository:
	def __init__(self, connectionString: str) -> None:
		self.connectionString = connectionString
		self._initializeDatabase()

	def _connect(self):
		return psycopg.connect(self.connectionString)

	def _initializeDatabase(self) -> None:
		with self._connect() as connection:
			with connection.cursor() as cursor:
				cursor.execute(
					"""
					CREATE TABLE IF NOT EXISTS gate_updates (
						update_id TEXT PRIMARY KEY,
						previous_gate_id TEXT NOT NULL,
						timestamp TIMESTAMPTZ NOT NULL,
						update_type TEXT NOT NULL,
						status TEXT NOT NULL,
						flight_id TEXT NOT NULL,
						gate_id TEXT NOT NULL,
						terminal TEXT NOT NULL,
						eta TIMESTAMPTZ,
						delivered_at TIMESTAMPTZ
					)
					"""
				)
				cursor.execute(
					"""
					CREATE TABLE IF NOT EXISTS notification_acknowledgements (
						notification_id TEXT PRIMARY KEY,
						crew_id INTEGER NOT NULL,
						acknowledged_at TIMESTAMPTZ NOT NULL
					)
					"""
				)
				cursor.execute(
					"""
					CREATE TABLE IF NOT EXISTS grounds_crew_readiness (
						crew_id INTEGER PRIMARY KEY,
						checklist TEXT NOT NULL,
						recorded_at TIMESTAMPTZ NOT NULL
					)
					"""
				)

	def saveGateUpdate(self, update: GateUpdate) -> bool:
		with self._connect() as connection:
			with connection.cursor() as cursor:
				cursor.execute(
					"""
					INSERT INTO gate_updates (
						update_id, previous_gate_id, timestamp, update_type,
						status, flight_id, gate_id, terminal, eta, delivered_at
					) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
					ON CONFLICT (update_id) DO NOTHING
					""",
					(
						update.updateId,
						update.previousGateId,
						update.timestamp,
						update.updateType.value,
						update.status.value,
						update.flightId,
						update.gateId,
						update.terminal,
						update.eta,
						update.deliveredAt,
					),
				)
				return cursor.rowcount == 1

	def updateGateUpdate(self, update: GateUpdate) -> bool:
		with self._connect() as connection:
			with connection.cursor() as cursor:
				cursor.execute(
					"""
					UPDATE gate_updates
					SET status = %s, eta = %s, delivered_at = %s
					WHERE update_id = %s
					""",
					(
						update.status.value,
						update.eta,
						update.deliveredAt,
						update.updateId,
					),
				)
				return cursor.rowcount == 1

	def getGateUpdates(self) -> tuple[GateUpdate, ...]:
		with self._connect() as connection:
			with connection.cursor() as cursor:
				cursor.execute(
					"""
					SELECT update_id, previous_gate_id, timestamp, update_type,
					       status, flight_id, gate_id, terminal, eta, delivered_at
					FROM gate_updates
					ORDER BY timestamp
					"""
				)
				rows = cursor.fetchall()
		return tuple(
			GateUpdate(
				updateId=row[0],
				previousGateId=row[1],
				timestamp=row[2],
				updateType=UpdateType(row[3]),
				status=UpdateStatus(row[4]),
				flightId=row[5],
				gateId=row[6],
				terminal=row[7],
				eta=row[8],
				deliveredAt=row[9],
			)
			for row in rows
		)

	def clearGateUpdatesForTest(self) -> None:
		with self._connect() as connection:
			with connection.cursor() as cursor:
				cursor.execute("TRUNCATE TABLE gate_updates")

	def saveNotificationAcknowledgement(
		self,
		notificationId: str,
		crewId: int,
		acknowledgedAt: datetime,
	) -> bool:
		with self._connect() as connection:
			with connection.cursor() as cursor:
				cursor.execute(
					"""
					INSERT INTO notification_acknowledgements (
						notification_id, crew_id, acknowledged_at
					) VALUES (%s, %s, %s)
					ON CONFLICT (notification_id) DO UPDATE SET
						crew_id = EXCLUDED.crew_id,
						acknowledged_at = EXCLUDED.acknowledged_at
					""",
					(notificationId, crewId, acknowledgedAt),
				)
		return True

	def getAcknowledgedNotifications(self) -> tuple[str, ...]:
		with self._connect() as connection:
			with connection.cursor() as cursor:
				cursor.execute(
					"""
					SELECT notification_id
					FROM notification_acknowledgements
					ORDER BY acknowledged_at
					"""
				)
				rows = cursor.fetchall()
		return tuple(row[0] for row in rows)

	def saveGroundsCrewReadiness(
		self,
		crewId: int,
		checklist: str,
		recordedAt: datetime,
	) -> bool:
		with self._connect() as connection:
			with connection.cursor() as cursor:
				cursor.execute(
					"""
					INSERT INTO grounds_crew_readiness (
						crew_id, checklist, recorded_at
					) VALUES (%s, %s, %s)
					ON CONFLICT (crew_id) DO UPDATE SET
						checklist = EXCLUDED.checklist,
						recorded_at = EXCLUDED.recorded_at
					""",
					(crewId, checklist.strip(), recordedAt),
				)
		return True

	def getGroundsCrewReadiness(
		self,
	) -> tuple[tuple[int, str, str], ...]:
		with self._connect() as connection:
			with connection.cursor() as cursor:
				cursor.execute(
					"""
					SELECT crew_id, checklist, recorded_at
					FROM grounds_crew_readiness
					ORDER BY crew_id
					"""
				)
				rows = cursor.fetchall()
		return tuple(
			(crewId, checklist, recordedAt.isoformat())
			for crewId, checklist, recordedAt in rows
		)

	def migrateFromSQLite(
		self,
		sqlitePath: str,
	) -> int:
		sqliteRepository = DatabaseRepository(sqlitePath)
		migrated = 0
		for update in sqliteRepository.getGateUpdates():
			if self.saveGateUpdate(update):
				migrated += 1
			else:
				if self.updateGateUpdate(update):
					migrated += 1
		return migrated


@dataclass
class Gate:
	gateNumber: str
	gateStatus: GateStatus
	gateTerminal: str
	currentFlight: str = ""
	_regulator: GateRegulator | None = field(default=None, repr=False, compare=False)

	def __post_init__(self) -> None:
		_validate_terminal(self.gateTerminal)

	def assignFlight(
		self, flightId: str, gateId: str, assignmentTime: datetime
	) -> AssignmentResult:
		if self._regulator is None:
			return AssignmentResult.FAILED
		return self._regulator._assignFlight(flightId, gateId, assignmentTime)

	def postStatus(self, newStatus: GateStatus, reason: str) -> GateStatusResponse:
		self.gateStatus = newStatus
		if newStatus is not GateStatus.OCCUPIED:
			self.currentFlight = ""
		return GateStatusResponse(
			status=newStatus,
			reason=reason,
			timestamp=datetime.now(timezone.utc),
		)


@dataclass
class Schedule:
	scheduleId: str
	lastUpdated: datetime
	_flight_provider: Callable[[], Iterable[Flight]] = field(repr=False)
	_snapshot: tuple[FlightSchedule, ...] = field(default_factory=tuple, repr=False)
	_lock: RLock = field(default_factory=RLock, repr=False)
	_lastExternalUpdateTimestamp: datetime | None = field(
		default=None,
		init=False,
		repr=False,
	)

	def refreshSchedule(self) -> bool:
		snapshot = tuple(flight.getSchedule() for flight in self._flight_provider())
		with self._lock:
			self._snapshot = snapshot
			self.lastUpdated = datetime.now(timezone.utc)
		return True

	def getSchedule(self) -> tuple[FlightSchedule, ...]:
		with self._lock:
			return self._snapshot


@dataclass
class ReadinessManager:
	activeReadinessChecklists: str
	lastSignOffTime: datetime | None
	groundCrewId: str
	_arrivalAcknowledged: bool = field(default=False, init=False, repr=False)
	_ready: bool = field(default=False, init=False, repr=False)

	def signalReadiness(self) -> bool:
		if not self.activeReadinessChecklists.strip():
			return False
		self._ready = True
		self.lastSignOffTime = datetime.now(timezone.utc)
		return True

	def acknowledgeArrival(self) -> bool:
		self._arrivalAcknowledged = True
		return True


@dataclass
class GroundsCrew:
	crewId: int
	assignedTerminal: str
	readinessManager: ReadinessManager
	notifyFlightDeck: Callable[[str], bool] = field(
		default=lambda _message: True, repr=False
	)
	notifyFlightControl: Callable[[str], bool] = field(
		default=lambda _message: True, repr=False
	)
	_lock: RLock = field(default_factory=RLock, repr=False)
	_groundCrewReady: bool = field(default=False, init=False, repr=False)
	_flightDeckReady: bool = field(default=False, init=False, repr=False)
	notificationFailures: list[NotificationFailureEvent] = field(
		default_factory=list, init=False
	)
	_failedNotificationIds: set[str] = field(
		default_factory=set, init=False, repr=False
	)

	def __post_init__(self) -> None:
		_validate_terminal(self.assignedTerminal)

	def recordGroundCrewReadiness(self) -> None:
		with self._lock:
			self._groundCrewReady = self.readinessManager.signalReadiness()

	def recordFlightDeckReadiness(self) -> None:
		with self._lock:
			self._flightDeckReady = True

	def checkIncomingNotificationAcknowledgment(
		self,
		notificationId: str,
		sentAt: datetime,
		checkedAt: datetime,
	) -> NotificationFailureEvent | None:
		if self.readinessManager._arrivalAcknowledged:
			return None
		if checkedAt < sentAt + timedelta(minutes=3):
			return None
		if notificationId in self._failedNotificationIds:
			return next(
				failure
				for failure in reversed(self.notificationFailures)
				if failure.notificationId == notificationId
			)

		failure = NotificationFailureEvent(
			notificationId=notificationId,
			crewId=self.crewId,
			reason="Notification not acknowledged within 3 minutes",
			timestamp=checkedAt,
		)
		with self._lock:
			self._failedNotificationIds.add(notificationId)
			self.notificationFailures.append(failure)
		self.notifyFlightControl(
			f"Notification failure: {notificationId}; "
			"Grounds Crew did not acknowledge within 3 minutes"
		)
		return failure

	def signalDepartureReady(self) -> bool:
		with self._lock:
			if not (self._groundCrewReady and self._flightDeckReady):
				return False

		message = f"Crew {self.crewId} reports departure readiness"
		executor = ThreadPoolExecutor(max_workers=2)
		futures: tuple[Future[bool], ...] = (
			executor.submit(self.notifyFlightDeck, message),
			executor.submit(self.notifyFlightControl, message),
		)
		done, pending = wait(futures, timeout=5.0)
		for future in pending:
			future.cancel()
		executor.shutdown(wait=False, cancel_futures=True)
		return not pending and all(_successful_result(future) for future in done)


def _successful_result(future: Future[bool]) -> bool:
	try:
		return future.result()
	except Exception:
		return False


class GateRegulator:
	def __init__(
		self,
		gates: Iterable[Gate],
		flights: Iterable[Flight],
		scheduleId: str = "westlake-schedule",
		selectAlternateGate: Callable[[str, tuple[Gate, ...]], str | None]
		| None = None,
		notifyGroundsCrew: Callable[[GateUpdate], bool] | None = None,
		repository: DatabaseRepository | None = None,
	) -> None:
		self.gates = {gate.gateNumber: gate for gate in gates}
		self.flights = {flight.flightNumber: flight for flight in flights}
		self.gateUpdates: list[GateUpdate] = []
		self._deletedGateActivityIds: set[str] = set()
		self.selectAlternateGate = selectAlternateGate
		self.notifyGroundsCrew = notifyGroundsCrew or (lambda _update: True)
		self.repository = repository
		self._lock = RLock()
		self.schedule = Schedule(
			scheduleId=scheduleId,
			lastUpdated=datetime.now(timezone.utc),
			_flight_provider=lambda: tuple(self.flights.values()),
		)
		for gate in self.gates.values():
			gate._regulator = self

	def assignFlight(
		self, flightId: str, gateId: str, assignmentTime: datetime
	) -> AssignmentResult:
		gate = self.gates.get(gateId)
		if gate is None:
			return AssignmentResult.FAILED
		return gate.assignFlight(flightId, gateId, assignmentTime)

	def _assignFlight(
		self, flightId: str, gateId: str, assignmentTime: datetime
	) -> AssignmentResult:
		if flightId not in self.flights:
			return AssignmentResult.FAILED

		selectedGateId = gateId
		attemptedGateIds: set[str] = set()
		while True:
			gate = self.gates.get(selectedGateId)
			if gate is None or selectedGateId in attemptedGateIds:
				return AssignmentResult.FAILED

			with self._lock:
				if gate.gateStatus is GateStatus.AVAILABLE:
					flight = self.flights[flightId]
					update = GateUpdate.createUpdate(
						flightId,
						gate.gateNumber,
						gate.gateTerminal,
						flight.scheduledArrival,
					)
					update.previousGateId = flight.assignedGateId or ""
					self.gateUpdates.append(update)
					if self.repository is not None:
						self.repository.saveGateUpdate(update)
					if not flight.postStatus(
						flightId, FlightStatus.GATE_ASSIGNED, "Flight Control"
					):
						update.status = UpdateStatus.FAILED
						return AssignmentResult.FAILED
					flight.assignedGateId = gate.gateNumber
					flight.assignedTerminal = gate.gateTerminal
					gate.currentFlight = flightId
					gate.gateStatus = GateStatus.OCCUPIED
					break

			attemptedGateIds.add(selectedGateId)
			alternateGates = tuple(
				candidate
				for candidate in self.gates.values()
				if candidate.gateStatus is GateStatus.AVAILABLE
				and candidate.gateNumber not in attemptedGateIds
				and candidate.gateTerminal in {"1", "2", "3", "4"}
			)
			if not alternateGates or self.selectAlternateGate is None:
				return AssignmentResult.FAILED
			nextGateId = self.selectAlternateGate(flightId, alternateGates)
			if nextGateId is None or nextGateId not in {
				candidate.gateNumber for candidate in alternateGates
			}:
				return AssignmentResult.FAILED
			selectedGateId = nextGateId

		executor = ThreadPoolExecutor(max_workers=2)
		futures: tuple[Future[object], ...] = (
			executor.submit(self.notifyGroundsCrew, update),
			executor.submit(self.schedule.refreshSchedule),
		)
		done, pending = wait(futures, timeout=5.0)
		for future in pending:
			future.cancel()
		executor.shutdown(wait=False, cancel_futures=True)
		succeeded = not pending and all(_successful_result(future) for future in done)
		if update.deliveredAt is not None:
			succeeded = succeeded and (
				update.deliveredAt - update.timestamp <= timedelta(seconds=15)
			)
		update.status = UpdateStatus.SUCCEEDED if succeeded else UpdateStatus.FAILED
		if self.repository is not None:
			self.repository.updateGateUpdate(update)
		return AssignmentResult.ACCEPTED if succeeded else AssignmentResult.FAILED

	def getPublicSchedule(self) -> tuple[FlightSchedule, ...]:
		return self.schedule.getSchedule()

	@staticmethod
	def getGateActivityRetentionDeadline(record: GateUpdate) -> datetime:
		try:
			return record.timestamp.replace(year=record.timestamp.year + 5)
		except ValueError:
			return record.timestamp.replace(
				year=record.timestamp.year + 5,
				day=28,
			)

	def isGateActivityRetained(
		self,
		record: GateUpdate,
		asOf: datetime,
	) -> bool:
		del asOf
		with self._lock:
			known_record = any(
				candidate.updateId == record.updateId
				for candidate in self.gateUpdates
			)
		return known_record and record.updateId not in self._deletedGateActivityIds

	def getRetainedGateActivity(
		self,
		asOf: datetime,
	) -> tuple[GateUpdate, ...]:
		with self._lock:
			return tuple(
				record
				for record in self.gateUpdates
				if self.isGateActivityRetained(record, asOf)
			)

	def applyExternalScheduleUpdate(
		self,
		update: ExternalScheduleUpdate,
	) -> bool:
		flight = self.flights.get(update.flightNumber)
		if flight is None:
			return False
		if not update.airline.strip() or not update.origin.strip():
			return False
		if not update.destination.strip():
			return False
		if update.scheduledDeparture <= update.scheduledArrival:
			return False
		if update.terminal is not None:
			try:
				_validate_terminal(update.terminal)
			except ValueError:
				return False
		if update.gateId is not None and update.gateId not in self.gates:
			return False
		with self._lock:
			last_update = self.schedule._lastExternalUpdateTimestamp
			if last_update is not None and update.updateTimestamp <= last_update:
				return False

			flight.airline = update.airline
			flight.origin = update.origin
			flight.destination = update.destination
			flight.scheduledArrival = update.scheduledArrival
			flight.scheduledDeparture = update.scheduledDeparture
			if update.gateId is not None:
				flight.assignedGateId = update.gateId
			if update.terminal is not None:
				flight.assignedTerminal = update.terminal
			self.schedule._lastExternalUpdateTimestamp = update.updateTimestamp
			self.schedule.refreshSchedule()
		return True


class GateAssignmentService:
	def __init__(self, regulator: GateRegulator) -> None:
		self.regulator = regulator

	def assign(
		self,
		flightId: str,
		gateId: str,
		assignmentTime: datetime,
	) -> AssignmentResult:
		return self.regulator.assignFlight(flightId, gateId, assignmentTime)

	def getAvailableGates(
		self,
		terminal: str | None = None,
	) -> tuple[Gate, ...]:
		return tuple(
			gate
			for gate in self.regulator.gates.values()
			if gate.gateStatus is GateStatus.AVAILABLE
			and (terminal is None or gate.gateTerminal == terminal)
		)


class FlightOperationsService:
	def __init__(self, regulator: GateRegulator) -> None:
		self.regulator = regulator

	def getPublicSchedule(self) -> tuple[FlightSchedule, ...]:
		self.regulator.schedule.refreshSchedule()
		return self.regulator.getPublicSchedule()


class ExternalIntegrationGateway:
	def __init__(self, regulator: GateRegulator) -> None:
		self.regulator = regulator

	def applyScheduleUpdate(
		self,
		update: ExternalScheduleUpdate,
	) -> bool:
		return self.regulator.applyExternalScheduleUpdate(update)


class NotificationDeliveryAdapter:
	def __init__(self, webhookUrl: str | None = None) -> None:
		self.webhookUrl = webhookUrl

	def deliver(self, update: GateUpdate) -> bool:
		if not self.webhookUrl:
			return True
		payload = json.dumps(update.getNotificationPayload(), default=str).encode("utf-8")
		if urllib.parse.urlparse(self.webhookUrl).scheme not in {"http", "https"}:
			return False
		for attempt in range(3):
			try:
				request = urllib.request.Request(
					self.webhookUrl,
					data=payload,
					headers={"Content-Type": "application/json"},
					method="POST",
				)
				with urllib.request.urlopen(request, timeout=5.0) as response:
					if 200 <= response.status < 300:
						return True
			except Exception:
				pass
			if attempt < 2:
				time.sleep(0.25 * (2 ** attempt))
		return False


if __name__ == "__main__":
	print("Westlake Airplane Gate Regulator backend ready")
