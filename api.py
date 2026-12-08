from datetime import datetime, timedelta, timezone
import asyncio
from contextlib import asynccontextmanager, suppress
import logging
import os
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictBool
import jwt

from common.models import (
	AssignmentResult,
	ExternalScheduleUpdate,
	FlightStatus,
	GateStatus,
	UpdateType,
)
from database_repository.repository import DatabaseRepository
from external_integration_gateway.gateway import ExternalIntegrationGateway, NotificationDeliveryAdapter
from flight_operations_service.models import Flight
from flight_operations_service.service import FlightOperationsService
from gate_assignment_service.models import Gate
from gate_assignment_service.service import GateAssignmentService, GateRegulator


class AssignmentRequest(BaseModel):
	flightNumber: str
	landingConditionsConfirmed: StrictBool = False
	crewId: int = Field(gt=0, le=9_007_199_254_740_991, strict=True)


class AcknowledgementRequest(BaseModel):
	crewId: int


class ReceiptRequest(BaseModel):
	crewId: int = Field(gt=0, le=9_007_199_254_740_991, strict=True)
	notificationIds: list[str] = Field(min_length=1, max_length=500)


class DepartureRequest(BaseModel):
	gateId: str = Field(min_length=1)


class ReadinessRequest(BaseModel):
	checklist: str
	notificationId: str | None = Field(default=None, min_length=1)


class GateIssueRequest(BaseModel):
	notificationId: str = Field(min_length=1)


class ExternalScheduleRequest(BaseModel):
	flightNumber: str
	airline: str
	origin: str
	destination: str
	scheduledArrival: datetime
	scheduledDeparture: datetime
	terminal: str | None = None
	gateId: str | None = None
	updateTimestamp: datetime


def create_configured_repository() -> DatabaseRepository:
	sqlitePath = os.getenv(
		"DATABASE_PATH",
		os.getenv("GATE_MANAGEMENT_DATABASE", "gate-management.sqlite3"),
	)
	if not sqlitePath.strip():
		raise ValueError("Database path must not be empty")
	return DatabaseRepository(sqlitePath)


def api_only_from_environment() -> bool:
	value = os.getenv("API_ONLY", "").strip().lower()
	if value not in ("", "0", "false", "1", "true"):
		raise ValueError("API_ONLY must be true or false")
	return value in ("1", "true")


def load_oidc_public_key():
	publicKey = os.getenv("GATE_JWT_PUBLIC_KEY")
	if not publicKey:
		return None
	if publicKey.strip().startswith("-----BEGIN"):
		pem = publicKey
	else:
		with open(publicKey, "r", encoding="utf-8") as publicKeyFile:
			pem = publicKeyFile.read()
	from cryptography.hazmat.primitives.serialization import load_pem_public_key
	return load_pem_public_key(pem.encode("utf-8"))


def create_app(
	gates: list[Gate] | None = None,
	flights: list[Flight] | None = None,
	repository: DatabaseRepository | None = None,
	apiToken: str | None = None,
	apiTokens: dict[str, str] | None = None,
	jwtSecret: str | None = None,
	jwtPublicKey: object | None = None,
	jwtIssuer: str | None = None,
	jwtAudience: str | None = None,
	apiOnly: bool = False,
	corsOrigins: list[str] | None = None,
	seededSchedule: bool = False,
) -> FastAPI:
	import sys
	print(f"DEBUG create_app: gates count={len(gates) if gates else 0}", file=sys.stderr, flush=True)
	if corsOrigins and "*" in corsOrigins:
		raise ValueError("CORS origins must be explicit, not a wildcard")
	seededFlightIds: set[str] | None = None
	if seededSchedule:
		if repository is None:
			raise ValueError("A seeded schedule requires a database")
		seededFlights = repository.getDemoFlights()
		seededFlightIds = {flight.flightNumber for flight in seededFlights}
		if any(flight.flightNumber in seededFlightIds for flight in flights or []):
			raise ValueError("Seeded flight IDs conflict with existing demo flights")
		flights = [*(flights or []), *seededFlights]

	@asynccontextmanager
	async def lifespan(_app: FastAPI):
		async def check_overdue() -> None:
			while True:
				if repository is not None:
					try:
						await asyncio.to_thread(
							repository.recordOverdueNotifications,
							datetime.now(timezone.utc),
						)
					except Exception:
						logging.getLogger(__name__).exception(
							"Unable to record overdue notification alerts"
						)
				await asyncio.sleep(5)

		task = asyncio.create_task(check_overdue())
		try:
			yield
		finally:
			task.cancel()
			with suppress(asyncio.CancelledError):
				await task

	app = FastAPI(
		title="Westlake Airport Gate Management", lifespan=lifespan,
		docs_url=None if apiOnly else "/docs",
		redoc_url=None if apiOnly else "/redoc",
		openapi_url=None if apiOnly else "/openapi.json",
	)
	if not apiOnly:
		app.mount(
			"/passenger",
			StaticFiles(directory="flight_control_ui/passenger/dist", html=True),
			name="passenger",
		)
		app.mount(
			"/flight-control",
			StaticFiles(directory="flight_control_ui/flight-control/dist", html=True),
			name="flight-control",
		)
		app.mount(
			"/grounds-crew",
			StaticFiles(directory="flight_control_ui/grounds-crew/dist", html=True),
			name="grounds-crew",
		)
		app.mount(
			"/flight-deck",
			StaticFiles(directory="flight_control_ui/flight-deck", html=True),
			name="flight-deck",
		)
	regulator = GateRegulator(
		gates=gates or [],
		flights=flights or [],
		repository=repository,
		seededFlightIds=seededFlightIds,
		notifyGroundsCrew=NotificationDeliveryAdapter(
			os.getenv("GATE_NOTIFICATION_WEBHOOK_URL")
		).deliver,
	)
	gateAssignment = GateAssignmentService(regulator)
	flightOperations = FlightOperationsService(regulator)
	externalGateway = ExternalIntegrationGateway(regulator)
	acknowledgedNotifications: set[str] = set()
	receivedNotifications: set[str] = set()
	groundCrewReadiness: dict[int, bool] = {}
	flightDeckReadiness: set[str] = set()
	manualFallbackNotifications: set[str] = set()
	inMemoryAlerts: list[dict[str, str]] = []
	roleTokens = dict(apiTokens or {})
	if apiToken is not None:
		roleTokens.setdefault("legacy", apiToken)

	if corsOrigins:
		app.add_middleware(
			CORSMiddleware,
			allow_origins=corsOrigins,
			allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
			allow_headers=["Authorization", "Content-Type"],
		)

	def requireMutationAuthorization(
		requiredRole: str,
		authorization: str | None = None,
	) -> None:
		if not roleTokens and jwtSecret is None and jwtPublicKey is None:
			return
		if not authorization or not authorization.startswith("Bearer "):
			raise HTTPException(
				status_code=401,
				detail="Bearer authentication required",
			)
		token = authorization.removeprefix("Bearer ").strip()
		roles = [
			role
			for role, configuredToken in roleTokens.items()
			if configuredToken == token
		]
		if not roles and jwtPublicKey is not None:
			try:
				payload = jwt.decode(
					token,
					jwtPublicKey,
					algorithms=["RS256"],
					audience=jwtAudience,
					issuer=jwtIssuer,
					options={
						"require": ["exp", "iss", "aud", "role"],
						"verify_aud": jwtAudience is not None,
						"verify_iss": jwtIssuer is not None,
					},
				)
				roles = [str(payload["role"])]
			except jwt.ExpiredSignatureError:
				raise HTTPException(status_code=401, detail="JWT has expired")
			except jwt.InvalidTokenError:
				raise HTTPException(status_code=401, detail="Invalid JWT")
		if not roles and jwtSecret is not None:
			try:
				payload = jwt.decode(
					token,
					jwtSecret,
					algorithms=["HS256"],
					options={"require": ["exp", "role"]},
				)
				roles = [str(payload["role"])]
			except jwt.ExpiredSignatureError:
				raise HTTPException(
					status_code=401,
					detail="JWT has expired",
				)
			except jwt.InvalidTokenError:
				raise HTTPException(
					status_code=401,
					detail="Invalid JWT",
				)
		if "legacy" in roles:
			roles.append(requiredRole)
		if requiredRole not in roles:
			raise HTTPException(
				status_code=403,
				detail=f"{requiredRole} authorization required",
			)

	@app.get("/health")
	def health() -> dict[str, str]:
		if isinstance(regulator.repository, DatabaseRepository):
			database = "sqlite"
		else:
			database = "none"
		return {
			"status": "ok",
			"database": database,
		}

	@app.get("/api/schedule")
	def get_schedule() -> list[dict[str, object]]:
		schedule = flightOperations.getPublicSchedule()
		return [
			{
				"flightNumber": flight.flightNumber,
				"airline": flight.airline,
				"origin": flight.origin,
				"destination": flight.destination,
				"scheduledArrival": flight.scheduledArrival,
				"scheduledDeparture": flight.scheduledDeparture,
				"terminal": flight.terminal,
				"gateId": flight.gateId,
				"status": flight.status.value,
				"gateStatus": (
					regulator.gates[flight.gateId].gateStatus.value
					if flight.gateId in regulator.gates else None
				),
			}
			for flight in schedule
		]

	@app.get("/api/gates/available")
	def get_available_gates(
		terminal: str | None = Query(default=None),
	) -> list[dict[str, str]]:
		gates = gateAssignment.getAvailableGates(terminal)
		return [
			{
				"gateNumber": gate.gateNumber,
				"terminal": gate.gateTerminal,
				"status": gate.gateStatus.value,
			}
			for gate in gates
		]

	@app.get("/api/gates/maintenance")
	def get_maintenance_gates() -> list[dict[str, str]]:
		with regulator._lock:
			regulator.syncAssignments()
			return [
				{"gateNumber": gate.gateNumber, "terminal": gate.gateTerminal}
				for gate in regulator.gates.values()
				if gate.gateStatus is GateStatus.MAINTENANCE
			]

	@app.post("/api/gates/{gateId}/assign")
	def assign_gate(
		gateId: str,
		request: AssignmentRequest,
		authorization: str | None = Header(default=None),
	) -> dict[str, str]:
		requireMutationAuthorization("flight_control", authorization)
		if request.flightNumber not in regulator.flights:
			raise HTTPException(status_code=404, detail="Flight not found")
		if gateId not in regulator.gates:
			raise HTTPException(status_code=404, detail="Gate not found")
		if not request.landingConditionsConfirmed:
			raise HTTPException(status_code=400, detail="Confirm landing conditions before assigning a gate")

		result = gateAssignment.assign(
			request.flightNumber,
			gateId,
			datetime.now(timezone.utc),
			request.crewId,
		)
		if result is AssignmentResult.FAILED:
			if regulator.gates[gateId].gateStatus is GateStatus.MAINTENANCE:
				createdAt = datetime.now(timezone.utc)
				alertId = str(uuid4())
				message = (
					f"Gate {gateId} is under maintenance and cannot be assigned "
					f"to flight {request.flightNumber}. Flight Control must select another gate."
				)
				if regulator.repository is not None:
					regulator.repository.saveAlert(
						alertId, "flight_deck", "gate_maintenance", message, createdAt,
					)
				else:
					inMemoryAlerts.append({
						"alertId": alertId, "recipient": "flight_deck",
						"kind": "gate_maintenance", "message": message,
						"createdAt": createdAt.isoformat(),
					})
			raise HTTPException(
				status_code=409,
				detail="Gate is unavailable. Select another available gate.",
			)
		if result is AssignmentResult.OUTSIDE_ARRIVAL_WINDOW:
			raise HTTPException(
				status_code=409,
				detail="Flight must be within 30 minutes before its scheduled arrival",
			)
		if result is AssignmentResult.FLIGHT_DEPARTED:
			raise HTTPException(status_code=409, detail="Flight has already departed")
		return {
			"status": result.value,
			"flightNumber": request.flightNumber,
			"gateId": gateId,
		}

	@app.post("/api/flights/{flightId}/departure")
	def record_departure(
		flightId: str,
		request: DepartureRequest,
		authorization: str | None = Header(default=None),
	) -> dict[str, str]:
		requireMutationAuthorization("flight_control", authorization)
		if flightId not in regulator.flights:
			raise HTTPException(status_code=404, detail="Flight not found")
		if not regulator.departFlight(flightId, request.gateId, datetime.now(timezone.utc)):
			raise HTTPException(status_code=409, detail="Flight is not assigned to that gate or has already departed")
		return {"flightNumber": flightId, "gateId": request.gateId, "status": "Departed"}

	@app.post("/api/notifications/{notificationId}/acknowledge")
	def acknowledge_notification(
		notificationId: str,
		request: AcknowledgementRequest,
		authorization: str | None = Header(default=None),
	) -> dict[str, str | bool | int]:
		requireMutationAuthorization("grounds_crew", authorization)
		if request.crewId < 1:
			raise HTTPException(status_code=422, detail="Crew ID must be positive")
		updates = (
			regulator.repository.getGateUpdates()
			if regulator.repository is not None
			else tuple(regulator.gateUpdates)
		)
		update = next(
			(item for item in updates if item.updateId == notificationId), None
		)
		if update is not None and update.crewId is not None and update.crewId != request.crewId:
			raise HTTPException(status_code=403, detail="Notification is assigned to another crew")
		acknowledgedNotifications.add(notificationId)
		if regulator.repository is not None:
			regulator.repository.saveNotificationAcknowledgement(
				notificationId,
				request.crewId,
				datetime.now(timezone.utc),
			)
		return {
			"notificationId": notificationId,
			"acknowledged": True,
		}

	@app.get("/api/notifications")
	def get_notifications(
		crewId: int | None = Query(default=None, gt=0),
	) -> list[dict[str, object]]:
		regulator.syncAssignments()
		if regulator.repository is not None:
			updates = regulator.repository.getGateUpdates()
			activeNotificationIds = regulator.repository.getActiveAssignmentNotificationIds()
		else:
			updates = tuple(regulator.gateUpdates)
			latestAssignments = {
				update.flightId: update
				for update in updates if update.updateType is UpdateType.ASSIGNMENT
			}
			activeNotificationIds = {
				update.updateId for update in latestAssignments.values()
				if (gate := regulator.gates.get(update.gateId)) is not None
				and gate.currentFlight == update.flightId
			}
		acknowledged = (
			set(regulator.repository.getAcknowledgedNotifications())
			if regulator.repository is not None
			else acknowledgedNotifications
		)
		received = (
			set(regulator.repository.getReceivedNotifications())
			if regulator.repository is not None
			else receivedNotifications
		)
		result = []
		for update in updates:
			if update.updateType is UpdateType.ASSIGNMENT and (crewId is None or update.crewId == crewId):
				status = update.status.value
				active = update.updateId in activeNotificationIds
				gate = regulator.gates.get(update.gateId)
				if active and gate is not None and gate.gateStatus is GateStatus.MAINTENANCE:
					status = "Maintenance"
				result.append({
					"notificationId": update.updateId,
					"flightNumber": update.flightId,
					"terminal": update.terminal,
					"gateId": update.gateId,
					"eta": update.eta,
					"sentAt": update.timestamp,
					"status": status,
					"active": active,
					"acknowledged": update.updateId in acknowledged,
					"received": update.updateId in received,
					"recipientCrewId": update.crewId,
				})
		return result

	@app.post("/api/notifications/receipts")
	def record_notification_receipts(
		request: ReceiptRequest,
		authorization: str | None = Header(default=None),
	) -> dict[str, bool]:
		requireMutationAuthorization("grounds_crew", authorization)
		updates = (
			regulator.repository.getGateUpdates()
			if regulator.repository is not None
			else tuple(regulator.gateUpdates)
		)
		byId = {update.updateId: update for update in updates
		        if update.updateType is UpdateType.ASSIGNMENT}
		for notificationId in request.notificationIds:
			update = byId.get(notificationId)
			if update is None:
				raise HTTPException(status_code=404, detail="Notification not found")
			if update.crewId != request.crewId:
				raise HTTPException(status_code=403, detail="Notification is assigned to another crew")
		receivedAt = datetime.now(timezone.utc)
		for notificationId in set(request.notificationIds):
			if regulator.repository is not None:
				regulator.repository.saveNotificationReceipt(notificationId, request.crewId, receivedAt)
			else:
				receivedNotifications.add(notificationId)
		return {"received": True}

	@app.get("/api/notifications/acknowledgements")
	def get_notification_acknowledgements() -> list[str]:
		if regulator.repository is not None:
			return list(regulator.repository.getAcknowledgedNotifications())
		return list(acknowledgedNotifications)

	@app.post("/api/grounds-crew/{crewId}/readiness")
	def record_readiness(
		crewId: int,
		request: ReadinessRequest,
		authorization: str | None = Header(default=None),
	) -> dict[str, str | bool | int]:
		requireMutationAuthorization("grounds_crew", authorization)
		if crewId < 1:
			raise HTTPException(status_code=422, detail="Crew ID must be positive")
		if not request.checklist.strip():
			raise HTTPException(status_code=422, detail="Checklist is required")
		recordedAt = datetime.now(timezone.utc)
		if regulator.repository is not None:
			saved = regulator.repository.saveGroundsCrewReadiness(
				crewId,
				request.checklist,
				recordedAt,
				request.notificationId,
			)
			if not saved:
				raise HTTPException(status_code=409, detail="This crew assignment is no longer active")
			if request.notificationId is not None:
				regulator.repository.saveNotificationAcknowledgement(
					request.notificationId,
					crewId,
					recordedAt,
				)
		else:
			with regulator._lock:
				message = f"Crew {crewId} reports departure readiness."
				if request.notificationId is not None:
					update = next(
						(item for item in reversed(regulator.gateUpdates)
						 if item.updateId == request.notificationId and item.updateType is UpdateType.ASSIGNMENT),
						None,
					)
					latest = next(
						(item for item in reversed(regulator.gateUpdates)
						 if update is not None and item.flightId == update.flightId
						 and item.gateId == update.gateId and item.updateType is UpdateType.ASSIGNMENT),
						None,
					)
					gate = regulator.gates.get(update.gateId) if update is not None else None
					if (update is None or update.crewId != crewId or latest is not update
							or gate is None or gate.currentFlight != update.flightId):
						raise HTTPException(status_code=409, detail="This crew assignment is no longer active")
					message = (
						f"Crew {crewId} reports departure readiness for flight {update.flightId}, "
						f"terminal {update.terminal}, gate {update.gateId}."
					)
					acknowledgedNotifications.add(request.notificationId)
				for recipient in ("flight_control", "flight_deck"):
					inMemoryAlerts.append({
						"alertId": str(uuid4()),
						"recipient": recipient,
						"kind": "readiness",
						"message": message,
						"createdAt": recordedAt.isoformat(),
					})
		groundCrewReadiness[crewId] = True
		return {
			"crewId": crewId,
			"ready": True,
		}

	@app.post("/api/grounds-crew/{crewId}/gate-issue")
	def report_gate_issue(
		crewId: int,
		request: GateIssueRequest,
		authorization: str | None = Header(default=None),
	) -> dict[str, str | int]:
		requireMutationAuthorization("grounds_crew", authorization)
		if crewId < 1:
			raise HTTPException(status_code=422, detail="Crew ID must be positive")
		reportedAt = datetime.now(timezone.utc)
		with regulator._lock:
			regulator.syncAssignments()
			if regulator.repository is not None:
				assignment = regulator.repository.reportGateMaintenance(request.notificationId, crewId, reportedAt)
				if assignment is None:
					raise HTTPException(status_code=409, detail="This assignment is no longer active or the gate is already under maintenance")
				gateId, flightId = assignment
				regulator.syncAssignments()
			else:
				update = next(
					(item for item in reversed(regulator.gateUpdates)
					 if item.updateId == request.notificationId and item.updateType is UpdateType.ASSIGNMENT),
					None,
				)
				latest = next(
					(item for item in reversed(regulator.gateUpdates)
					 if update is not None and item.flightId == update.flightId
					 and item.updateType is UpdateType.ASSIGNMENT),
					None,
				)
				gate = regulator.gates.get(update.gateId) if update is not None else None
				if (update is None or update.crewId != crewId or latest is not update
						or gate is None or gate.currentFlight != update.flightId
						or gate.gateStatus is GateStatus.MAINTENANCE):
					raise HTTPException(status_code=409, detail="This assignment is no longer active or the gate is already under maintenance")
				gateId, flightId = update.gateId, update.flightId
				gate.gateStatus = GateStatus.MAINTENANCE
				message = (
					f"Crew {crewId} reports gate {gateId} is under maintenance for flight {flightId}. "
					"Flight Control must select another gate."
				)
				for recipient in ("flight_control", "flight_deck"):
					inMemoryAlerts.append({
						"alertId": str(uuid4()), "recipient": recipient, "kind": "gate_maintenance",
						"message": message, "createdAt": reportedAt.isoformat(),
					})
		return {"crewId": crewId, "gateId": gateId, "flightNumber": flightId, "status": "Maintenance"}

	@app.post("/api/grounds-crew/{crewId}/gates/{gateId}/clear")
	def clear_gate_maintenance(
		crewId: int,
		gateId: str,
		authorization: str | None = Header(default=None),
	) -> dict[str, str | int]:
		requireMutationAuthorization("grounds_crew", authorization)
		if crewId < 1:
			raise HTTPException(status_code=422, detail="Crew ID must be positive")
		clearedAt = datetime.now(timezone.utc)
		with regulator._lock:
			regulator.syncAssignments()
			gate = regulator.gates.get(gateId)
			if gate is None:
				raise HTTPException(status_code=404, detail="Gate not found")
			if gate.gateStatus is not GateStatus.MAINTENANCE:
				raise HTTPException(status_code=409, detail="Gate is not under maintenance")
			if regulator.repository is not None:
				cleared = regulator.repository.clearGateMaintenance(
					gateId, crewId, clearedAt, gateId in regulator._initialMaintenanceGateIds,
				)
				if not cleared:
					raise HTTPException(status_code=409, detail="Gate is not under maintenance")
				regulator.syncAssignments()
			else:
				regulator._initialMaintenanceGateIds.discard(gateId)
				gate.gateStatus = GateStatus.OCCUPIED if gate.currentFlight else GateStatus.AVAILABLE
				message = f"Crew {crewId} reports gate {gateId} is clear of maintenance."
				for recipient in ("flight_control", "flight_deck"):
					inMemoryAlerts.append({
						"alertId": str(uuid4()), "recipient": recipient, "kind": "gate_maintenance_cleared",
						"message": message, "createdAt": clearedAt.isoformat(),
					})
		return {"crewId": crewId, "gateId": gateId, "status": gate.gateStatus.value}

	@app.get("/api/grounds-crew/readiness")
	def get_ground_crew_readiness() -> list[dict[str, object]]:
		if regulator.repository is not None:
			return [
				{
					"crewId": crewId,
					"checklist": checklist,
					"recordedAt": recordedAt,
				}
				for crewId, checklist, recordedAt
				in regulator.repository.getGroundsCrewReadiness()
			]
		return [
			{
				"crewId": crewId,
				"checklist": "",
				"recordedAt": None,
			}
			for crewId in groundCrewReadiness
			if groundCrewReadiness[crewId]
		]

	@app.get("/api/alerts")
	def get_alerts(
		recipient: Literal["flight_control", "flight_deck"],
	) -> list[dict[str, str]]:
		if regulator.repository is not None:
			return [
				{"alertId": alertId, "kind": kind, "message": message, "createdAt": createdAt}
				for alertId, kind, message, createdAt
				in regulator.repository.getAlerts(recipient)
			]
		return [
			{key: value for key, value in alert.items() if key != "recipient"}
			for alert in inMemoryAlerts if alert["recipient"] == recipient
		]

	@app.post("/api/flight-deck/{flightId}/ready")
	def record_flight_deck_ready(
		flightId: str,
	) -> dict[str, str | bool]:
		if flightId not in regulator.flights:
			raise HTTPException(status_code=404, detail="Flight not found")
		flightDeckReadiness.add(flightId)
		return {"flightNumber": flightId, "ready": True}

	@app.post("/api/flight-deck/{flightId}/approaching")
	def record_approach(
		flightId: str,
		authorization: str | None = Header(default=None),
	) -> dict[str, str]:
		requireMutationAuthorization("flight_deck", authorization)
		regulator.syncAssignments()
		flight = regulator.flights.get(flightId)
		if flight is None:
			raise HTTPException(status_code=404, detail="Flight not found")
		if flight.status is FlightStatus.DEPARTED:
			raise HTTPException(status_code=409, detail="Flight has already departed")
		createdAt = datetime.now(timezone.utc)
		alertId = str(uuid4())
		message = f"Flight {flightId} reports approaching the airport."
		if regulator.repository is not None:
			regulator.repository.saveAlert(alertId, "flight_control", "approaching", message, createdAt)
		else:
			inMemoryAlerts.append({
				"alertId": alertId, "recipient": "flight_control", "kind": "approaching",
				"message": message, "createdAt": createdAt.isoformat(),
			})
		return {"flightNumber": flightId, "status": "Approaching"}

	@app.get("/api/flight-deck/readiness")
	def get_flight_deck_readiness() -> list[str]:
		return sorted(flightDeckReadiness)

	@app.post("/api/notifications/{notificationId}/manual-fallback")
	def record_manual_fallback(
		notificationId: str,
	) -> dict[str, str | bool]:
		manualFallbackNotifications.add(notificationId)
		return {"notificationId": notificationId, "manualFallback": True}

	@app.get("/api/notifications/manual-fallback")
	def get_manual_fallbacks() -> list[str]:
		return sorted(manualFallbackNotifications)

	@app.post("/api/integrations/schedule-updates")
	def apply_schedule_update(
		request: ExternalScheduleRequest,
		authorization: str | None = Header(default=None),
	) -> dict[str, bool | str]:
		requireMutationAuthorization("schedule_system", authorization)
		if request.flightNumber not in regulator.flights:
			raise HTTPException(status_code=404, detail="Flight not found")

		update = ExternalScheduleUpdate(
			flightNumber=request.flightNumber,
			airline=request.airline,
			origin=request.origin,
			destination=request.destination,
			scheduledArrival=request.scheduledArrival,
			scheduledDeparture=request.scheduledDeparture,
			terminal=request.terminal,
			gateId=request.gateId,
			updateTimestamp=request.updateTimestamp,
		)
		accepted = externalGateway.applyScheduleUpdate(update)
		if not accepted:
			raise HTTPException(
				status_code=409,
				detail="Schedule update is invalid or stale",
			)
		return {
			"accepted": True,
			"flightNumber": request.flightNumber,
		}

	return app


import sys
app = create_app(
	gates=[
		Gate("A1", GateStatus.AVAILABLE, "1"),
		Gate("B2", GateStatus.AVAILABLE, "2"),
		Gate("C3", GateStatus.AVAILABLE, "3"),
		Gate("D4", GateStatus.AVAILABLE, "4"),
	],  # Hardcoded for demo
	flights=[
		Flight(
			flightNumber="WL101",
			origin="SLC",
			scheduledArrival=datetime.now(timezone.utc) + timedelta(minutes=30),
			scheduledDeparture=datetime.now(timezone.utc) + timedelta(hours=2),
			airline="Westlake",
			destination="DEN",
		),
		Flight(
			flightNumber="WL202",
			origin="SLC",
			scheduledArrival=datetime.now(timezone.utc) + timedelta(minutes=30),
			scheduledDeparture=datetime.now(timezone.utc) + timedelta(hours=2),
			airline="Westlake",
			destination="PHX",
		),
		Flight(
			flightNumber="WL303",
			origin="SLC",
			scheduledArrival=datetime.now(timezone.utc) + timedelta(minutes=30),
			scheduledDeparture=datetime.now(timezone.utc) + timedelta(hours=2),
			airline="Westlake",
			destination="LAS",
		),
	]
	if os.getenv("GATE_DEMO_MODE") == "1"
	else [],
	repository=create_configured_repository(),
	apiOnly=api_only_from_environment(),
	seededSchedule=os.getenv("GATE_SEEDED_SCHEDULE") == "1",
	corsOrigins=[origin.strip() for origin in os.getenv("CORS_ORIGINS", "").split(",") if origin.strip()],
	apiToken=os.getenv("GATE_API_TOKEN"),
	jwtSecret=os.getenv("GATE_JWT_SECRET"),
	jwtPublicKey=load_oidc_public_key(),
	jwtIssuer=os.getenv("GATE_JWT_ISSUER"),
	jwtAudience=os.getenv("GATE_JWT_AUDIENCE"),
	apiTokens={
		"flight_control": os.getenv("FLIGHT_CONTROL_API_TOKEN"),
		"grounds_crew": os.getenv("GROUNDS_CREW_API_TOKEN"),
		"flight_deck": os.getenv("FLIGHT_DECK_API_TOKEN"),
		"schedule_system": os.getenv("SCHEDULE_SYSTEM_API_TOKEN"),
	}
	if os.getenv("FLIGHT_CONTROL_API_TOKEN")
	or os.getenv("GROUNDS_CREW_API_TOKEN")
	or os.getenv("FLIGHT_DECK_API_TOKEN")
	or os.getenv("SCHEDULE_SYSTEM_API_TOKEN")
	else None,
)
