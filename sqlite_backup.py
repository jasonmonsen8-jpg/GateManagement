import argparse
from contextlib import closing
from pathlib import Path
import sqlite3


def copy_database(source: Path, destination: Path) -> None:
	source_uri = source.resolve().as_uri() + "?mode=ro"
	with closing(sqlite3.connect(source_uri, uri=True)) as source_connection:
		with destination.open("xb"):
			pass
		try:
			with closing(sqlite3.connect(destination)) as destination_connection:
				source_connection.backup(destination_connection)
		except BaseException:
			destination.unlink()
			raise


def main() -> None:
	parser = argparse.ArgumentParser(description="Copy a SQLite database without overwriting an existing file.")
	parser.add_argument("source", type=Path)
	parser.add_argument("destination", type=Path)
	args = parser.parse_args()
	copy_database(args.source, args.destination)
	print(f"SQLite copy created: {args.destination}")


if __name__ == "__main__":
	main()
