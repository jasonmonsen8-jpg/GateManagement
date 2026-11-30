from __future__ import annotations

from concurrent.futures import Future
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

class GateStatus(str, Enum):
	AVAILABLE = "Available"
	MAINTENANCE = "Maintenance"
	OCCUPIED = "Occupied"


class AssignmentResult(str, Enum):
	ACCEPTED = "Accepted"
	NOTIFICATION_FAILED = "NotificationFailed"
	OUTSIDE_ARRIVAL_WINDOW = "OutsideArrivalWindow"
	FLIGHT_DEPARTED = "FlightDeparted"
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


def _successful_result(future: Future[bool]) -> bool:
	try:
		return future.result()
	except Exception:
		return False
