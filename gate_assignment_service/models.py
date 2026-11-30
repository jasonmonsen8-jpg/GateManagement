from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING
from uuid import uuid4

from common.models import AssignmentResult, GateStatus, GateStatusResponse, UpdateStatus, UpdateType, _validate_terminal

if TYPE_CHECKING:
	from gate_assignment_service.service import GateRegulator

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
	crewId: int | None = None

	@classmethod
	def createUpdate(
		cls,
		flightId: str,
		gateId: str,
		terminal: str = "",
		eta: datetime | None = None,
		crewId: int | None = None,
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
			crewId=crewId,
		)

	def getUpdateDetails(self) -> str:
		return (
			f"{self.updateType.value} {self.flightId} at gate {self.gateId}; "
			f"previous gate={self.previousGateId or 'none'}; "
			f"status={self.status.value}; timestamp={self.timestamp.isoformat()}"
		)

	def getNotificationPayload(self) -> dict[str, str | datetime | int | bool | None]:
		return {
			"notificationId": self.updateId,
			"flightNumber": self.flightId,
			"terminal": self.terminal,
			"gate": self.gateId,
			"eta": self.eta or self.timestamp,
			"sentAt": self.timestamp,
			"recipientCrewId": self.crewId,
			"status": self.status.value,
			"acknowledged": False,
		}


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
		self, flightId: str, gateId: str, assignmentTime: datetime,
		crewId: int | None = None,
	) -> AssignmentResult:
		if self._regulator is None:
			return AssignmentResult.FAILED
		return self._regulator._assignFlight(flightId, gateId, assignmentTime, crewId)

	def postStatus(self, newStatus: GateStatus, reason: str) -> GateStatusResponse:
		self.gateStatus = newStatus
		if newStatus is not GateStatus.OCCUPIED:
			self.currentFlight = ""
		return GateStatusResponse(
			status=newStatus,
			reason=reason,
			timestamp=datetime.now(timezone.utc),
		)
