from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import urllib.parse
import urllib.request
import json

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import jwt

from main import (
	AssignmentResult,
	DatabaseRepository,
	ExternalScheduleUpdate,
	Flight,
	Gate,
	GateStatus,
	GateRegulator,
	GateAssignmentService,
	FlightOperationsService,
	ExternalIntegrationGateway,
	NotificationDeliveryAdapter,
	PostgreSQLRepository,
)


class AssignmentRequest(BaseModel):
	flightNumber: str


class AcknowledgementRequest(BaseModel):
	crewId: int


class ReadinessRequest(BaseModel):
	checklist: str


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


class RefreshRequest(BaseModel):
	refreshToken: str


class OidcCallbackRequest(BaseModel):
	code: str
	codeVerifier: str


def create_configured_repository():
	postgresConnection = os.getenv("GATE_POSTGRES_CONNECTION")
	if postgresConnection:
		return PostgreSQLRepository(postgresConnection)
	envFile = Path(__file__).resolve().parent / ".env.postgres"
	if envFile.exists():
		values = {}
		for line in envFile.read_text(encoding="ascii").splitlines():
			if "=" in line:
				key, value = line.split("=", 1)
				values[key] = value
		if {"POSTGRES_PORT","POSTGRES_DB","POSTGRES_USER","POSTGRES_PASSWORD"} <= values.keys():
			connectionString = (
				f"host=127.0.0.1 port={values['POSTGRES_PORT']} "
				f"dbname={values['POSTGRES_DB']} "
				f"user={values['POSTGRES_USER']} "
				f"password={values['POSTGRES_PASSWORD']}"
			)
			return PostgreSQLRepository(connectionString)
	sqlitePath = os.getenv(
		"GATE_MANAGEMENT_DATABASE",
		"gate-management.sqlite3",
	)
	return DatabaseRepository(sqlitePath)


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
	oidcAuthorizationEndpoint: str | None = None,
	oidcTokenEndpoint: str | None = None,
	oidcClientId: str | None = None,
	oidcRedirectUri: str | None = None,
	oidcScope: str = "openid profile email",
) -> FastAPI:
	app = FastAPI(title="Westlake Airport Gate Management")
	app.mount(
		"/passenger",
		StaticFiles(
			directory="frontend/passenger/dist",
			html=True,
		),
		name="passenger",
	)
	app.mount(
		"/flight-control",
		StaticFiles(
			directory="frontend/flight-control/dist",
			html=True,
		),
		name="flight-control",
	)
	app.mount(
		"/grounds-crew",
		StaticFiles(
			directory="frontend/grounds-crew/dist",
			html=True,
		),
		name="grounds-crew",
	)
	regulator = GateRegulator(
		gates=gates or [],
		flights=flights or [],
		repository=repository,
		notifyGroundsCrew=NotificationDeliveryAdapter(
			os.getenv("GATE_NOTIFICATION_WEBHOOK_URL")
		).deliver,
	)
	gateAssignment = GateAssignmentService(regulator)
	flightOperations = FlightOperationsService(regulator)
	externalGateway = ExternalIntegrationGateway(regulator)
	acknowledgedNotifications: set[str] = set()
	groundCrewReadiness: dict[int, bool] = {}
	flightDeckReadiness: set[str] = set()
	manualFallbackNotifications: set[str] = set()
	revokedTokens: set[str] = set()
	roleTokens = dict(apiTokens or {})
	if apiToken is not None:
		roleTokens.setdefault("legacy", apiToken)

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
		if token in revokedTokens:
			raise HTTPException(
				status_code=401,
				detail="Token has been revoked",
			)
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
		if isinstance(regulator.repository, PostgreSQLRepository):
			database = "postgresql"
		elif isinstance(regulator.repository, DatabaseRepository):
			database = "sqlite"
		else:
			database = "none"
		return {
			"status": "ok",
			"database": database,
		}

	@app.post("/api/auth/logout")
	def logout(
		authorization: str | None = Header(default=None),
	) -> dict[str, bool]:
		if authorization and authorization.startswith("Bearer "):
			token = authorization.removeprefix("Bearer ").strip()
			if token:
				revokedTokens.add(token)
		return {"loggedOut": True}

	@app.get("/api/auth/config")
	def oidc_config() -> dict[str, str | bool]:
		configured = bool(
			oidcAuthorizationEndpoint
			and oidcTokenEndpoint
			and oidcClientId
			and oidcRedirectUri
		)
		return {
			"configured": configured,
			"authorizationEndpoint": oidcAuthorizationEndpoint or "",
			"tokenEndpoint": oidcTokenEndpoint or "",
			"clientId": oidcClientId or "",
			"redirectUri": oidcRedirectUri or "",
			"scope": oidcScope,
		}

	def exchange_oidc_token(formFields: dict[str, str]) -> dict[str, object]:
		if not oidcTokenEndpoint:
			raise HTTPException(status_code=503, detail="OIDC token endpoint is not configured")
		try:
			body = urllib.parse.urlencode(formFields).encode("utf-8")
			request = urllib.request.Request(
				oidcTokenEndpoint,
				data=body,
				headers={"Content-Type": "application/x-www-form-urlencoded"},
				method="POST",
			)
			with urllib.request.urlopen(request, timeout=10.0) as response:
				result = json.loads(response.read().decode("utf-8"))
			if not isinstance(result, dict):
				raise ValueError("OIDC token response was not a JSON object")
			return result
		except HTTPException:
			raise
		except Exception as error:
			raise HTTPException(
				status_code=502,
				detail=f"OIDC token exchange failed: {error}",
			)

	@app.post("/api/auth/callback")
	def oidc_callback(request: OidcCallbackRequest) -> dict[str, object]:
		if not oidcClientId or not oidcRedirectUri:
			raise HTTPException(status_code=503, detail="OIDC client is not configured")
		return exchange_oidc_token({
			"grant_type": "authorization_code",
			"client_id": oidcClientId,
			"redirect_uri": oidcRedirectUri,
			"code": request.code,
			"code_verifier": request.codeVerifier,
		})

	@app.post("/api/auth/refresh")
	def oidc_refresh(request: RefreshRequest) -> dict[str, object]:
		if not oidcClientId:
			raise HTTPException(status_code=503, detail="OIDC client is not configured")
		return exchange_oidc_token({
			"grant_type": "refresh_token",
			"client_id": oidcClientId,
			"refresh_token": request.refreshToken,
		})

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

		result = gateAssignment.assign(
			request.flightNumber,
			gateId,
			datetime.now(timezone.utc),
		)
		if result is not AssignmentResult.ACCEPTED:
			raise HTTPException(
				status_code=409,
				detail="Gate is unavailable or notification failed",
			)
		return {
			"status": result.value,
			"flightNumber": request.flightNumber,
			"gateId": gateId,
		}

	@app.post("/api/notifications/{notificationId}/acknowledge")
	def acknowledge_notification(
		notificationId: str,
		request: AcknowledgementRequest,
		authorization: str | None = Header(default=None),
	) -> dict[str, str | bool | int]:
		requireMutationAuthorization("grounds_crew", authorization)
		if request.crewId < 1:
			raise HTTPException(status_code=422, detail="Crew ID must be positive")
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
	def get_notifications() -> list[dict[str, object]]:
		if regulator.repository is not None:
			updates = regulator.repository.getGateUpdates()
		else:
			updates = tuple(regulator.gateUpdates)
		acknowledged = (
			set(regulator.repository.getAcknowledgedNotifications())
			if regulator.repository is not None
			else acknowledgedNotifications
		)
		return [
			{
				"notificationId": update.updateId,
				"flightNumber": update.flightId,
				"terminal": update.terminal,
				"gateId": update.gateId,
				"eta": update.eta,
				"sentAt": update.timestamp,
				"status": update.status.value,
				"acknowledged": update.updateId in acknowledged,
			}
			for update in updates
		]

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
		groundCrewReadiness[crewId] = True
		if regulator.repository is not None:
			regulator.repository.saveGroundsCrewReadiness(
				crewId,
				request.checklist,
				datetime.now(timezone.utc),
			)
		return {
			"crewId": crewId,
			"ready": True,
		}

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

	@app.post("/api/flight-deck/{flightId}/ready")
	def record_flight_deck_ready(
		flightId: str,
	) -> dict[str, str | bool]:
		if flightId not in regulator.flights:
			raise HTTPException(status_code=404, detail="Flight not found")
		flightDeckReadiness.add(flightId)
		return {"flightNumber": flightId, "ready": True}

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


app = create_app(
	gates=[
		Gate("A1", GateStatus.AVAILABLE, "1"),
		Gate("B2", GateStatus.AVAILABLE, "2"),
		Gate("C3", GateStatus.AVAILABLE, "3"),
	]
	if os.getenv("GATE_DEMO_MODE") == "1"
	else [],
	flights=[
		Flight(
			flightNumber="WL101",
			origin="SLC",
			scheduledArrival=datetime.now(timezone.utc) + timedelta(minutes=30),
			scheduledDeparture=datetime.now(timezone.utc) + timedelta(hours=2),
			airline="Westlake",
			destination="DEN",
		),
	]
	if os.getenv("GATE_DEMO_MODE") == "1"
	else [],
	repository=create_configured_repository(),
	apiToken=os.getenv("GATE_API_TOKEN"),
	jwtSecret=os.getenv("GATE_JWT_SECRET"),
	jwtPublicKey=load_oidc_public_key(),
	jwtIssuer=os.getenv("GATE_JWT_ISSUER"),
	jwtAudience=os.getenv("GATE_JWT_AUDIENCE"),
	oidcAuthorizationEndpoint=os.getenv("GATE_OIDC_AUTHORIZATION_ENDPOINT"),
	oidcTokenEndpoint=os.getenv("GATE_OIDC_TOKEN_ENDPOINT"),
	oidcClientId=os.getenv("GATE_OIDC_CLIENT_ID"),
	oidcRedirectUri=os.getenv("GATE_OIDC_REDIRECT_URI"),
	oidcScope=os.getenv("GATE_OIDC_SCOPE", "openid profile email"),
	apiTokens={
		"flight_control": os.getenv("FLIGHT_CONTROL_API_TOKEN"),
		"grounds_crew": os.getenv("GROUNDS_CREW_API_TOKEN"),
		"schedule_system": os.getenv("SCHEDULE_SYSTEM_API_TOKEN"),
	}
	if os.getenv("FLIGHT_CONTROL_API_TOKEN")
	or os.getenv("GROUNDS_CREW_API_TOKEN")
	or os.getenv("SCHEDULE_SYSTEM_API_TOKEN")
	else None,
)
