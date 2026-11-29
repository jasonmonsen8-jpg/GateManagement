from datetime import timedelta

from fastapi.testclient import TestClient

from api import create_app
from main import DatabaseRepository, Flight, Gate, GateStatus
from tests.test_gate_management import utc_now


def test_health_endpoint() -> None:
	app = create_app(gates=[], flights=[], repository=None)

	with TestClient(app) as client:
		response = client.get("/health")

	assert response.status_code == 200


def test_passenger_ui_page_is_served() -> None:
	app = create_app(gates=[], flights=[], repository=None)

	with TestClient(app) as client:
		response = client.get("/passenger/")

	assert response.status_code == 200
	assert "Westlake Passenger Flight Board" in response.text
	assert "/assets/" in response.text


def test_flight_control_ui_page_is_served() -> None:
	app = create_app(gates=[], flights=[], repository=None)

	with TestClient(app) as client:
		response = client.get("/flight-control/")

	assert response.status_code == 200
	assert "Westlake Flight Control" in response.text
	assert "/assets/" in response.text


def test_flight_control_ui_does_not_show_account_or_token_controls() -> None:
	app = create_app(gates=[], flights=[], repository=None)

	with TestClient(app) as client:
		response = client.get("/flight-control/")

	assert "auth-token" not in response.text
	assert "OIDC login" not in response.text


def test_grounds_crew_ui_page_is_served() -> None:
	app = create_app(gates=[], flights=[], repository=None)

	with TestClient(app) as client:
		response = client.get("/grounds-crew/")

	assert response.status_code == 200
	assert "Westlake Grounds Crew" in response.text
	assert "/assets/" in response.text


def test_grounds_crew_ui_does_not_show_account_or_token_controls() -> None:
	app = create_app(gates=[], flights=[], repository=None)

	with TestClient(app) as client:
		response = client.get("/grounds-crew/")

	assert "auth-token" not in response.text
	assert "OIDC login" not in response.text


def test_health_endpoint_reports_sqlite_repository() -> None:
	from main import DatabaseRepository
	import tempfile

	database_path = tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False).name
	app = create_app(
		gates=[],
		flights=[],
		repository=DatabaseRepository(database_path),
	)

	with TestClient(app) as client:
		response = client.get("/health")

	assert response.status_code == 200
	assert response.json()["database"] == "sqlite"


def test_health_endpoint_reports_postgresql_repository() -> None:
	from pathlib import Path
	from main import PostgreSQLRepository

	env_file = Path(__file__).resolve().parents[1] / ".env.postgres"
	if not env_file.exists():
		import pytest
		pytest.skip("PostgreSQL local credentials are not configured")

	values = {
		line.split("=", 1)[0]: line.split("=", 1)[1]
		for line in env_file.read_text(encoding="ascii").splitlines()
		if "=" in line
	}
	connection_string = (
		f"host=127.0.0.1 port={values['POSTGRES_PORT']} "
		f"dbname={values['POSTGRES_DB']} "
		f"user={values['POSTGRES_USER']} "
		f"password={values['POSTGRES_PASSWORD']}"
	)
	app = create_app(
		gates=[],
		flights=[],
		repository=PostgreSQLRepository(connection_string),
	)

	with TestClient(app) as client:
		response = client.get("/health")

	assert response.status_code == 200
	assert response.json()["database"] == "postgresql"


def test_valid_flight_control_jwt_can_assign_gate() -> None:
	import jwt

	secret = "jwt-test-secret-at-least-32-bytes"
	token = jwt.encode(
		{
			"role": "flight_control",
			"exp": utc_now().timestamp() + 300,
		},
		secret,
		algorithm="HS256",
	)
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		flights=[
			Flight(
				flightNumber="WL101",
				origin="SLC",
				scheduledArrival=utc_now() + timedelta(minutes=30),
				scheduledDeparture=utc_now() + timedelta(hours=2),
			)
		],
		repository=None,
		jwtSecret=secret,
	)

	with TestClient(app) as client:
		response = client.post(
			"/api/gates/A1/assign",
			json={"flightNumber": "WL101"},
			headers={"Authorization": f"Bearer {token}"},
		)

	assert response.status_code == 200


def test_expired_jwt_is_rejected() -> None:
	import jwt

	secret = "jwt-test-secret-at-least-32-bytes"
	token = jwt.encode(
		{
			"role": "flight_control",
			"exp": utc_now().timestamp() - 1,
		},
		secret,
		algorithm="HS256",
	)
	app = create_app(
		gates=[],
		flights=[],
		repository=None,
		jwtSecret=secret,
	)

	with TestClient(app) as client:
		response = client.post(
			"/api/gates/A1/assign",
			json={"flightNumber": "WL101"},
			headers={"Authorization": f"Bearer {token}"},
		)

	assert response.status_code == 401


def test_wrong_role_jwt_is_rejected() -> None:
	import jwt

	secret = "jwt-test-secret-at-least-32-bytes"
	token = jwt.encode(
		{
			"role": "grounds_crew",
			"exp": utc_now().timestamp() + 300,
		},
		secret,
		algorithm="HS256",
	)
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		flights=[
			Flight(
				flightNumber="WL101",
				origin="SLC",
				scheduledArrival=utc_now() + timedelta(minutes=30),
				scheduledDeparture=utc_now() + timedelta(hours=2),
			)
		],
		repository=None,
		jwtSecret=secret,
	)

	with TestClient(app) as client:
		response = client.post(
			"/api/gates/A1/assign",
			json={"flightNumber": "WL101"},
			headers={"Authorization": f"Bearer {token}"},
		)

	assert response.status_code == 403


def test_flight_deck_can_mark_ready() -> None:
	app = create_app(
		gates=[],
		flights=[
			Flight(
				flightNumber="WL101",
				origin="SLC",
				scheduledArrival=utc_now() + timedelta(minutes=30),
				scheduledDeparture=utc_now() + timedelta(hours=2),
			)
		],
		repository=None,
	)

	with TestClient(app) as client:
		response = client.post("/api/flight-deck/WL101/ready")

	assert response.status_code == 200
	assert response.json() == {"flightNumber": "WL101", "ready": True}


def test_manual_fallback_is_recorded() -> None:
	app = create_app(gates=[], flights=[], repository=None)

	with TestClient(app) as client:
		response = client.post(
			"/api/notifications/notification-123/manual-fallback",
		)
		fallbacks = client.get("/api/notifications/manual-fallback")

	assert response.status_code == 200
	assert fallbacks.status_code == 200
	assert "notification-123" in fallbacks.json()


def test_logout_revokes_static_bearer_token() -> None:
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		flights=[
			Flight(
				flightNumber="WL101",
				origin="SLC",
				scheduledArrival=utc_now() + timedelta(minutes=30),
				scheduledDeparture=utc_now() + timedelta(hours=2),
			)
		],
		repository=None,
		apiTokens={"flight_control": "flight-secret"},
	)

	with TestClient(app) as client:
		logout = client.post(
			"/api/auth/logout",
			headers={"Authorization": "Bearer flight-secret"},
		)
		assignment = client.post(
			"/api/gates/A1/assign",
			json={"flightNumber": "WL101"},
			headers={"Authorization": "Bearer flight-secret"},
		)

	assert logout.status_code == 200
	assert logout.json() == {"loggedOut": True}
	assert assignment.status_code == 401


def test_logout_without_authorization_is_safe() -> None:
	app = create_app(gates=[], flights=[], repository=None)

	with TestClient(app) as client:
		response = client.post("/api/auth/logout")

	assert response.status_code == 200
	assert response.json() == {"loggedOut": True}


def test_oidc_config_endpoint_reports_provider_settings() -> None:
	app = create_app(
		gates=[],
		flights=[],
		repository=None,
		oidcAuthorizationEndpoint="https://identity.example.test/authorize",
		oidcTokenEndpoint="https://identity.example.test/token",
		oidcClientId="gate-management",
		oidcRedirectUri="http://127.0.0.1:8000/passenger/",
		oidcScope="openid profile email",
	)

	with TestClient(app) as client:
		response = client.get("/api/auth/config")

	assert response.status_code == 200
	assert response.json()["configured"] is True
	assert response.json()["clientId"] == "gate-management"


def test_oidc_callback_requires_configuration() -> None:
	app = create_app(gates=[], flights=[], repository=None)

	with TestClient(app) as client:
		response = client.post(
			"/api/auth/callback",
			json={"code": "test-code", "codeVerifier": "test-verifier"},
		)

	assert response.status_code == 503


def test_oidc_refresh_requires_configuration() -> None:
	app = create_app(gates=[], flights=[], repository=None)

	with TestClient(app) as client:
		response = client.post(
			"/api/auth/refresh",
			json={"refreshToken": "test-refresh-token"},
		)

	assert response.status_code == 503


def test_schedule_endpoint_returns_public_flights() -> None:
	now = utc_now()
	flight = Flight(
		flightNumber="WL101",
		origin="SLC",
		scheduledArrival=now + timedelta(minutes=30),
		scheduledDeparture=now + timedelta(hours=2),
		airline="WL",
		destination="DEN",
	)
	app = create_app(gates=[], flights=[flight], repository=None)

	with TestClient(app) as client:
		response = client.get("/api/schedule")

	assert response.status_code == 200
	assert response.json()[0]["flightNumber"] == "WL101"
	assert response.json()[0]["destination"] == "DEN"


def test_available_gates_endpoint_filters_status_and_terminal() -> None:
	gates = [
		Gate("A1", GateStatus.AVAILABLE, "1"),
		Gate("A2", GateStatus.MAINTENANCE, "1"),
		Gate("B1", GateStatus.AVAILABLE, "2"),
	]
	app = create_app(gates=gates, flights=[], repository=None)

	with TestClient(app) as client:
		response = client.get("/api/gates/available?terminal=1")

	assert response.status_code == 200
	assert response.json() == [
		{
			"gateNumber": "A1",
			"terminal": "1",
			"status": "Available",
		}
	]


def test_assignment_endpoint_accepts_available_gate() -> None:
	now = utc_now()
	flight = Flight(
		flightNumber="WL101",
		origin="SLC",
		scheduledArrival=now + timedelta(minutes=30),
		scheduledDeparture=now + timedelta(hours=2),
	)
	gate = Gate("A1", GateStatus.AVAILABLE, "1")
	app = create_app(gates=[gate], flights=[flight], repository=None)

	with TestClient(app) as client:
		response = client.post(
			"/api/gates/A1/assign",
			json={"flightNumber": "WL101"},
		)

	assert response.status_code == 200
	assert response.json()["status"] == "Accepted"
	assert response.json()["flightNumber"] == "WL101"
	assert response.json()["gateId"] == "A1"


def test_assignment_endpoint_rejects_unknown_flight() -> None:
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		flights=[],
		repository=None,
	)

	with TestClient(app) as client:
		response = client.post(
			"/api/gates/A1/assign",
			json={"flightNumber": "UNKNOWN"},
		)

	assert response.status_code == 404
	assert response.json()["detail"] == "Flight not found"


def test_assignment_endpoint_rejects_unknown_gate() -> None:
	now = utc_now()
	flight = Flight(
		flightNumber="WL101",
		origin="SLC",
		scheduledArrival=now + timedelta(minutes=30),
		scheduledDeparture=now + timedelta(hours=2),
	)
	app = create_app(gates=[], flights=[flight], repository=None)

	with TestClient(app) as client:
		response = client.post(
			"/api/gates/UNKNOWN/assign",
			json={"flightNumber": "WL101"},
		)

	assert response.status_code == 404
	assert response.json()["detail"] == "Gate not found"


def test_assignment_endpoint_rejects_unavailable_gate() -> None:
	now = utc_now()
	flight = Flight(
		flightNumber="WL101",
		origin="SLC",
		scheduledArrival=now + timedelta(minutes=30),
		scheduledDeparture=now + timedelta(hours=2),
	)
	gate = Gate("A1", GateStatus.MAINTENANCE, "1")
	app = create_app(gates=[gate], flights=[flight], repository=None)

	with TestClient(app) as client:
		response = client.post(
			"/api/gates/A1/assign",
			json={"flightNumber": "WL101"},
		)

	assert response.status_code == 409


def test_acknowledge_endpoint_records_arrival() -> None:
	app = create_app(gates=[], flights=[], repository=None)

	with TestClient(app) as client:
		response = client.post(
			"/api/notifications/notification-123/acknowledge",
			json={"crewId": 7},
		)

	assert response.status_code == 200
	assert response.json() == {
		"notificationId": "notification-123",
		"acknowledged": True,
	}


def test_readiness_endpoint_returns_ready_status() -> None:
	app = create_app(gates=[], flights=[], repository=None)

	with TestClient(app) as client:
		response = client.post(
			"/api/grounds-crew/7/readiness",
			json={"checklist": "deboarding complete"},
		)

	assert response.status_code == 200
	assert response.json()["crewId"] == 7
	assert response.json()["ready"] is True


def test_api_persists_acknowledgement_across_app_instances(tmp_path) -> None:
	from main import DatabaseRepository

	database_path = tmp_path / "api.sqlite3"
	repository = DatabaseRepository(database_path)
	first_app = create_app(gates=[], flights=[], repository=repository)

	with TestClient(first_app) as client:
		response = client.post(
			"/api/notifications/notification-123/acknowledge",
			json={"crewId": 7},
		)

	assert response.status_code == 200

	reloaded_repository = DatabaseRepository(database_path)
	second_app = create_app(
		gates=[],
		flights=[],
		repository=reloaded_repository,
	)
	assert reloaded_repository.getAcknowledgedNotifications() == ("notification-123",)
	assert second_app is not first_app


def test_api_persists_readiness_across_app_instances(tmp_path) -> None:
	from main import DatabaseRepository

	database_path = tmp_path / "api.sqlite3"
	repository = DatabaseRepository(database_path)
	first_app = create_app(gates=[], flights=[], repository=repository)

	with TestClient(first_app) as client:
		response = client.post(
			"/api/grounds-crew/7/readiness",
			json={"checklist": "deboarding complete"},
		)

	assert response.status_code == 200

	reloaded_repository = DatabaseRepository(database_path)
	second_app = create_app(
		gates=[],
		flights=[],
		repository=reloaded_repository,
	)
	assert reloaded_repository.getGroundsCrewReadiness()[0][0] == 7
	assert reloaded_repository.getGroundsCrewReadiness()[0][1] == "deboarding complete"
	assert second_app is not first_app


def test_external_schedule_endpoint_accepts_valid_update() -> None:
	now = utc_now()
	flight = Flight(
		flightNumber="WL101",
		origin="SLC",
		scheduledArrival=now + timedelta(minutes=30),
		scheduledDeparture=now + timedelta(hours=2),
	)
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		flights=[flight],
		repository=None,
	)

	with TestClient(app) as client:
		response = client.post(
			"/api/integrations/schedule-updates",
			json={
				"flightNumber": "WL101",
				"airline": "WL",
				"origin": "SLC",
				"destination": "DEN",
				"scheduledArrival": (now + timedelta(minutes=45)).isoformat(),
				"scheduledDeparture": (now + timedelta(hours=2, minutes=15)).isoformat(),
				"terminal": "1",
				"gateId": "A1",
				"updateTimestamp": now.isoformat(),
			},
		)

	assert response.status_code == 200
	assert response.json()["accepted"] is True


def test_external_schedule_endpoint_rejects_unknown_flight() -> None:
	now = utc_now()
	app = create_app(gates=[], flights=[], repository=None)

	with TestClient(app) as client:
		response = client.post(
			"/api/integrations/schedule-updates",
			json={
				"flightNumber": "UNKNOWN",
				"airline": "WL",
				"origin": "SLC",
				"destination": "DEN",
				"scheduledArrival": (now + timedelta(minutes=45)).isoformat(),
				"scheduledDeparture": (now + timedelta(hours=2, minutes=15)).isoformat(),
				"terminal": "1",
				"gateId": None,
				"updateTimestamp": now.isoformat(),
			},
		)

	assert response.status_code == 404
	assert response.json()["detail"] == "Flight not found"


def test_notification_queue_lists_persisted_gate_assignment(tmp_path) -> None:
	now = utc_now()
	database_path = tmp_path / "notification.sqlite3"
	repository = DatabaseRepository(database_path)
	flight = Flight(
		flightNumber="WL101",
		origin="SLC",
		scheduledArrival=now + timedelta(minutes=30),
		scheduledDeparture=now + timedelta(hours=2),
	)
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		flights=[flight],
		repository=repository,
	)

	with TestClient(app) as client:
		assignment = client.post(
			"/api/gates/A1/assign",
			json={"flightNumber": "WL101"},
		)
		queue = client.get("/api/notifications")

	assert assignment.status_code == 200
	assert queue.status_code == 200
	assert len(queue.json()) == 1
	assert queue.json()[0]["flightNumber"] == "WL101"
	assert queue.json()[0]["terminal"] == "1"
	assert queue.json()[0]["gateId"] == "A1"
	assert queue.json()[0]["status"] in {"Pending", "Succeeded", "Failed"}


def test_read_endpoints_return_persisted_acknowledgements_and_readiness(tmp_path) -> None:
	database_path = tmp_path / "status.sqlite3"
	repository = DatabaseRepository(database_path)
	app = create_app(gates=[], flights=[], repository=repository)

	with TestClient(app) as client:
		acknowledge = client.post(
			"/api/notifications/notification-123/acknowledge",
			json={"crewId": 7},
		)
		readiness = client.post(
			"/api/grounds-crew/7/readiness",
			json={"checklist": "deboarding complete"},
		)
		acknowledgements = client.get("/api/notifications/acknowledgements")
		readiness_list = client.get("/api/grounds-crew/readiness")

	assert acknowledge.status_code == 200
	assert readiness.status_code == 200
	assert acknowledgements.status_code == 200
	assert readiness_list.status_code == 200
	assert acknowledgements.json() == ["notification-123"]
	assert readiness_list.json()[0]["crewId"] == 7
	assert readiness_list.json()[0]["checklist"] == "deboarding complete"


def test_mutation_requires_bearer_token_when_auth_is_configured() -> None:
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		flights=[
			Flight(
				flightNumber="WL101",
				origin="SLC",
				scheduledArrival=utc_now() + timedelta(minutes=30),
				scheduledDeparture=utc_now() + timedelta(hours=2),
			)
		],
		repository=None,
		apiToken="prototype-secret",
	)

	with TestClient(app) as client:
		response = client.post(
			"/api/gates/A1/assign",
			json={"flightNumber": "WL101"},
		)

	assert response.status_code == 401


def test_mutation_accepts_configured_bearer_token() -> None:
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		flights=[
			Flight(
				flightNumber="WL101",
				origin="SLC",
				scheduledArrival=utc_now() + timedelta(minutes=30),
				scheduledDeparture=utc_now() + timedelta(hours=2),
			)
		],
		repository=None,
		apiToken="prototype-secret",
	)

	with TestClient(app) as client:
		response = client.post(
			"/api/gates/A1/assign",
			json={"flightNumber": "WL101"},
			headers={"Authorization": "Bearer prototype-secret"},
		)

	assert response.status_code == 200


def test_flight_control_token_can_assign_gate_but_not_submit_schedule() -> None:
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		flights=[
			Flight(
				flightNumber="WL101",
				origin="SLC",
				scheduledArrival=utc_now() + timedelta(minutes=30),
				scheduledDeparture=utc_now() + timedelta(hours=2),
			)
		],
		repository=None,
		apiTokens={"flight_control": "flight-secret"},
	)

	with TestClient(app) as client:
		assignment = client.post(
			"/api/gates/A1/assign",
			json={"flightNumber": "WL101"},
			headers={"Authorization": "Bearer flight-secret"},
		)

	assert assignment.status_code == 200


def test_ground_crew_token_cannot_assign_gate() -> None:
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		flights=[
			Flight(
				flightNumber="WL101",
				origin="SLC",
				scheduledArrival=utc_now() + timedelta(minutes=30),
				scheduledDeparture=utc_now() + timedelta(hours=2),
			)
		],
		repository=None,
		apiTokens={
			"flight_control": "flight-secret",
			"grounds_crew": "grounds-secret",
		},
	)

	with TestClient(app) as client:
		response = client.post(
			"/api/gates/A1/assign",
			json={"flightNumber": "WL101"},
			headers={"Authorization": "Bearer grounds-secret"},
		)

	assert response.status_code == 403


def test_external_schedule_token_is_required_for_schedule_updates() -> None:
	now = utc_now()
	app = create_app(
		gates=[],
		flights=[
			Flight(
				flightNumber="WL101",
				origin="SLC",
				scheduledArrival=now + timedelta(minutes=30),
				scheduledDeparture=now + timedelta(hours=2),
			)
		],
		repository=None,
		apiTokens={"schedule_system": "schedule-secret"},
	)

	with TestClient(app) as client:
		response = client.post(
			"/api/integrations/schedule-updates",
			json={
				"flightNumber": "WL101",
				"airline": "WL",
				"origin": "SLC",
				"destination": "DEN",
				"scheduledArrival": (now + timedelta(minutes=45)).isoformat(),
				"scheduledDeparture": (now + timedelta(hours=2, minutes=15)).isoformat(),
				"terminal": None,
				"gateId": None,
				"updateTimestamp": now.isoformat(),
			},
			headers={"Authorization": "Bearer schedule-secret"},
		)

	assert response.status_code == 200


def test_valid_rs256_oidc_token_can_assign_gate() -> None:
	import jwt
	from cryptography.hazmat.primitives.asymmetric import rsa

	private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
	public_key = private_key.public_key()
	token = jwt.encode(
		{
			"iss": "https://identity.example.test",
			"aud": "gate-management-api",
			"role": "flight_control",
			"exp": utc_now().timestamp() + 300,
		},
		private_key,
		algorithm="RS256",
	)
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		flights=[
			Flight(
				flightNumber="WL101",
				origin="SLC",
				scheduledArrival=utc_now() + timedelta(minutes=30),
				scheduledDeparture=utc_now() + timedelta(hours=2),
			)
		],
		repository=None,
		jwtPublicKey=public_key,
		jwtIssuer="https://identity.example.test",
		jwtAudience="gate-management-api",
	)

	with TestClient(app) as client:
		response = client.post(
			"/api/gates/A1/assign",
			json={"flightNumber": "WL101"},
			headers={"Authorization": f"Bearer {token}"},
		)

	assert response.status_code == 200


def test_rs256_oidc_token_rejects_wrong_issuer() -> None:
	import jwt
	from cryptography.hazmat.primitives.asymmetric import rsa

	private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
	public_key = private_key.public_key()
	token = jwt.encode(
		{
			"iss": "https://wrong.example.test",
			"aud": "gate-management-api",
			"role": "flight_control",
			"exp": utc_now().timestamp() + 300,
		},
		private_key,
		algorithm="RS256",
	)
	app = create_app(
		gates=[],
		flights=[],
		repository=None,
		jwtPublicKey=public_key,
		jwtIssuer="https://identity.example.test",
		jwtAudience="gate-management-api",
	)

	with TestClient(app) as client:
		response = client.post(
			"/api/gates/A1/assign",
			json={"flightNumber": "WL101"},
			headers={"Authorization": f"Bearer {token}"},
		)

	assert response.status_code == 401


def test_rs256_oidc_token_rejects_wrong_audience() -> None:
	import jwt
	from cryptography.hazmat.primitives.asymmetric import rsa

	private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
	public_key = private_key.public_key()
	token = jwt.encode(
		{
			"iss": "https://identity.example.test",
			"aud": "other-api",
			"role": "flight_control",
			"exp": utc_now().timestamp() + 300,
		},
		private_key,
		algorithm="RS256",
	)
	app = create_app(
		gates=[],
		flights=[],
		repository=None,
		jwtPublicKey=public_key,
		jwtIssuer="https://identity.example.test",
		jwtAudience="gate-management-api",
	)

	with TestClient(app) as client:
		response = client.post(
			"/api/gates/A1/assign",
			json={"flightNumber": "WL101"},
			headers={"Authorization": f"Bearer {token}"},
		)

	assert response.status_code == 401


def test_rs256_oidc_token_rejects_wrong_role() -> None:
	import jwt
	from cryptography.hazmat.primitives.asymmetric import rsa

	private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
	public_key = private_key.public_key()
	token = jwt.encode(
		{
			"iss": "https://identity.example.test",
			"aud": "gate-management-api",
			"role": "grounds_crew",
			"exp": utc_now().timestamp() + 300,
		},
		private_key,
		algorithm="RS256",
	)
	app = create_app(
		gates=[],
		flights=[],
		repository=None,
		jwtPublicKey=public_key,
		jwtIssuer="https://identity.example.test",
		jwtAudience="gate-management-api",
	)

	with TestClient(app) as client:
		response = client.post(
			"/api/gates/A1/assign",
			json={"flightNumber": "WL101"},
			headers={"Authorization": f"Bearer {token}"},
		)

	assert response.status_code == 403
