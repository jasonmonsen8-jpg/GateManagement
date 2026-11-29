import os
import subprocess
import time
from pathlib import Path


def main() -> None:
	intervalSeconds = int(os.getenv("GATE_BACKUP_INTERVAL_SECONDS", "86400"))
	if intervalSeconds < 60:
		raise ValueError("GATE_BACKUP_INTERVAL_SECONDS must be at least 60")
	script = Path(__file__).resolve().parent / "backup_postgresql.py"

	while True:
		subprocess.run(["python", str(script)], check=False)
		time.sleep(intervalSeconds)


if __name__ == "__main__":
	main()
