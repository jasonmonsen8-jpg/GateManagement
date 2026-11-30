from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request

from common.models import ExternalScheduleUpdate
from gate_assignment_service.models import GateUpdate
from gate_assignment_service.service import GateRegulator

class ExternalIntegrationGateway:
	def __init__(self, regulator: GateRegulator) -> None:
		self.regulator = regulator

	def applyScheduleUpdate(
		self,
		update: ExternalScheduleUpdate,
	) -> bool:
		return self.regulator.applyExternalScheduleUpdate(update)


class NotificationDeliveryAdapter:
	def __init__(self, webhookUrl: str | None = None) -> None:
		self.webhookUrl = webhookUrl

	def deliver(self, update: GateUpdate) -> bool:
		if not self.webhookUrl:
			return True
		payload = json.dumps(update.getNotificationPayload(), default=str).encode("utf-8")
		if urllib.parse.urlparse(self.webhookUrl).scheme not in {"http", "https"}:
			return False
		for attempt in range(3):
			try:
				request = urllib.request.Request(
					self.webhookUrl,
					data=payload,
					headers={"Content-Type": "application/json"},
					method="POST",
				)
				with urllib.request.urlopen(request, timeout=5.0) as response:
					if 200 <= response.status < 300:
						return True
			except Exception:
				pass
			if attempt < 2:
				time.sleep(0.25 * (2 ** attempt))
		return False
