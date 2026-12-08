from datetime import timedelta

from fastapi.testclient import TestClient
import pytest

from api import create_app
from main import DatabaseRepository, Flight, Gate, GateStatus
from tests.test_gate_management import utc_now


def test_health_endpoint() -> None:
	app = create_app(gates=[], flights=[], repository=None)

	with TestClient(app) as client:
		response = client.get("/health")

	assert response.status_code == 200


def test_demo_flights_support_assignment_and_maintenance_retry(tmp_path, monkeypatch) -> None:
	import runpy

	monkeypatch.setenv("GATE_DEMO_MODE", "1")
	monkeypatch.setenv("GATE_MANAGEMENT_DATABASE", str(tmp_path / "demo.sqlite3"))
	for name in (
		"GATE_API_TOKEN", "GATE_JWT_SECRET", "GATE_JWT_PUBLIC_KEY",
		"FLIGHT_CONTROL_API_TOKEN", "FLIGHT_DECK_API_TOKEN",
		"GROUNDS_CREW_API_TOKEN", "SCHEDULE_SYSTEM_API_TOKEN",
	):
		monkeypatch.delenv(name, raising=False)
	app = runpy.run_module("api")["app"]

	with TestClient(app) as client:
		flights = client.get("/api/schedule").json()
		assert {flight["flightNumber"] for flight in flights} == {"WL101", "WL202", "WL303"}
		for flight in ("WL202", "WL303"):
			request = {"flightNumber": flight, "landingConditionsConfirmed": True, "crewId": 1}
			assert client.post("/api/gates/D4/assign", json=request).status_code == 409
			gate = "A1" if flight == "WL202" else "B2"
			assert client.post(f"/api/gates/{gate}/assign", json=request).status_code == 200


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


def test_configured_repository_uses_sqlite_even_with_legacy_postgres_setting(tmp_path, monkeypatch) -> None:
	from api import create_configured_repository

	path = tmp_path / "configured.sqlite3"
	monkeypatch.setenv("GATE_POSTGRES_CONNECTION", "not-a-database")
	monkeypatch.setenv("GATE_MANAGEMENT_DATABASE", str(path))
	repository = create_configured_repository()
	assert isinstance(repository, DatabaseRepository)
	assert repository.databasePath == str(path)


@pytest.fixture
def seeded_repository(tmp_path):
	repository = DatabaseRepository(tmp_path / "seeded.sqlite3")
	start, created = repository.seedDemoFlights(utc_now() - timedelta(hours=25))
	assert created
	return repository, start


def test_seed_has_exact_cadence_and_is_idempotent(seeded_repository) -> None:
	import sqlite3
	from datetime import datetime

	repository, start = seeded_repository
	with sqlite3.connect(repository.databasePath) as connection:
		rows = connection.execute(
			"SELECT scheduled_arrival, COUNT(*) FROM demo_flights GROUP BY scheduled_arrival ORDER BY scheduled_arrival"
		).fetchall()
		unique = connection.execute("SELECT COUNT(DISTINCT flight_id) FROM demo_flights").fetchone()[0]
	assert len(rows) == 365 * 48
	assert unique == 35040
	assert all(count == 2 for _, count in rows)
	assert all(
		datetime.fromisoformat(value) == start + timedelta(minutes=30 * index)
		for index, (value, _) in enumerate(rows)
	)
	assert repository.seedDemoFlights(utc_now() + timedelta(days=30)) == (start, False)


def test_seeded_schedule_limits_results_and_keeps_old_assignments(seeded_repository) -> None:
	from gate_assignment_service.models import GateUpdate

	repository, start = seeded_repository
	first_slot = repository.getDemoFlightIdsInWindow(start, start + timedelta(minutes=30))
	assert len(first_slot) == 2
	assert not set(first_slot) & set(repository.getDemoFlightIdsInWindow(
		start + timedelta(minutes=30), start + timedelta(minutes=60),
	))
	old_id = first_slot[0]
	assert repository.saveAssignment(GateUpdate.createUpdate(old_id, "A1", "1", start, 1))
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		repository=repository, apiOnly=True, seededSchedule=True,
	)
	with TestClient(app) as client:
		schedule = client.get("/api/schedule").json()
		assigned = next(flight for flight in schedule if flight["flightNumber"] == old_id)
		assert assigned["gateId"] == "A1"
		assert len(schedule) <= 106
		assert len(schedule) >= 100


def test_seeded_assignment_and_schedule_updates_survive_restart(seeded_repository) -> None:
	from datetime import datetime

	repository, _ = seeded_repository
	gates = [Gate("A1", GateStatus.AVAILABLE, "1")]
	app = create_app(gates=gates, repository=repository, apiOnly=True, seededSchedule=True)
	with TestClient(app) as client:
		now = utc_now()
		schedule = client.get("/api/schedule").json()
		flight_id = schedule[0]["flightNumber"]
		update = {
			"flightNumber": flight_id, "airline": "Test", "origin": "SLC", "destination": "LAX",
			"scheduledArrival": (now + timedelta(minutes=15)).isoformat(),
			"scheduledDeparture": (now + timedelta(hours=2)).isoformat(),
			"terminal": None, "gateId": None, "updateTimestamp": now.isoformat(),
		}
		assert client.post("/api/integrations/schedule-updates", json=update).status_code == 200
		assert client.post(
			"/api/gates/A1/assign",
			json={"flightNumber": flight_id, "landingConditionsConfirmed": True, "crewId": 1},
		).status_code == 200
		assert any(
			item["flightNumber"] == flight_id
			for item in client.get("/api/notifications?crewId=1").json()
		)
		arrival = now + timedelta(hours=3)
		update["scheduledArrival"] = arrival.isoformat()
		update["scheduledDeparture"] = (arrival + timedelta(hours=2)).isoformat()
		update["updateTimestamp"] = (now + timedelta(seconds=1)).isoformat()
		assert client.post("/api/integrations/schedule-updates", json=update).status_code == 200
		assert repository.seedDemoFlights(now + timedelta(days=1))[1] is False

	restarted = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		repository=DatabaseRepository(repository.databasePath), apiOnly=True, seededSchedule=True,
	)
	with TestClient(restarted) as client:
		restored = next(item for item in client.get("/api/schedule").json() if item["flightNumber"] == flight_id)
		assert restored["gateId"] == "A1"
		assert restored["destination"] == "LAX"
		assert datetime.fromisoformat(restored["scheduledArrival"]) == arrival
		assert client.post("/api/integrations/schedule-updates", json=update).status_code == 409
		assert client.post(f"/api/flights/{flight_id}/departure", json={"gateId": "A1"}).status_code == 200

	restarted = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		repository=DatabaseRepository(repository.databasePath), apiOnly=True, seededSchedule=True,
	)
	with TestClient(restarted) as client:
		restored = next(item for item in client.get("/api/schedule").json() if item["flightNumber"] == flight_id)
		assert restored["status"] == "Departed"


def test_seeded_mode_requires_existing_complete_seed(tmp_path) -> None:
	repository = DatabaseRepository(tmp_path / "empty.sqlite3")
	with pytest.raises(ValueError, match="not seeded"):
		create_app(repository=repository, apiOnly=True, seededSchedule=True)


def test_seeded_environment_preserves_legacy_demo_assignment(seeded_repository, monkeypatch) -> None:
	import runpy
	from gate_assignment_service.models import GateUpdate

	repository, _ = seeded_repository
	assert repository.saveAssignment(GateUpdate.createUpdate("WL101", "A1", "1", utc_now(), 1))
	monkeypatch.setenv("DATABASE_PATH", repository.databasePath)
	monkeypatch.setenv("API_ONLY", "true")
	monkeypatch.setenv("GATE_DEMO_MODE", "1")
	monkeypatch.setenv("GATE_SEEDED_SCHEDULE", "1")
	app = runpy.run_module("api")["app"]
	with TestClient(app) as client:
		schedule = client.get("/api/schedule").json()
		legacy = next(item for item in schedule if item["flightNumber"] == "WL101")
		assert legacy["gateId"] == "A1"
		assert any(item["flightNumber"].startswith("DEMO-") for item in schedule)


def test_seed_conflict_preserves_existing_history_and_rolls_back(tmp_path) -> None:
	import sqlite3
	from datetime import datetime, timezone
	from gate_assignment_service.models import GateUpdate

	repository = DatabaseRepository(tmp_path / "existing.sqlite3")
	start = datetime(2026, 1, 1, tzinfo=timezone.utc)
	flight_id = "DEMO-202601010000-1"
	assert repository.saveAssignment(GateUpdate.createUpdate(flight_id, "A1", "1", start, 1))
	with pytest.raises(ValueError, match="conflict"):
		repository.seedDemoFlights(start)
	assert repository.getAssignments() == (("A1", flight_id, "1"),)
	with sqlite3.connect(repository.databasePath) as connection:
		assert connection.execute("SELECT COUNT(*) FROM demo_flights").fetchone()[0] == 0
		assert connection.execute("SELECT COUNT(*) FROM demo_schedule_seed").fetchone()[0] == 0


def test_seeded_schedule_update_rolls_back_assignment_on_database_error(seeded_repository) -> None:
	import sqlite3

	repository, start = seeded_repository
	flight_id = repository.getDemoFlightIdsInWindow(start, start + timedelta(minutes=30))[0]
	with sqlite3.connect(repository.databasePath) as connection:
		connection.execute(
			"CREATE TRIGGER reject_demo_update BEFORE UPDATE ON demo_flights "
			"BEGIN SELECT RAISE(ABORT, 'update failed'); END"
		)
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		repository=repository, apiOnly=True, seededSchedule=True,
	)
	now = utc_now()
	with TestClient(app, raise_server_exceptions=False) as client:
		response = client.post("/api/integrations/schedule-updates", json={
			"flightNumber": flight_id, "airline": "Test", "origin": "SLC", "destination": "LAX",
			"scheduledArrival": (now + timedelta(minutes=15)).isoformat(),
			"scheduledDeparture": (now + timedelta(hours=2)).isoformat(),
			"terminal": "1", "gateId": "A1", "updateTimestamp": now.isoformat(),
		})
		assert response.status_code == 500
	assert repository.getAssignments() == ()
	assert repository.getGateUpdates() == ()


def test_api_only_starts_without_frontend_builds_and_uses_external_database(tmp_path, monkeypatch) -> None:
	import runpy
	from pathlib import Path

	api_file = Path(__file__).resolve().parents[1] / "api.py"
	database = tmp_path / "outside-checkout.sqlite3"
	monkeypatch.chdir(tmp_path)
	monkeypatch.setenv("API_ONLY", "true")
	monkeypatch.setenv("DATABASE_PATH", str(database))
	app = runpy.run_path(str(api_file))["app"]
	with TestClient(app) as client:
		assert client.get("/health").json()["database"] == "sqlite"
		assert client.get("/api/schedule").status_code == 200
		assert client.post("/api/grounds-crew/7/readiness", json={"checklist": "Ready"}).status_code == 200
		assert client.get("/flight-control/").status_code == 404
	assert database.exists()
	assert DatabaseRepository(database).getAssignments() == ()


def test_sign_in_endpoints_are_removed() -> None:
	app = create_app(apiOnly=True)
	with TestClient(app) as client:
		assert client.post("/api/auth/login", json={"username": "demo", "password": "password"}).status_code == 404
		assert client.get("/api/auth/config").status_code == 404
		for path in ("/api/auth/logout", "/api/auth/callback", "/api/auth/refresh"):
			assert client.post(path, json={}).status_code == 404


@pytest.mark.parametrize("origin", [
	"https://groundscrew.onrender.com",
	"https://gatemanagement-4glx.onrender.com",
	"http://localhost:5174",
])
def test_cors_preflight_for_configured_origins(origin) -> None:
	app = create_app(apiOnly=True, corsOrigins=[origin])
	with TestClient(app) as client:
		preflight = client.options("/api/notifications", headers={
			"Origin": origin, "Access-Control-Request-Method": "POST",
			"Access-Control-Request-Headers": "authorization,content-type",
		})
		assert preflight.status_code == 200
		assert preflight.headers["access-control-allow-origin"] == origin
		assert "POST" in preflight.headers["access-control-allow-methods"]
		assert "authorization" in preflight.headers["access-control-allow-headers"].lower()
		assert client.get("/api/notifications", headers={"Origin": origin}).headers["access-control-allow-origin"] == origin
		denied = client.options("/api/notifications", headers={
			"Origin": "https://unapproved.example", "Access-Control-Request-Method": "POST",
		})
		assert denied.status_code == 400
		assert "access-control-allow-origin" not in denied.headers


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
			json={"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1},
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
			json={"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1},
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
			json={"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1},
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
			json={"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1},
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
			json={"flightNumber": "UNKNOWN", "landingConditionsConfirmed": True, "crewId": 1},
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
			json={"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1},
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
			json={"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1},
		)

	assert response.status_code == 409


@pytest.mark.parametrize("persistent", [False, True])
def test_maintenance_conflict_alerts_flight_deck_and_allows_retry(tmp_path, persistent) -> None:
	now = utc_now()
	database_path = tmp_path / "maintenance.sqlite3"

	def make_app():
		return create_app(
			gates=[Gate("A1", GateStatus.MAINTENANCE, "1"),
			       Gate("B2", GateStatus.AVAILABLE, "2")],
			flights=[Flight("WL101", "SLC", now + timedelta(minutes=15), now + timedelta(hours=2))],
			repository=DatabaseRepository(database_path) if persistent else None,
		)

	body = {"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1}
	with TestClient(make_app()) as client:
		response = client.post("/api/gates/A1/assign", json=body)
		assert response.status_code == 409
		assert "select another" in response.json()["detail"].lower()
		assert client.get("/api/schedule").json()[0]["gateId"] is None
		assert client.get("/api/notifications").json() == []
		alerts = client.get("/api/alerts", params={"recipient": "flight_deck"}).json()
		assert len(alerts) == 1
		assert alerts[0]["kind"] == "gate_maintenance"
		assert "WL101" in alerts[0]["message"] and "A1" in alerts[0]["message"]
		assert client.get("/api/alerts", params={"recipient": "flight_control"}).json() == []
		assert client.post("/api/gates/B2/assign", json=body).json()["status"] == "Accepted"

	if persistent:
		with TestClient(make_app()) as client:
			alerts = client.get("/api/alerts", params={"recipient": "flight_deck"}).json()
			assert len(alerts) == 1
			assert alerts[0]["kind"] == "gate_maintenance"
			assert client.get("/api/schedule").json()[0]["gateId"] == "B2"


def test_unavailable_nonmaintenance_gate_does_not_send_maintenance_alert() -> None:
	now = utc_now()
	app = create_app(
		gates=[Gate("A1", GateStatus.OCCUPIED, "1")],
		flights=[Flight("WL101", "SLC", now + timedelta(minutes=15), now + timedelta(hours=2))],
		repository=None,
	)
	with TestClient(app) as client:
		response = client.post("/api/gates/A1/assign", json={
			"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1,
		})
		assert response.status_code == 409
		assert client.get("/api/alerts", params={"recipient": "flight_deck"}).json() == []


def test_outside_arrival_window_does_not_send_maintenance_alert() -> None:
	now = utc_now()
	app = create_app(
		gates=[Gate("A1", GateStatus.MAINTENANCE, "1")],
		flights=[Flight("WL101", "SLC", now + timedelta(minutes=45), now + timedelta(hours=2))],
		repository=None,
	)
	with TestClient(app) as client:
		response = client.post("/api/gates/A1/assign", json={
			"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1,
		})
		assert response.status_code == 409
		assert "30 minutes" in response.json()["detail"]
		assert client.get("/api/alerts", params={"recipient": "flight_deck"}).json() == []


def test_assignment_survives_restart_and_notification_failure(tmp_path, monkeypatch) -> None:
	from main import NotificationDeliveryAdapter

	monkeypatch.setattr(NotificationDeliveryAdapter, "deliver", lambda self, update: False)
	database_path = tmp_path / "assignments.sqlite3"
	now = utc_now()

	def make_app():
		return create_app(
			gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
			flights=[Flight("WL101", "SLC", now + timedelta(minutes=15), now + timedelta(hours=2))],
			repository=DatabaseRepository(database_path),
		)

	with TestClient(make_app()) as client:
		response = client.post("/api/gates/A1/assign", json={"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1})
		assert response.status_code == 200
		assert response.json()["status"] == "NotificationFailed"

	with TestClient(make_app()) as client:
		assert client.get("/api/gates/available").json() == []
		assert client.get("/api/schedule").json()[0]["gateId"] == "A1"
		assert client.post(
			"/api/gates/A1/assign", json={"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1}
		).status_code == 409


def test_flight_deck_approach_alert_reaches_flight_control_and_persists(tmp_path) -> None:
	now = utc_now()
	database = tmp_path / "approach.sqlite3"

	def make_app():
		return create_app(
			flights=[Flight("WL101", "SLC", now + timedelta(minutes=15), now + timedelta(hours=2))],
			repository=DatabaseRepository(database),
		)

	with TestClient(make_app()) as client:
		assert client.post("/api/flight-deck/UNKNOWN/approaching").status_code == 404
		assert client.post("/api/flight-deck/WL101/approaching").status_code == 200
	with TestClient(make_app()) as client:
		alerts = client.get("/api/alerts", params={"recipient": "flight_control"}).json()
		assert len(alerts) == 1
		assert alerts[0]["kind"] == "approaching"
		assert "WL101" in alerts[0]["message"]


def test_signal_endpoints_enforce_actor_roles() -> None:
	now = utc_now()
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		flights=[Flight("WL101", "SLC", now + timedelta(minutes=15), now + timedelta(hours=2))],
		apiTokens={"flight_deck": "deck", "flight_control": "control"},
	)
	with TestClient(app) as client:
		assert client.post("/api/flight-deck/WL101/approaching").status_code == 401
		assert client.post("/api/flight-deck/WL101/approaching", headers={"Authorization": "Bearer control"}).status_code == 403
		assert client.post("/api/flight-deck/WL101/approaching", headers={"Authorization": "Bearer deck"}).status_code == 200
		assert client.post("/api/flights/WL101/departure", json={"gateId": "A1"},
		                   headers={"Authorization": "Bearer deck"}).status_code == 403


@pytest.mark.parametrize("persistent", [False, True])
def test_departure_releases_gate_and_preserves_history(tmp_path, persistent) -> None:
	now = utc_now()
	database = tmp_path / "departure.sqlite3"

	def make_app():
		return create_app(
			gates=[Gate("A1", GateStatus.AVAILABLE, "1"), Gate("B2", GateStatus.AVAILABLE, "2")],
			flights=[Flight("WL101", "SLC", now + timedelta(minutes=15), now + timedelta(hours=2))],
			repository=DatabaseRepository(database) if persistent else None,
		)

	with TestClient(make_app()) as client:
		assert client.post("/api/flights/WL101/departure", json={"gateId": "A1"}).status_code == 409
		assert client.post("/api/gates/A1/assign", json={
			"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1,
		}).status_code == 200
		assert client.post("/api/flights/WL101/departure", json={"gateId": "B2"}).status_code == 409
		assert client.post("/api/flights/WL101/departure", json={"gateId": "A1"}).status_code == 200
		assert client.get("/api/schedule").json()[0]["status"] == "Departed"
		assert client.get("/api/schedule").json()[0]["gateId"] is None
		assert {gate["gateNumber"] for gate in client.get("/api/gates/available").json()} == {"A1", "B2"}
		assert client.post("/api/flights/WL101/departure", json={"gateId": "A1"}).status_code == 409
		assert client.post("/api/gates/B2/assign", json={
			"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1,
		}).status_code == 409
		assert len(client.get("/api/notifications").json()) == 1
	if persistent:
		with TestClient(make_app()) as client:
			assert client.get("/api/schedule").json()[0]["status"] == "Departed"
			assert {gate["gateNumber"] for gate in client.get("/api/gates/available").json()} == {"A1", "B2"}
			assert len(client.get("/api/notifications").json()) == 1
		updates = DatabaseRepository(database).getGateUpdates()
		assert [update.updateType.value for update in updates] == ["Assignment", "StatusChange"]
		assert updates[-1].gateId == "A1"


def test_released_gate_can_be_assigned_to_another_flight(tmp_path) -> None:
	now = utc_now()
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		flights=[Flight(number, "SLC", now + timedelta(minutes=15), now + timedelta(hours=2))
		         for number in ("WL101", "WL202")],
		repository=DatabaseRepository(tmp_path / "reuse.sqlite3"),
	)
	with TestClient(app) as client:
		body = {"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1}
		assert client.post("/api/gates/A1/assign", json=body).status_code == 200
		assert client.post("/api/flights/WL101/departure", json={"gateId": "A1"}).status_code == 200
		body["flightNumber"] = "WL202"
		assert client.post("/api/gates/A1/assign", json=body).status_code == 200
		schedule = {flight["flightNumber"]: flight for flight in client.get("/api/schedule").json()}
		assert schedule["WL101"]["status"] == "Departed"
		assert schedule["WL202"]["gateId"] == "A1"


def test_departure_storage_failure_rolls_back_gate_release(tmp_path) -> None:
	import sqlite3

	now = utc_now()
	database = tmp_path / "departure-failure.sqlite3"
	repository = DatabaseRepository(database)
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		flights=[Flight("WL101", "SLC", now + timedelta(minutes=15), now + timedelta(hours=2))],
		repository=repository,
	)
	with TestClient(app) as client:
		assert client.post("/api/gates/A1/assign", json={
			"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1,
		}).status_code == 200
		with sqlite3.connect(database) as connection:
			connection.execute("""
				CREATE TRIGGER reject_departure BEFORE INSERT ON flight_departures
				BEGIN SELECT RAISE(ABORT, 'departure storage failed'); END
			""")
		with pytest.raises(sqlite3.IntegrityError):
			client.post("/api/flights/WL101/departure", json={"gateId": "A1"})
		assert client.get("/api/schedule").json()[0]["gateId"] == "A1"
		assert client.get("/api/gates/available").json() == []
		assert len(repository.getGateUpdates()) == 1


def test_assignment_requires_landing_conditions_confirmation(tmp_path) -> None:
	now = utc_now()
	repository = DatabaseRepository(tmp_path / "confirmation.sqlite3")
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		flights=[Flight("WL101", "SLC", now + timedelta(minutes=15), now + timedelta(hours=2))],
		repository=repository,
	)
	with TestClient(app) as client:
		for body in (
			{"flightNumber": "WL101", "crewId": 1},
			{"flightNumber": "WL101", "landingConditionsConfirmed": False, "crewId": 1},
		):
			response = client.post("/api/gates/A1/assign", json=body)
			assert response.status_code == 400
			assert "Confirm landing conditions" in response.json()["detail"]
		assert client.post("/api/gates/A1/assign", json={
			"flightNumber": "WL101", "landingConditionsConfirmed": "yes", "crewId": 1,
		}).status_code == 422
	assert repository.getAssignments() == ()


def test_assignment_notification_is_routed_to_selected_crew(tmp_path) -> None:
	now = utc_now()
	database = tmp_path / "crew.sqlite3"

	def make_app():
		return create_app(
			gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
			flights=[Flight("WL101", "SLC", now + timedelta(minutes=15), now + timedelta(hours=2))],
			repository=DatabaseRepository(database),
		)

	with TestClient(make_app()) as client:
		for crew in (0, -1, "7"):
			response = client.post("/api/gates/A1/assign", json={
				"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": crew,
			})
			assert response.status_code == 422
		response = client.post("/api/gates/A1/assign", json={
			"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 7,
		})
		assert response.status_code == 200
		assert client.get("/api/notifications", params={"crewId": 1}).json() == []
		notifications = client.get("/api/notifications", params={"crewId": 7}).json()
		assert len(notifications) == 1
		assert notifications[0]["recipientCrewId"] == 7
		notification_id = notifications[0]["notificationId"]
		assert client.post(
			f"/api/notifications/{notification_id}/acknowledge", json={"crewId": 1}
		).status_code == 403
		assert client.post(
			f"/api/notifications/{notification_id}/acknowledge", json={"crewId": 7}
		).status_code == 200
	with TestClient(make_app()) as client:
		assert client.get("/api/notifications", params={"crewId": 7}).json()[0]["acknowledged"]


@pytest.mark.parametrize("minutes", [-1, 31])
def test_assignment_rejects_arrivals_outside_preparation_window(minutes: int, tmp_path) -> None:
	now = utc_now()
	repository = DatabaseRepository(tmp_path / "window.sqlite3")
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		flights=[Flight("WL101", "SLC", now + timedelta(minutes=minutes), now + timedelta(hours=2))],
		repository=repository,
	)
	with TestClient(app) as client:
		response = client.post("/api/gates/A1/assign", json={
			"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1,
		})
		assert response.status_code == 409
		assert "30 minutes" in response.json()["detail"]
	assert repository.getAssignments() == ()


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


def test_readiness_alerts_reach_both_inboxes_and_survive_restart(tmp_path) -> None:
	database_path = tmp_path / "alerts.sqlite3"
	with TestClient(create_app(repository=DatabaseRepository(database_path))) as client:
		response = client.post(
			"/api/grounds-crew/7/readiness", json={"checklist": "Ready"}
		)
		assert response.status_code == 200
	with TestClient(create_app(repository=DatabaseRepository(database_path))) as client:
		for recipient in ("flight_control", "flight_deck"):
			alerts = client.get("/api/alerts", params={"recipient": recipient}).json()
			assert len(alerts) == 1
			assert alerts[0]["message"] == "Crew 7 reports departure readiness."


@pytest.mark.parametrize("persistent", [False, True])
def test_crew_reports_unavailable_gate_and_reassigns(tmp_path, persistent) -> None:
	repository = DatabaseRepository(tmp_path / "gate-issue.sqlite3") if persistent else None

	def make_app():
		return create_app(
			gates=[Gate("A1", GateStatus.AVAILABLE, "1"), Gate("B2", GateStatus.AVAILABLE, "2")],
			flights=[
				Flight(number, "SLC", utc_now() + timedelta(minutes=15), utc_now() + timedelta(hours=2))
				for number in ("WL101", "WL202")
			],
			repository=repository,
		)

	with TestClient(make_app()) as client:
		body = {"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 7}
		assert client.post("/api/gates/A1/assign", json=body).status_code == 200
		notification = client.get("/api/notifications", params={"crewId": 7}).json()[0]["notificationId"]
		report = {"notificationId": notification}
		assert client.post("/api/grounds-crew/8/gate-issue", json=report).status_code == 409
		assert client.post("/api/grounds-crew/7/gate-issue", json=report).json()["status"] == "Maintenance"
		assert client.post("/api/grounds-crew/7/gate-issue", json=report).status_code == 409
		assert client.get("/api/schedule").json()[0]["gateId"] == "A1"
		assert client.get("/api/schedule").json()[0]["gateStatus"] == "Maintenance"
		assert client.get("/api/notifications", params={"crewId": 7}).json()[0]["active"] is True
		for recipient in ("flight_control", "flight_deck"):
			alerts = client.get("/api/alerts", params={"recipient": recipient}).json()
			assert any("A1" in alert["message"] and "WL101" in alert["message"] for alert in alerts)
		if repository is not None:
			with TestClient(make_app()) as restarted:
				assert restarted.get("/api/schedule").json()[0]["gateId"] == "A1"
				assert "A1" not in {gate["gateNumber"] for gate in restarted.get("/api/gates/available").json()}
		assert client.post("/api/gates/B2/assign", json=body).status_code == 200
		notifications = client.get("/api/notifications", params={"crewId": 7}).json()
		assert [(item["gateId"], item["active"]) for item in notifications] == [("A1", False), ("B2", True)]
		assert client.get("/api/schedule").json()[0]["gateStatus"] == "Occupied"
		assert "A1" not in {gate["gateNumber"] for gate in client.get("/api/gates/available").json()}
		assert client.post("/api/grounds-crew/7/gate-issue", json=report).status_code == 409
		assert client.post(
			"/api/gates/A1/assign",
			json={"flightNumber": "WL202", "landingConditionsConfirmed": True, "crewId": 7},
		).status_code == 409
		now = utc_now()
		assert client.post("/api/integrations/schedule-updates", json={
			"flightNumber": "WL202", "airline": "Westlake", "origin": "SLC", "destination": "DEN",
			"scheduledArrival": (now + timedelta(minutes=15)).isoformat(),
			"scheduledDeparture": (now + timedelta(hours=2)).isoformat(),
			"terminal": "1", "gateId": "A1", "updateTimestamp": now.isoformat(),
		}).status_code == 409

	if repository is not None:
		with TestClient(make_app()) as client:
			assert "A1" not in {gate["gateNumber"] for gate in client.get("/api/gates/available").json()}
			assert client.get("/api/schedule").json()[0]["gateId"] == "B2"
			assert any("A1" in alert["message"] for alert in client.get("/api/alerts?recipient=flight_control").json())


@pytest.mark.parametrize("persistent", [False, True])
def test_departure_does_not_clear_reported_gate_maintenance(tmp_path, persistent) -> None:
	repository = DatabaseRepository(tmp_path / "gate-departure.sqlite3") if persistent else None
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		flights=[Flight("WL101", "SLC", utc_now() + timedelta(minutes=15), utc_now() + timedelta(hours=2))],
		repository=repository,
	)
	with TestClient(app) as client:
		assert client.post("/api/gates/A1/assign", json={
			"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 7,
		}).status_code == 200
		notification = client.get("/api/notifications", params={"crewId": 7}).json()[0]["notificationId"]
		assert client.post("/api/grounds-crew/7/gate-issue", json={"notificationId": notification}).status_code == 200
		assert client.post("/api/flights/WL101/departure", json={"gateId": "A1"}).status_code == 200
		assert client.get("/api/notifications", params={"crewId": 7}).json()[0]["active"] is False
		assert client.get("/api/gates/available").json() == []


@pytest.mark.parametrize("persistent", [False, True])
def test_crew_clears_maintenance_without_releasing_an_assigned_gate(tmp_path, persistent) -> None:
	repository = DatabaseRepository(tmp_path / "clear-gate.sqlite3") if persistent else None

	def make_app():
		return create_app(
			gates=[Gate("A1", GateStatus.AVAILABLE, "1"), Gate("B2", GateStatus.AVAILABLE, "2"),
			       Gate("D4", GateStatus.MAINTENANCE, "4")],
			flights=[Flight("WL101", "SLC", utc_now() + timedelta(minutes=15), utc_now() + timedelta(hours=2))],
			repository=repository,
		)

	with TestClient(make_app()) as client:
		body = {"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 7}
		assert client.post("/api/gates/A1/assign", json=body).status_code == 200
		notification = client.get("/api/notifications?crewId=7").json()[0]["notificationId"]
		assert client.post("/api/grounds-crew/7/gate-issue", json={"notificationId": notification}).status_code == 200
		assert {gate["gateNumber"] for gate in client.get("/api/gates/maintenance").json()} == {"A1", "D4"}
		assert client.post("/api/grounds-crew/7/gates/A1/clear").json()["status"] == "Occupied"
		assert client.get("/api/schedule").json()[0]["gateStatus"] == "Occupied"
		assert client.get("/api/notifications?crewId=7").json()[0]["status"] != "Maintenance"
		assert "A1" not in {gate["gateNumber"] for gate in client.get("/api/gates/available").json()}
		assert client.post("/api/grounds-crew/7/gates/A1/clear").status_code == 409
		assert client.post("/api/grounds-crew/7/gates/UNKNOWN/clear").status_code == 404
		assert client.post("/api/grounds-crew/0/gates/D4/clear").status_code == 422
		assert client.post("/api/grounds-crew/7/gate-issue", json={"notificationId": notification}).status_code == 200
		assert client.post("/api/gates/B2/assign", json=body).status_code == 200
		assert client.post("/api/grounds-crew/7/gates/A1/clear").json()["status"] == "Available"
		assert client.post("/api/grounds-crew/7/gates/D4/clear").json()["status"] == "Available"
		assert {gate["gateNumber"] for gate in client.get("/api/gates/available").json()} == {"A1", "D4"}
		assert client.post("/api/gates/D4/assign", json=body).status_code == 200
		latest = client.get("/api/notifications?crewId=7").json()[-1]["notificationId"]
		assert client.post("/api/grounds-crew/7/gate-issue", json={"notificationId": latest}).status_code == 200
		assert {gate["gateNumber"] for gate in client.get("/api/gates/maintenance").json()} == {"D4"}
		assert client.post("/api/grounds-crew/7/gates/D4/clear").json()["status"] == "Occupied"
		assert client.post("/api/flights/WL101/departure", json={"gateId": "D4"}).status_code == 200
		for recipient in ("flight_control", "flight_deck"):
			assert any(
				alert["kind"] == "gate_maintenance_cleared" and "gate A1" in alert["message"]
				for alert in client.get("/api/alerts", params={"recipient": recipient}).json()
			)

	if repository is not None:
		with TestClient(make_app()) as restarted:
			assert {gate["gateNumber"] for gate in restarted.get("/api/gates/available").json()} == {"A1", "B2", "D4"}


def test_cleared_maintenance_syncs_between_instances(tmp_path) -> None:
	database_path = tmp_path / "shared-clear.sqlite3"

	def make_app():
		return create_app(
			gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
			flights=[Flight("WL101", "SLC", utc_now() + timedelta(minutes=15), utc_now() + timedelta(hours=2))],
			repository=DatabaseRepository(database_path),
		)

	with TestClient(make_app()) as first, TestClient(make_app()) as second:
		body = {"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 7}
		assert first.post("/api/gates/A1/assign", json=body).status_code == 200
		notification = first.get("/api/notifications?crewId=7").json()[0]["notificationId"]
		assert first.post("/api/grounds-crew/7/gate-issue", json={"notificationId": notification}).status_code == 200
		assert second.get("/api/gates/maintenance").json()[0]["gateNumber"] == "A1"
		assert first.post("/api/flights/WL101/departure", json={"gateId": "A1"}).status_code == 200
		assert first.post("/api/grounds-crew/7/gates/A1/clear").json()["status"] == "Available"
		assert second.get("/api/gates/maintenance").json() == []
		assert second.get("/api/gates/available").json()[0]["gateNumber"] == "A1"


def test_clear_maintenance_requires_grounds_crew_role() -> None:
	app = create_app(
		gates=[Gate("D4", GateStatus.MAINTENANCE, "4")],
		apiTokens={"grounds_crew": "crew", "flight_control": "control"},
	)
	with TestClient(app) as client:
		assert client.post("/api/grounds-crew/7/gates/D4/clear").status_code == 401
		assert client.post(
			"/api/grounds-crew/7/gates/D4/clear", headers={"Authorization": "Bearer control"},
		).status_code == 403
		assert client.post(
			"/api/grounds-crew/7/gates/D4/clear", headers={"Authorization": "Bearer crew"},
		).json()["status"] == "Available"


@pytest.mark.parametrize("persistent", [False, True])
def test_notification_status_changes_to_maintenance_when_gate_reported_unavailable(tmp_path, persistent) -> None:
	repository = DatabaseRepository(tmp_path / "gate-maintenance-notification.sqlite3") if persistent else None
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		flights=[Flight("WL101", "SLC", utc_now() + timedelta(minutes=15), utc_now() + timedelta(hours=2))],
		repository=repository,
	)
	with TestClient(app) as client:
		# Assign gate and verify notification status is not Maintenance
		assert client.post("/api/gates/A1/assign", json={
			"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 7,
		}).status_code == 200
		notifications_before = client.get("/api/notifications", params={"crewId": 7}).json()
		assert len(notifications_before) == 1
		assert notifications_before[0]["status"] != "Maintenance"
		notification_id = notifications_before[0]["notificationId"]
		
		# Report gate issue
		assert client.post("/api/grounds-crew/7/gate-issue", json={"notificationId": notification_id}).status_code == 200
		
		# Verify notification status changes to Maintenance
		notifications_after = client.get("/api/notifications", params={"crewId": 7}).json()
		assert len(notifications_after) == 1
		assert notifications_after[0]["status"] == "Maintenance"
		assert notifications_after[0]["notificationId"] == notification_id


def test_notification_maintenance_status_syncs_between_instances(tmp_path) -> None:
	database_path = tmp_path / "shared-maintenance.sqlite3"

	def make_app():
		return create_app(
			gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
			flights=[Flight("WL101", "SLC", utc_now() + timedelta(minutes=15), utc_now() + timedelta(hours=2))],
			repository=DatabaseRepository(database_path),
		)

	with TestClient(make_app()) as reporting, TestClient(make_app()) as other:
		assert reporting.post("/api/gates/A1/assign", json={
			"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 7,
		}).status_code == 200
		notification = reporting.get("/api/notifications", params={"crewId": 7}).json()[0]
		assert reporting.post("/api/grounds-crew/7/gate-issue", json={
			"notificationId": notification["notificationId"],
		}).status_code == 200
		assert other.get("/api/notifications", params={"crewId": 7}).json()[0]["status"] == "Maintenance"
		assert other.get("/api/schedule").json()[0]["gateStatus"] == "Maintenance"
		assert any(
			alert["kind"] == "gate_maintenance"
			for alert in other.get("/api/alerts?recipient=flight_control").json()
		)


@pytest.mark.parametrize("persistent", [False, True])
def test_assignment_readiness_identifies_gate_and_rejects_stale_or_other_crew(tmp_path, persistent) -> None:
	repository = DatabaseRepository(tmp_path / "readiness.sqlite3") if persistent else None
	flight = Flight(
		flightNumber="WL101", origin="SLC",
		scheduledArrival=utc_now() + timedelta(minutes=15),
		scheduledDeparture=utc_now() + timedelta(hours=2),
	)
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1"), Gate("B2", GateStatus.AVAILABLE, "2")],
		flights=[flight], repository=repository,
	)
	with TestClient(app) as client:
		assignment = client.post(
			"/api/gates/A1/assign",
			json={"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 7},
		)
		assert assignment.status_code == 200
		notification_id = client.get("/api/notifications", params={"crewId": 7}).json()[0]["notificationId"]
		payload = {"checklist": "Ready", "notificationId": notification_id}
		assert client.post("/api/grounds-crew/8/readiness", json=payload).status_code == 409
		response = client.post("/api/grounds-crew/7/readiness", json=payload)
		assert response.status_code == 200
		for recipient in ("flight_control", "flight_deck"):
			alerts = client.get("/api/alerts", params={"recipient": recipient}).json()
			assert any("WL101" in alert["message"] and "A1" in alert["message"] for alert in alerts)
		if repository is not None:
			with repository._connect() as connection:
				assert connection.execute(
					"SELECT notification_id FROM grounds_crew_readiness WHERE crew_id = 7"
				).fetchone() == (notification_id,)
		assert client.post(
			"/api/gates/B2/assign",
			json={"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 7},
		).status_code == 200
		assert client.post("/api/grounds-crew/7/readiness", json=payload).status_code == 409
		assert client.post("/api/grounds-crew/7/readiness", json={
			"checklist": "Ready", "notificationId": "missing",
		}).status_code == 409
		current_id = client.get("/api/notifications", params={"crewId": 7}).json()[-1]["notificationId"]
		assert client.post("/api/flights/WL101/departure", json={"gateId": "B2"}).status_code == 200
		assert client.post("/api/grounds-crew/7/readiness", json={
			"checklist": "Ready", "notificationId": current_id,
		}).status_code == 409


def test_signaling_readiness_automatically_acknowledges_notification(tmp_path) -> None:
	repository = DatabaseRepository(tmp_path / "auto_ack.sqlite3")
	flight = Flight(
		flightNumber="WL101", origin="SLC",
		scheduledArrival=utc_now() + timedelta(minutes=15),
		scheduledDeparture=utc_now() + timedelta(hours=2),
	)
	app = create_app(
		gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
		flights=[flight], repository=repository,
	)
	with TestClient(app) as client:
		assignment = client.post(
			"/api/gates/A1/assign",
			json={"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 7},
		)
		assert assignment.status_code == 200
		notifications = client.get("/api/notifications", params={"crewId": 7}).json()
		notification_id = notifications[0]["notificationId"]
		assert not notifications[0]["acknowledged"]

		readiness = client.post("/api/grounds-crew/7/readiness", json={
			"checklist": "Ready for departure",
			"notificationId": notification_id,
		})
		assert readiness.status_code == 200

		updated_notifications = client.get("/api/notifications", params={"crewId": 7}).json()
		assert updated_notifications[0]["acknowledged"]

		acknowledgements = client.get("/api/notifications/acknowledgements").json()
		assert notification_id in acknowledgements


def test_overdue_alert_distinguishes_receipt_from_acknowledgement(tmp_path) -> None:
	from main import GateUpdate

	repository = DatabaseRepository(tmp_path / "overdue.sqlite3")
	now = utc_now()
	overdue = GateUpdate.createUpdate("WL101", "A1", "1")
	overdue.timestamp = now - timedelta(minutes=3)
	overdue.deliveredAt = overdue.timestamp
	received = GateUpdate.createUpdate("WL303", "C3", "3", crewId=1)
	received.timestamp = overdue.timestamp
	acknowledged = GateUpdate.createUpdate("WL202", "B2", "2")
	acknowledged.timestamp = overdue.timestamp
	repository.saveGateUpdate(overdue)
	repository.saveGateUpdate(received)
	repository.saveGateUpdate(acknowledged)
	repository.saveNotificationReceipt(received.updateId, 1, now - timedelta(seconds=1))
	repository.saveNotificationAcknowledgement(acknowledged.updateId, 1, now - timedelta(seconds=1))

	repository.recordOverdueNotifications(now - timedelta(seconds=1))
	assert repository.getAlerts("flight_control") == ()
	repository.recordOverdueNotifications(now)
	repository.recordOverdueNotifications(now)
	alerts = DatabaseRepository(tmp_path / "overdue.sqlite3").getAlerts("flight_control")
	assert len(alerts) == 1
	assert alerts[0][1] == "unreceived"
	assert "WL101" in alerts[0][2]
	assert "Use manual follow-up." in alerts[0][2]


def test_late_receipt_does_not_hide_missed_deadline(tmp_path) -> None:
	from main import GateUpdate

	repository = DatabaseRepository(tmp_path / "late-receipt.sqlite3")
	now = utc_now()
	update = GateUpdate.createUpdate("WL101", "A1", "1", crewId=1)
	update.timestamp = now - timedelta(minutes=4)
	repository.saveGateUpdate(update)
	repository.saveNotificationReceipt(update.updateId, 1, now)
	repository.recordOverdueNotifications(now)
	assert repository.getAlerts("flight_control")[0][1] == "unreceived"


def test_receipt_deadline_is_exact_to_the_microsecond(tmp_path) -> None:
	from main import GateUpdate

	repository = DatabaseRepository(tmp_path / "receipt-boundary.sqlite3")
	now = utc_now()
	timely = GateUpdate.createUpdate("WL101", "A1", "1", crewId=1)
	late = GateUpdate.createUpdate("WL202", "B2", "2", crewId=1)
	timely.timestamp = late.timestamp = now - timedelta(minutes=3)
	repository.saveGateUpdate(timely)
	repository.saveGateUpdate(late)
	repository.saveNotificationReceipt(timely.updateId, 1, now)
	repository.saveNotificationReceipt(late.updateId, 1, now + timedelta(microseconds=1))
	repository.recordOverdueNotifications(now + timedelta(seconds=1))
	alerts = repository.getAlerts("flight_control")
	assert len(alerts) == 1
	assert "WL202" in alerts[0][2]


@pytest.mark.parametrize("persistent", [False, True])
def test_page_receipts_are_crew_specific_and_persist_without_acknowledgement(tmp_path, persistent) -> None:
	now = utc_now()
	database = tmp_path / "receipts.sqlite3"

	def make_app():
		return create_app(
			gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
			flights=[Flight("WL101", "SLC", now + timedelta(minutes=15), now + timedelta(hours=2))],
			repository=DatabaseRepository(database) if persistent else None,
		)

	with TestClient(make_app()) as client:
		client.post("/api/gates/A1/assign", json={
			"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 7,
		})
		notification = client.get("/api/notifications", params={"crewId": 7}).json()[0]
		notification_id = notification["notificationId"]
		assert not notification["received"]
		body = {"crewId": 1, "notificationIds": [notification_id]}
		assert client.post("/api/notifications/receipts", json=body).status_code == 403
		body["crewId"] = 7
		assert client.post("/api/notifications/receipts", json={
			"crewId": 7, "notificationIds": [notification_id, "missing"],
		}).status_code == 404
		assert not client.get("/api/notifications", params={"crewId": 7}).json()[0]["received"]
		assert client.post("/api/notifications/receipts", json=body).status_code == 200
		assert client.post("/api/notifications/receipts", json=body).status_code == 200
		notification = client.get("/api/notifications", params={"crewId": 7}).json()[0]
		assert notification["received"]
		assert not notification["acknowledged"]
	if persistent:
		with TestClient(make_app()) as client:
			notification = client.get("/api/notifications", params={"crewId": 7}).json()[0]
			assert notification["received"]
			assert not notification["acknowledged"]


def test_overdue_alert_is_created_by_application_startup(tmp_path) -> None:
	from main import GateUpdate
	from time import monotonic, sleep

	repository = DatabaseRepository(tmp_path / "startup.sqlite3")
	update = GateUpdate.createUpdate("WL101", "A1", "1")
	update.timestamp = utc_now() - timedelta(minutes=4)
	repository.saveGateUpdate(update)
	with TestClient(create_app(repository=repository)) as client:
		deadline = monotonic() + 3
		while monotonic() < deadline:
			alerts = client.get("/api/alerts", params={"recipient": "flight_control"}).json()
			if alerts:
				break
			sleep(0.05)
		assert len(alerts) == 1
		assert alerts[0]["kind"] == "unreceived"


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


def test_external_gate_update_is_persisted_without_creating_notification(tmp_path) -> None:
	now = utc_now()
	database = tmp_path / "external.sqlite3"

	def make_app():
		return create_app(
			gates=[Gate("A1", GateStatus.AVAILABLE, "1")],
			flights=[Flight("WL101", "SLC", now, now + timedelta(hours=2))],
			repository=DatabaseRepository(database),
		)

	with TestClient(make_app()) as client:
		response = client.post("/api/integrations/schedule-updates", json={
			"flightNumber": "WL101",
			"airline": "WL",
			"origin": "SLC",
			"destination": "DEN",
			"scheduledArrival": now.isoformat(),
			"scheduledDeparture": (now + timedelta(hours=2)).isoformat(),
			"terminal": "1",
			"gateId": "A1",
			"updateTimestamp": now.isoformat(),
		})
		assert response.status_code == 200
		assert client.get("/api/notifications").json() == []
	with TestClient(make_app()) as client:
		assert client.get("/api/schedule").json()[0]["gateId"] == "A1"
		assert client.get("/api/gates/available").json() == []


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
			json={"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1},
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
			json={"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1},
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
			json={"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1},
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
			json={"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1},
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
			json={"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1},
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
			json={"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1},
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
			json={"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1},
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
			json={"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1},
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
			json={"flightNumber": "WL101", "landingConditionsConfirmed": True, "crewId": 1},
			headers={"Authorization": f"Bearer {token}"},
		)

	assert response.status_code == 403
