import os
from pathlib import Path
from tempfile import TemporaryDirectory

_test_directory = TemporaryDirectory(prefix="gate-management-pytest-")
for _name in (
	"DATABASE_PATH", "API_ONLY", "CORS_ORIGINS", "GATE_SEEDED_SCHEDULE",
):
	os.environ.pop(_name, None)
os.environ["GATE_MANAGEMENT_DATABASE"] = str(Path(_test_directory.name) / "api.sqlite3")
os.environ.pop("GATE_NOTIFICATION_WEBHOOK_URL", None)


def pytest_unconfigure() -> None:
	_test_directory.cleanup()
