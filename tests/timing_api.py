"""Isolated API instance for the browser timing tests."""

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
from tempfile import TemporaryDirectory

_directory = TemporaryDirectory(prefix="gate-timing-")
_database = Path(_directory.name) / "timing.sqlite3"
os.environ["GATE_MANAGEMENT_DATABASE"] = str(_database)
for _name in (
	"GATE_NOTIFICATION_WEBHOOK_URL", "GATE_API_TOKEN", "GATE_JWT_SECRET",
	"GATE_JWT_PUBLIC_KEY", "FLIGHT_CONTROL_API_TOKEN", "FLIGHT_DECK_API_TOKEN", "GROUNDS_CREW_API_TOKEN",
	"SCHEDULE_SYSTEM_API_TOKEN",
	"DATABASE_PATH", "API_ONLY", "DEMO_AUTH_USERNAME", "DEMO_AUTH_PASSWORD",
	"DEMO_AUTH_SECRET", "CORS_ORIGINS",
):
	os.environ.pop(_name, None)

from api import create_app
from main import DatabaseRepository, Flight, Gate, GateStatus

_now = datetime.now(timezone.utc)
app = create_app(
	flights=[
		Flight(
			flightNumber=f"WL{100 + index}",
			origin="SLC",
			scheduledArrival=_now + timedelta(minutes=15),
			scheduledDeparture=_now + timedelta(hours=2),
			airline="Westlake",
			destination="DEN",
		)
		for index in range(10)
	],
	gates=[
		Gate(f"{prefix}{index:03d}", GateStatus.AVAILABLE, "1")
		for prefix in ("G", "H") for index in range(100)
	],
	repository=DatabaseRepository(_database),
)
