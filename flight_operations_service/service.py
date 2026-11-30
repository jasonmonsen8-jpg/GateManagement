from __future__ import annotations

from common.models import FlightSchedule
from gate_assignment_service.service import GateRegulator

class FlightOperationsService:
	def __init__(self, regulator: GateRegulator) -> None:
		self.regulator = regulator

	def getPublicSchedule(self) -> tuple[FlightSchedule, ...]:
		self.regulator.syncAssignments()
		self.regulator.schedule.refreshSchedule()
		return self.regulator.getPublicSchedule()
