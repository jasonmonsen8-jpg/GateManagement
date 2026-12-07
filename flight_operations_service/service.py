from __future__ import annotations

from datetime import datetime, timedelta, timezone

from common.models import FlightSchedule
from gate_assignment_service.service import GateRegulator

class FlightOperationsService:
	def __init__(self, regulator: GateRegulator) -> None:
		self.regulator = regulator

	def getPublicSchedule(self) -> tuple[FlightSchedule, ...]:
		if self.regulator.seededFlightIds is not None:
			now = datetime.now(timezone.utc)
			return self.regulator.getWindowedSchedule(now - timedelta(hours=2), now + timedelta(hours=24))
		self.regulator.syncAssignments()
		self.regulator.schedule.refreshSchedule()
		return self.regulator.getPublicSchedule()
