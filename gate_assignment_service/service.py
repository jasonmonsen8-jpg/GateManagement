from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor, wait
from datetime import datetime, timedelta, timezone
from threading import RLock
from typing import Callable, Iterable

from common.models import (
	AssignmentResult, ExternalScheduleUpdate, FlightSchedule, FlightStatus, GateStatus,
	UpdateStatus, UpdateType, _successful_result, _validate_terminal,
)
from database_repository.repository import DatabaseRepository
from flight_operations_service.models import Flight, Schedule
from gate_assignment_service.models import Gate, GateUpdate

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
		seededFlightIds: set[str] | None = None,
	) -> None:
		self.gates = {gate.gateNumber: gate for gate in gates}
		self._initialMaintenanceGateIds = {
			gate.gateNumber for gate in self.gates.values() if gate.gateStatus is GateStatus.MAINTENANCE
		}
		self.flights = {flight.flightNumber: flight for flight in flights}
		self.gateUpdates: list[GateUpdate] = []
		self._deletedGateActivityIds: set[str] = set()
		self.selectAlternateGate = selectAlternateGate
		self.notifyGroundsCrew = notifyGroundsCrew or (lambda _update: True)
		self.repository = repository
		self.seededFlightIds = seededFlightIds
		self.legacyFlightIds = set(self.flights) - seededFlightIds if seededFlightIds is not None else set()
		self._lock = RLock()
		self._persistedGateIds: set[str] = set()
		self._persistedFlightIds: set[str] = set()
		self._syncedMaintenanceGateIds: set[str] = set()
		self.schedule = Schedule(
			scheduleId=scheduleId,
			lastUpdated=datetime.now(timezone.utc),
			_flight_provider=lambda: tuple(self.flights.values()),
		)
		if self.seededFlightIds is not None and self.repository is not None:
			self.schedule._lastExternalUpdateTimestamp = self.repository.getDemoLastExternalUpdate()
		for gate in self.gates.values():
			gate._regulator = self
		self.syncAssignments()

	def syncAssignments(self) -> None:
		if self.repository is None:
			return
		with self._lock:
			assignments = self.repository.getAssignments()
			maintenanceGates = (
				self._initialMaintenanceGateIds - self.repository.getClearedMaintenanceGates()
			) | self.repository.getMaintenanceGates()
			for gateId in (self._syncedMaintenanceGateIds | self._initialMaintenanceGateIds) - maintenanceGates:
				gate = self.gates.get(gateId)
				if gate is not None and gate.gateStatus is GateStatus.MAINTENANCE:
					gate.gateStatus = GateStatus.OCCUPIED if gate.currentFlight else GateStatus.AVAILABLE
			for gateId in self._persistedGateIds:
				gate = self.gates.get(gateId)
				if gate is not None:
					gate.currentFlight = None
					gate.gateStatus = GateStatus.MAINTENANCE if gateId in maintenanceGates else GateStatus.AVAILABLE
			for flightId in self._persistedFlightIds:
				flight = self.flights.get(flightId)
				if flight is not None:
					flight.assignedGateId = None
					flight.assignedTerminal = None
					if flight.status is FlightStatus.GATE_ASSIGNED:
						flight.status = FlightStatus.SCHEDULED
			self._persistedGateIds.clear()
			self._persistedFlightIds.clear()
			for gateId, flightId, terminal in assignments:
				gate = self.gates.get(gateId)
				if gate is not None:
					gate.currentFlight = flightId
					gate.gateStatus = GateStatus.MAINTENANCE if gateId in maintenanceGates else GateStatus.OCCUPIED
					self._persistedGateIds.add(gateId)
				flight = self.flights.get(flightId)
				if flight is not None:
					flight.assignedGateId = gateId
					flight.assignedTerminal = terminal
					flight.status = FlightStatus.GATE_ASSIGNED
					self._persistedFlightIds.add(flightId)
			for gateId in maintenanceGates:
				gate = self.gates.get(gateId)
				if gate is not None:
					gate.gateStatus = GateStatus.MAINTENANCE
			self._syncedMaintenanceGateIds = maintenanceGates
			for flightId in self.repository.getDepartedFlights():
				flight = self.flights.get(flightId)
				if flight is not None:
					flight.status = FlightStatus.DEPARTED
					flight.assignedGateId = None
					flight.assignedTerminal = None

	def assignFlight(
		self, flightId: str, gateId: str, assignmentTime: datetime,
		crewId: int | None = None,
	) -> AssignmentResult:
		gate = self.gates.get(gateId)
		if gate is None:
			return AssignmentResult.FAILED
		return gate.assignFlight(flightId, gateId, assignmentTime, crewId)

	def _assignFlight(
		self, flightId: str, gateId: str, assignmentTime: datetime,
		crewId: int | None = None,
	) -> AssignmentResult:
		self.syncAssignments()
		if flightId not in self.flights:
			return AssignmentResult.FAILED
		if self.flights[flightId].status is FlightStatus.DEPARTED:
			return AssignmentResult.FLIGHT_DEPARTED

		selectedGateId = gateId
		attemptedGateIds: set[str] = set()
		while True:
			gate = self.gates.get(selectedGateId)
			if gate is None or selectedGateId in attemptedGateIds:
				return AssignmentResult.FAILED

			with self._lock:
				flight = self.flights[flightId]
				if flight.status is FlightStatus.DEPARTED:
					return AssignmentResult.FLIGHT_DEPARTED
				arrival = flight.scheduledArrival
				if (
					assignmentTime.utcoffset() is None
					or arrival.utcoffset() is None
					or not arrival - timedelta(minutes=30) <= assignmentTime <= arrival
				):
					return AssignmentResult.OUTSIDE_ARRIVAL_WINDOW
				if gate.gateStatus is GateStatus.AVAILABLE:
					update = GateUpdate.createUpdate(
						flightId,
						gate.gateNumber,
						gate.gateTerminal,
						flight.scheduledArrival,
						crewId,
					)
					update.previousGateId = flight.assignedGateId or ""
					previousStatus = flight.status
					if not flight.postStatus(
						flightId, FlightStatus.GATE_ASSIGNED, "Flight Control"
					):
						update.status = UpdateStatus.FAILED
						self.gateUpdates.append(update)
						return AssignmentResult.FAILED
					if self.repository is not None:
						try:
							saved = self.repository.saveAssignment(update)
						except Exception:
							flight.status = previousStatus
							raise
						if not saved:
							flight.status = previousStatus
							self.syncAssignments()
							if flight.status is FlightStatus.DEPARTED:
								return AssignmentResult.FLIGHT_DEPARTED
							return AssignmentResult.FAILED
					self.gateUpdates.append(update)
					previousGate = self.gates.get(update.previousGateId)
					if previousGate is not None and previousGate.currentFlight == flightId:
						previousGate.currentFlight = None
						if previousGate.gateStatus is not GateStatus.MAINTENANCE:
							previousGate.gateStatus = GateStatus.AVAILABLE
					flight.assignedGateId = gate.gateNumber
					flight.assignedTerminal = gate.gateTerminal
					gate.currentFlight = flightId
					gate.gateStatus = GateStatus.OCCUPIED
					if self.repository is not None:
						self._persistedGateIds.discard(update.previousGateId)
						self._persistedGateIds.add(gate.gateNumber)
						self._persistedFlightIds.add(flightId)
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
				update.deliveredAt - update.timestamp <= timedelta(seconds=5)
			)
		update.status = UpdateStatus.SUCCEEDED if succeeded else UpdateStatus.FAILED
		if self.repository is not None:
			self.repository.updateGateUpdate(update)
		return (
			AssignmentResult.ACCEPTED
			if succeeded
			else AssignmentResult.NOTIFICATION_FAILED
		)

	def departFlight(self, flightId: str, gateId: str, departedAt: datetime) -> bool:
		with self._lock:
			self.syncAssignments()
			flight = self.flights.get(flightId)
			gate = self.gates.get(gateId)
			if (flight is None or gate is None or flight.status is FlightStatus.DEPARTED
					or flight.assignedGateId != gateId or gate.currentFlight != flightId):
				return False
			update = GateUpdate.createUpdate(flightId, gateId, gate.gateTerminal)
			update.timestamp = departedAt
			update.previousGateId = gateId
			update.updateType = UpdateType.STATUS_CHANGE
			update.status = UpdateStatus.SUCCEEDED
			if self.repository is not None and not self.repository.saveDeparture(update):
				self.syncAssignments()
				return False
			self.gateUpdates.append(update)
			flight.assignedGateId = None
			flight.assignedTerminal = None
			flight.status = FlightStatus.DEPARTED
			gate.currentFlight = None
			if gate.gateStatus is not GateStatus.MAINTENANCE:
				gate.gateStatus = GateStatus.AVAILABLE
			self._persistedGateIds.discard(gateId)
			self._persistedFlightIds.discard(flightId)
			if self.seededFlightIds is None:
				self.schedule.refreshSchedule()
			return True

	def getPublicSchedule(self) -> tuple[FlightSchedule, ...]:
		self.syncAssignments()
		return self.schedule.getSchedule()

	def getWindowedSchedule(self, start: datetime, end: datetime) -> tuple[FlightSchedule, ...]:
		if self.repository is None or self.seededFlightIds is None:
			raise ValueError("A seeded schedule requires a database")
		with self._lock:
			self.syncAssignments()
			flightIds = set(self.repository.getDemoFlightIdsInWindow(start, end))
			flightIds.update(self.legacyFlightIds)
			return tuple(sorted(
				(self.flights[flightId].getSchedule() for flightId in flightIds),
				key=lambda flight: (flight.scheduledArrival, flight.flightNumber),
			))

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
		return any(
			candidate.updateId == record.updateId
			for candidate in self.getRetainedGateActivity(asOf)
		)

	def getRetainedGateActivity(
		self,
		asOf: datetime,
	) -> tuple[GateUpdate, ...]:
		del asOf
		with self._lock:
			records = (
				self.repository.getGateUpdates()
				if self.repository is not None
				else tuple(self.gateUpdates)
			)
			return tuple(
				record for record in records
				if record.updateId not in self._deletedGateActivityIds
			)

	def applyExternalScheduleUpdate(
		self,
		update: ExternalScheduleUpdate,
	) -> bool:
		self.syncAssignments()
		flight = self.flights.get(update.flightNumber)
		if flight is None:
			return False
		if flight.status is FlightStatus.DEPARTED:
			return False
		if not update.airline.strip() or not update.origin.strip():
			return False
		if not update.destination.strip():
			return False
		if self.seededFlightIds is not None and any(
			value.utcoffset() is None
			for value in (update.scheduledArrival, update.scheduledDeparture, update.updateTimestamp)
		):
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
			if (update.gateId is not None and flight.assignedGateId != update.gateId
					and self.gates[update.gateId].gateStatus is GateStatus.MAINTENANCE):
				return False
			record: GateUpdate | None = None
			if self.repository is not None and update.gateId is not None:
				gate = self.gates[update.gateId]
				terminal = update.terminal or gate.gateTerminal
				if terminal != gate.gateTerminal:
					return False
				if flight.assignedGateId != update.gateId:
					record = GateUpdate.createUpdate(
						flight.flightNumber, update.gateId, terminal, update.scheduledArrival
					)
					record.previousGateId = flight.assignedGateId or ""
					record.updateType = UpdateType.STATUS_CHANGE
					record.status = UpdateStatus.SUCCEEDED
			elif (
				self.repository is not None
				and update.terminal is not None
				and flight.assignedGateId is not None
				and update.terminal != flight.assignedTerminal
			):
				return False

			if self.repository is not None:
				if self.seededFlightIds is not None:
					if not self.repository.saveDemoScheduleUpdate(
						update, record, update.flightNumber in self.seededFlightIds,
					):
						return False
				elif record is not None and not self.repository.saveAssignment(record):
					return False
				if record is not None:
					self.syncAssignments()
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
			if self.seededFlightIds is None:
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
		crewId: int | None = None,
	) -> AssignmentResult:
		return self.regulator.assignFlight(flightId, gateId, assignmentTime, crewId)

	def getAvailableGates(
		self,
		terminal: str | None = None,
	) -> tuple[Gate, ...]:
		self.regulator.syncAssignments()
		return tuple(
			gate
			for gate in self.regulator.gates.values()
			if gate.gateStatus is GateStatus.AVAILABLE
			and (terminal is None or gate.gateTerminal == terminal)
		)
