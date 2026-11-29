from pathlib import Path
import subprocess
import sys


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
	if len(sys.argv) != 2:
		raise SystemExit("Usage: python restore_postgresql.py <backup.sql>")
	backup_file = Path(sys.argv[1]).resolve()
	if not backup_file.is_file():
		raise SystemExit(f"Backup file not found: {backup_file}")

	values = load_postgres_environment()
	with backup_file.open("rb") as backup_handle:
		subprocess.run(
			[
				"docker",
				"exec",
				"-i",
				"gate-management-postgres",
				"psql",
				"-v",
				"ON_ERROR_STOP=1",
				"-U",
				values["POSTGRES_USER"],
				"-d",
				values["POSTGRES_DB"],
			],
			check=True,
			stdin=backup_handle,
		)
	print(f"Restored PostgreSQL backup: {backup_file}")


if __name__ == "__main__":
	main()
