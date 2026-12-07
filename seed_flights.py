import argparse
from datetime import datetime, timezone
from pathlib import Path

from database_repository.repository import DatabaseRepository


def main() -> None:
	parser = argparse.ArgumentParser(description="Seed a SQLite database with one year of demo flights.")
	parser.add_argument("--database", type=Path, required=True, help="SQLite database path")
	args = parser.parse_args()
	repository = DatabaseRepository(args.database)
	start, created = repository.seedDemoFlights(datetime.now(timezone.utc))
	state = "Created" if created else "Already present"
	print(f"{state}: 35,040 demo flights beginning {start.isoformat()}")


if __name__ == "__main__":
	main()
