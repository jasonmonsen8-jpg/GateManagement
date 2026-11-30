from __future__ import annotations

from common.models import (
	AssignmentResult, ExternalScheduleUpdate, FlightSchedule, FlightStatus, GateStatus,
	GateStatusResponse, NotificationFailureEvent, UpdateStatus, UpdateType,
	_successful_result, _validate_terminal,
)
from database_repository.repository import DatabaseRepository
from external_integration_gateway.gateway import ExternalIntegrationGateway, NotificationDeliveryAdapter
from flight_operations_service.models import Flight, GroundsCrew, ReadinessManager, Schedule
from flight_operations_service.service import FlightOperationsService
from gate_assignment_service.models import Gate, GateUpdate
from gate_assignment_service.service import GateAssignmentService, GateRegulator


if __name__ == "__main__":
	print("Westlake Airplane Gate Regulator backend ready")
