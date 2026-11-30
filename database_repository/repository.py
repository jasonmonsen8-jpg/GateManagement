from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
from uuid import uuid4

from common.models import UpdateStatus, UpdateType
from gate_assignment_service.models import GateUpdate

class DatabaseRepository:
	def __init__(self, databasePath: str | Path = "gate-management.sqlite3") -> None:
		self.databasePath = str(databasePath)
		self._initializeDatabase()

	def _connect(self) -> sqlite3.Connection:
		connection = sqlite3.connect(self.databasePath)
		connection.create_function(
			"receipt_is_timely", 2,
			lambda received, sent: datetime.fromisoformat(received)
			<= datetime.fromisoformat(sent) + timedelta(minutes=3),
		)
		connection.create_function(
			"notification_is_overdue", 2,
			lambda sent, checked: datetime.fromisoformat(sent) + timedelta(minutes=3)
			<= datetime.fromisoformat(checked),
		)
		return connection

	def _initializeDatabase(self) -> None:
		with self._connect() as connection:
			connection.execute("BEGIN IMMEDIATE")
			connection.execute(
				"""
				CREATE TABLE IF NOT EXISTS gate_assignments (
					gate_id TEXT PRIMARY KEY,
					flight_id TEXT UNIQUE NOT NULL,
					terminal TEXT NOT NULL
				)
				"""
			)
			connection.execute(
				"CREATE TABLE IF NOT EXISTS flight_departures (flight_id TEXT PRIMARY KEY, departed_at TEXT NOT NULL)"
			)
			connection.execute(
				"""
				CREATE TABLE IF NOT EXISTS gate_maintenance (
					gate_id TEXT PRIMARY KEY,
					notification_id TEXT NOT NULL,
					crew_id INTEGER NOT NULL,
					reported_at TEXT NOT NULL
				)
				"""
			)
			connection.execute(
				"""
				CREATE TABLE IF NOT EXISTS in_app_alerts (
					alert_id TEXT PRIMARY KEY,
					recipient TEXT NOT NULL,
					kind TEXT NOT NULL,
					message TEXT NOT NULL,
					created_at TEXT NOT NULL
				)
				"""
			)
			connection.execute(
				"""
				CREATE TABLE IF NOT EXISTS gate_updates (
					update_id TEXT PRIMARY KEY,
					previous_gate_id TEXT NOT NULL,
					timestamp TEXT NOT NULL,
					update_type TEXT NOT NULL,
					status TEXT NOT NULL,
					flight_id TEXT NOT NULL,
					gate_id TEXT NOT NULL,
					terminal TEXT NOT NULL,
					eta TEXT,
					delivered_at TEXT,
					crew_id INTEGER
				)
				"""
			)
			columns = {row[1] for row in connection.execute("PRAGMA table_info(gate_updates)")}
			if "crew_id" not in columns:
				connection.execute("ALTER TABLE gate_updates ADD COLUMN crew_id INTEGER")
			connection.execute(
				"""
				CREATE TABLE IF NOT EXISTS notification_acknowledgements (
					notification_id TEXT PRIMARY KEY,
					crew_id INTEGER NOT NULL,
					acknowledged_at TEXT NOT NULL
				)
				"""
			)
			connection.execute(
				"""
				CREATE TABLE IF NOT EXISTS notification_receipts (
					notification_id TEXT PRIMARY KEY,
					crew_id INTEGER NOT NULL,
					received_at TEXT NOT NULL
				)
				"""
			)
			connection.execute(
				"""
				CREATE TABLE IF NOT EXISTS grounds_crew_readiness (
					crew_id INTEGER PRIMARY KEY,
					checklist TEXT NOT NULL,
					recorded_at TEXT NOT NULL,
					notification_id TEXT
				)
				"""
			)
			readinessColumns = {row[1] for row in connection.execute("PRAGMA table_info(grounds_crew_readiness)")}
			if "notification_id" not in readinessColumns:
				connection.execute("ALTER TABLE grounds_crew_readiness ADD COLUMN notification_id TEXT")

	def saveGateUpdate(self, update: GateUpdate) -> bool:
		try:
			with self._connect() as connection:
				connection.execute(
					"""
					INSERT INTO gate_updates (
						update_id, previous_gate_id, timestamp, update_type,
						status, flight_id, gate_id, terminal, eta, delivered_at, crew_id
					) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
					""",
					(
						update.updateId,
						update.previousGateId,
						update.timestamp.isoformat(),
						update.updateType.value,
						update.status.value,
						update.flightId,
						update.gateId,
						update.terminal,
						update.eta.isoformat() if update.eta is not None else None,
						update.deliveredAt.isoformat()
						if update.deliveredAt is not None
						else None,
						update.crewId,
					),
				)
			return True
		except sqlite3.IntegrityError:
			return False

	def updateGateUpdate(self, update: GateUpdate) -> bool:
		with self._connect() as connection:
			cursor = connection.execute(
				"""
				UPDATE gate_updates
				SET status = ?, eta = ?, delivered_at = ?
				WHERE update_id = ?
				""",
				(
					update.status.value,
					update.eta.isoformat() if update.eta is not None else None,
					update.deliveredAt.isoformat()
					if update.deliveredAt is not None
					else None,
					update.updateId,
				),
			)
		return cursor.rowcount == 1

	def saveAssignment(self, update: GateUpdate) -> bool:
		with self._connect() as connection:
			connection.execute("BEGIN IMMEDIATE")
			if connection.execute(
				"SELECT 1 FROM gate_maintenance WHERE gate_id = ?", (update.gateId,)
			).fetchone():
				return False
			if connection.execute(
				"SELECT 1 FROM flight_departures WHERE flight_id = ?", (update.flightId,)
			).fetchone():
				return False
			occupied = connection.execute(
				"SELECT flight_id FROM gate_assignments WHERE gate_id = ?",
				(update.gateId,),
			).fetchone()
			if occupied is not None and occupied[0] != update.flightId:
				connection.rollback()
				return False
			connection.execute(
				"DELETE FROM gate_assignments WHERE flight_id = ?",
				(update.flightId,),
			)
			connection.execute(
				"INSERT INTO gate_assignments (gate_id, flight_id, terminal) VALUES (?, ?, ?)",
				(update.gateId, update.flightId, update.terminal),
			)
			connection.execute(
				"""
				INSERT INTO gate_updates (
					update_id, previous_gate_id, timestamp, update_type,
					status, flight_id, gate_id, terminal, eta, delivered_at, crew_id
				) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
				""",
				(
					update.updateId, update.previousGateId, update.timestamp.isoformat(),
					update.updateType.value, update.status.value, update.flightId,
					update.gateId, update.terminal,
					update.eta.isoformat() if update.eta is not None else None,
					update.deliveredAt.isoformat() if update.deliveredAt is not None else None,
					update.crewId,
				),
			)
		return True

	def getAssignments(self) -> tuple[tuple[str, str, str], ...]:
		with self._connect() as connection:
			return tuple(connection.execute(
				"SELECT gate_id, flight_id, terminal FROM gate_assignments"
			).fetchall())

	def getMaintenanceGates(self) -> set[str]:
		with self._connect() as connection:
			return {row[0] for row in connection.execute("SELECT gate_id FROM gate_maintenance")}

	def reportGateMaintenance(
		self, notificationId: str, crewId: int, reportedAt: datetime,
	) -> tuple[str, str] | None:
		with self._connect() as connection:
			connection.execute("BEGIN IMMEDIATE")
			assignment = connection.execute(
				"""
				SELECT u.gate_id, u.flight_id
				FROM gate_updates AS u
				JOIN gate_assignments AS a
				  ON a.flight_id = u.flight_id AND a.gate_id = u.gate_id
				WHERE u.update_id = ? AND u.crew_id = ? AND u.update_type = ?
				  AND u.rowid = (
				    SELECT MAX(rowid) FROM gate_updates
				    WHERE flight_id = u.flight_id AND update_type = ?
				  )
				""",
				(notificationId, crewId, UpdateType.ASSIGNMENT.value, UpdateType.ASSIGNMENT.value),
			).fetchone()
			if assignment is None:
				return None
			gateId, flightId = assignment
			inserted = connection.execute(
				"INSERT INTO gate_maintenance VALUES (?, ?, ?, ?) ON CONFLICT(gate_id) DO NOTHING",
				(gateId, notificationId, crewId, reportedAt.isoformat()),
			)
			if inserted.rowcount != 1:
				return None
			message = (
				f"Crew {crewId} reports gate {gateId} is under maintenance for flight {flightId}. "
				"Flight Control must select another gate."
			)
			eventId = str(uuid4())
			for recipient in ("flight_control", "flight_deck"):
				connection.execute(
					"INSERT INTO in_app_alerts VALUES (?, ?, ?, ?, ?)",
					(f"{eventId}:{recipient}", recipient, "gate_maintenance", message, reportedAt.isoformat()),
				)
		return gateId, flightId

	def saveDeparture(self, update: GateUpdate) -> bool:
		with self._connect() as connection:
			connection.execute("BEGIN IMMEDIATE")
			deleted = connection.execute(
				"DELETE FROM gate_assignments WHERE flight_id = ? AND gate_id = ?",
				(update.flightId, update.gateId),
			)
			if deleted.rowcount != 1:
				return False
			connection.execute(
				"INSERT INTO flight_departures (flight_id, departed_at) VALUES (?, ?)",
				(update.flightId, update.timestamp.isoformat()),
			)
			connection.execute(
				"""
				INSERT INTO gate_updates (
					update_id, previous_gate_id, timestamp, update_type, status,
					flight_id, gate_id, terminal, eta, delivered_at, crew_id
				) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
				""",
				(update.updateId, update.previousGateId, update.timestamp.isoformat(),
				 update.updateType.value, update.status.value, update.flightId,
				 update.gateId, update.terminal, None, None, None),
			)
		return True

	def getDepartedFlights(self) -> tuple[str, ...]:
		with self._connect() as connection:
			return tuple(row[0] for row in connection.execute("SELECT flight_id FROM flight_departures"))

	def getGateUpdates(self) -> tuple[GateUpdate, ...]:
		with self._connect() as connection:
			rows = connection.execute(
				"""
				SELECT update_id, previous_gate_id, timestamp, update_type,
				       status, flight_id, gate_id, terminal, eta, delivered_at, crew_id
				FROM gate_updates
				ORDER BY timestamp
				"""
			).fetchall()

		return tuple(
			GateUpdate(
				updateId=row[0],
				previousGateId=row[1],
				timestamp=datetime.fromisoformat(row[2]),
				updateType=UpdateType(row[3]),
				status=UpdateStatus(row[4]),
				flightId=row[5],
				gateId=row[6],
				terminal=row[7],
				eta=datetime.fromisoformat(row[8]) if row[8] else None,
				deliveredAt=datetime.fromisoformat(row[9]) if row[9] else None,
				crewId=row[10],
			)
			for row in rows
		)

	def saveNotificationAcknowledgement(
		self,
		notificationId: str,
		crewId: int,
		acknowledgedAt: datetime,
	) -> bool:
		with self._connect() as connection:
			connection.execute(
				"""
				INSERT INTO notification_acknowledgements (
					notification_id, crew_id, acknowledged_at
				) VALUES (?, ?, ?)
				ON CONFLICT(notification_id) DO UPDATE SET
					crew_id = excluded.crew_id,
					acknowledged_at = excluded.acknowledged_at
				""",
				(notificationId, crewId, acknowledgedAt.isoformat()),
			)
		return True

	def getAcknowledgedNotifications(self) -> tuple[str, ...]:
		with self._connect() as connection:
			rows = connection.execute(
				"""
				SELECT notification_id
				FROM notification_acknowledgements
				ORDER BY acknowledged_at
				"""
			).fetchall()
		return tuple(row[0] for row in rows)

	def saveNotificationReceipt(
		self, notificationId: str, crewId: int, receivedAt: datetime,
	) -> None:
		with self._connect() as connection:
			connection.execute(
				"INSERT INTO notification_receipts VALUES (?, ?, ?) ON CONFLICT(notification_id) DO NOTHING",
				(notificationId, crewId, receivedAt.isoformat()),
			)

	def getReceivedNotifications(self) -> tuple[str, ...]:
		with self._connect() as connection:
			return tuple(row[0] for row in connection.execute(
				"SELECT notification_id FROM notification_receipts"
			))

	def saveGroundsCrewReadiness(
		self,
		crewId: int,
		checklist: str,
		recordedAt: datetime,
		notificationId: str | None = None,
	) -> bool:
		with self._connect() as connection:
			connection.execute("BEGIN IMMEDIATE")
			message = f"Crew {crewId} reports departure readiness."
			if notificationId is not None:
				assignment = connection.execute(
					"""
					SELECT u.flight_id, u.gate_id, u.terminal
					FROM gate_updates AS u
					JOIN gate_assignments AS a
					  ON a.flight_id = u.flight_id AND a.gate_id = u.gate_id
					WHERE u.update_id = ? AND u.crew_id = ? AND u.update_type = ?
					  AND u.rowid = (
					    SELECT MAX(rowid) FROM gate_updates
					    WHERE flight_id = u.flight_id AND update_type = ?
					  )
					""",
					(notificationId, crewId, UpdateType.ASSIGNMENT.value, UpdateType.ASSIGNMENT.value),
				).fetchone()
				if assignment is None:
					return False
				flightId, gateId, terminal = assignment
				message = f"Crew {crewId} reports departure readiness for flight {flightId}, terminal {terminal}, gate {gateId}."
			connection.execute(
				"""
				INSERT INTO grounds_crew_readiness (
					crew_id, checklist, recorded_at, notification_id
				) VALUES (?, ?, ?, ?)
				ON CONFLICT(crew_id) DO UPDATE SET
					checklist = excluded.checklist,
					recorded_at = excluded.recorded_at,
					notification_id = excluded.notification_id
				""",
				(crewId, checklist.strip(), recordedAt.isoformat(), notificationId),
			)
			eventId = str(uuid4())
			for recipient in ("flight_control", "flight_deck"):
				connection.execute(
					"""
					INSERT INTO in_app_alerts
						(alert_id, recipient, kind, message, created_at)
					VALUES (?, ?, ?, ?, ?)
					""",
					(
						f"{eventId}:{recipient}", recipient, "readiness",
						message,
						recordedAt.isoformat(),
					),
				)
		return True

	def saveAlert(
		self, alertId: str, recipient: str, kind: str, message: str, createdAt: datetime,
	) -> None:
		with self._connect() as connection:
			connection.execute(
				"INSERT INTO in_app_alerts (alert_id, recipient, kind, message, created_at) VALUES (?, ?, ?, ?, ?)",
				(alertId, recipient, kind, message, createdAt.isoformat()),
			)

	def recordOverdueNotifications(self, checkedAt: datetime) -> None:
		with self._connect() as connection:
			connection.execute(
				"""
				INSERT INTO in_app_alerts (alert_id, recipient, kind, message, created_at)
				SELECT 'unreceived:' || update_id, 'flight_control', 'unreceived',
				       'Flight ' || flight_id || ' notification was not received by the crew page within 3 minutes. Use manual follow-up.',
				       ?
				FROM gate_updates
				WHERE update_type = ?
				  AND notification_is_overdue(timestamp, ?)
				  AND NOT EXISTS (
				      SELECT 1 FROM notification_receipts
				      WHERE notification_id = gate_updates.update_id
				        AND receipt_is_timely(received_at, gate_updates.timestamp)
				  )
				  AND NOT EXISTS (
				      SELECT 1 FROM notification_acknowledgements
				      WHERE notification_id = gate_updates.update_id
				        AND receipt_is_timely(acknowledged_at, gate_updates.timestamp)
				  )
				ON CONFLICT(alert_id) DO NOTHING
				""",
				(checkedAt.isoformat(), UpdateType.ASSIGNMENT.value, checkedAt.isoformat()),
			)

	def getAlerts(self, recipient: str) -> tuple[tuple[str, str, str, str], ...]:
		with self._connect() as connection:
			return tuple(connection.execute(
				"""
				SELECT alert_id, kind, message, created_at FROM in_app_alerts
				WHERE recipient = ? ORDER BY created_at DESC, alert_id
				""",
				(recipient,),
			).fetchall())

	def getGroundsCrewReadiness(
		self,
	) -> tuple[tuple[int, str, str], ...]:
		with self._connect() as connection:
			rows = connection.execute(
				"""
				SELECT crew_id, checklist, recorded_at
				FROM grounds_crew_readiness
				ORDER BY crew_id
				"""
			).fetchall()
		return tuple(rows)
