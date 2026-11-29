from datetime import datetime
from pathlib import Path

import subprocess


def load_postgres_environment() -> dict[str, str]:
	env_file = Path(__file__).resolve().parent / ".env.postgres"
	if not env_file.exists():
		raise RuntimeError("Local .env.postgres file is missing")
	return {
		line.split("=", 1)[0]: line.split("=", 1)[1]
		for line in env_file.read_text(encoding="ascii").splitlines()
		if "=" in line
	}


def main() -> None:
	values = load_postgres_environment()
	backup_directory = Path(__file__).resolve().parent / "backups"
	backup_directory.mkdir(exist_ok=True)
	timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
	backup_file = backup_directory / f"gate-management-{timestamp}.sql"

	environment = dict(__import__("os").environ)
	environment["PGPASSWORD"] = values["POSTGRES_PASSWORD"]
	with backup_file.open("wb") as backup_handle:
		subprocess.run(
			[
				"docker",
				"exec",
				"-e",
				f"PGPASSWORD={values['POSTGRES_PASSWORD']}",
				"gate-management-postgres",
				"pg_dump",
				"-U",
				values["POSTGRES_USER"],
				"-d",
				values["POSTGRES_DB"],
				"--format=plain",
			],
			check=True,
			stdout=backup_handle,
			env=environment,
		)
	print(f"Created backup: {backup_file}")


if __name__ == "__main__":
	main()
