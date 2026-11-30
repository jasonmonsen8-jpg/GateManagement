from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from threading import RLock
from typing import Callable, Iterable

from common.models import FlightSchedule, FlightStatus, NotificationFailureEvent, _successful_result, _validate_terminal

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
	_groundCrewReady: bool = field(default=False, init=False, repr=False)
	_flightDeckReady: bool = field(default=False, init=False, repr=False)
	_lock: RLock = field(default_factory=RLock, init=False, repr=False)

	def signalReadiness(self) -> bool:
		if not self.activeReadinessChecklists.strip():
			return False
		self._ready = True
		self.lastSignOffTime = datetime.now(timezone.utc)
		return True

	def acknowledgeArrival(self) -> bool:
		self._arrivalAcknowledged = True
		return True

	def recordGroundCrewReadiness(self) -> bool:
		with self._lock:
			self._groundCrewReady = self.signalReadiness()
			return self._groundCrewReady

	def recordFlightDeckReadiness(self) -> None:
		with self._lock:
			self._flightDeckReady = True

	def signalDepartureReady(
		self,
		crewId: int,
		notifyFlightDeck: Callable[[str], bool],
		notifyFlightControl: Callable[[str], bool],
	) -> bool:
		with self._lock:
			if not (self._groundCrewReady and self._flightDeckReady):
				return False

		message = f"Crew {crewId} reports departure readiness"
		executor = ThreadPoolExecutor(max_workers=2)
		futures: tuple[Future[bool], ...] = (
			executor.submit(notifyFlightDeck, message),
			executor.submit(notifyFlightControl, message),
		)
		done, pending = wait(futures, timeout=5.0)
		for future in pending:
			future.cancel()
		executor.shutdown(wait=False, cancel_futures=True)
		return not pending and all(_successful_result(future) for future in done)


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
	notificationFailures: list[NotificationFailureEvent] = field(
		default_factory=list, init=False
	)
	_failedNotificationIds: set[str] = field(
		default_factory=set, init=False, repr=False
	)

	def __post_init__(self) -> None:
		_validate_terminal(self.assignedTerminal)

	def recordGroundCrewReadiness(self) -> None:
		self.readinessManager.recordGroundCrewReadiness()

	def recordFlightDeckReadiness(self) -> None:
		self.readinessManager.recordFlightDeckReadiness()

	def signalReadiness(self) -> bool:
		return self.readinessManager.recordGroundCrewReadiness()

	def acknowledgeArrival(self) -> bool:
		return self.readinessManager.acknowledgeArrival()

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
		return self.readinessManager.signalDepartureReady(
			self.crewId, self.notifyFlightDeck, self.notifyFlightControl,
		)
