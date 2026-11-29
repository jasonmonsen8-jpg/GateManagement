from pathlib import Path

from main import PostgreSQLRepository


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
	connection_string = (
		f"host=127.0.0.1 port={values['POSTGRES_PORT']} "
		f"dbname={values['POSTGRES_DB']} "
		f"user={values['POSTGRES_USER']} "
		f"password={values['POSTGRES_PASSWORD']}"
	)
	repository = PostgreSQLRepository(connection_string)
	migrated = repository.migrateFromSQLite("gate-management.sqlite3")
	print(f"Migrated {migrated} gate update record(s)")


if __name__ == "__main__":
	main()
