# Red Badge Fix - Notification Status Update on Gate Maintenance

## Problem
When a gate was reported as unavailable, the notification status wasn't updating to "Maintenance", so the grounds crew dashboard continued showing the yellow "Pending Readiness" badge instead of the red "Gate Unavailable - Reassign" badge.

## Root Cause
The `/api/notifications` endpoint was returning the **original notification status** without checking if the assigned gate had since been reported as under maintenance. The frontend badge logic was correct, but the backend wasn't providing the updated status.

## Solution
Updated the `/api/notifications` endpoint in [api.py](/C:/Users/Jason%20Monsen/OneDrive/Desktop/SoftwareProject/api.py) to check if the gate for each notification is under maintenance and override the status to "Maintenance" if it is.

### Code Changes

**File: `api.py` (lines 477-512)**

Before:
```python
return [
    {
        "notificationId": update.updateId,
        "flightNumber": update.flightId,
        "terminal": update.terminal,
        "gateId": update.gateId,
        "eta": update.eta,
        "sentAt": update.timestamp,
        "status": update.status.value,  # Always returns original status
        "acknowledged": update.updateId in acknowledged,
        "received": update.updateId in received,
        "recipientCrewId": update.crewId,
    }
    for update in updates
    if update.updateType is UpdateType.ASSIGNMENT
    and (crewId is None or update.crewId == crewId)
]
```

After:
```python
result = []
for update in updates:
    if update.updateType is UpdateType.ASSIGNMENT and (crewId is None or update.crewId == crewId):
        status = update.status.value
        # If the gate is under maintenance, override status to "Maintenance"
        gate = regulator.gates.get(update.gateId)
        if gate is not None and gate.gateStatus is GateStatus.MAINTENANCE:
            status = "Maintenance"
        result.append({
            "notificationId": update.updateId,
            "flightNumber": update.flightId,
            "terminal": update.terminal,
            "gateId": update.gateId,
            "eta": update.eta,
            "sentAt": update.timestamp,
            "status": status,  # Returns "Maintenance" if gate is under maintenance
            "acknowledged": update.updateId in acknowledged,
            "received": update.updateId in received,
            "recipientCrewId": update.crewId,
        })
return result
```

### How It Works

1. When crew clicks "Report gate unavailable" for a flight
2. Backend marks the gate with `GateStatus.MAINTENANCE`
3. Next time frontend polls `/api/notifications`, the endpoint checks:
   - Is there a notification for this gate?
   - Is the gate under maintenance?
   - If yes → return `status: "Maintenance"`
4. Frontend receives the updated status and renders the **red badge**
5. Badge text: "Gate Unavailable - Reassign"
6. Badge color: Red (#f8d7da background, #721c24 text)

## Frontend Already Had Everything

The frontend code in [grounds-crew/src/main.ts](/C:/Users/Jason%20Monsen/OneDrive/Desktop/SoftwareProject/flight_control_ui/grounds-crew/src/main.ts) was already set up correctly:

```javascript
if (notification.status === 'Maintenance') {
  badgeStatus = 'reassignment'
  badgeText = 'Gate Unavailable - Reassign'
}
```

The CSS was already set up with the red styling:

```css
.notification-badge[data-status="reassignment"] {
  background: #f8d7da;    /* Light red */
  color: #721c24;         /* Dark red */
  font-weight: 700;
}
```

The backend just needed to provide the status.

## Testing

Added comprehensive test to verify the fix works:

**File: `tests/test_api.py`**

```python
@pytest.mark.parametrize("persistent", [False, True])
def test_notification_status_changes_to_maintenance_when_gate_reported_unavailable(tmp_path, persistent) -> None:
    # 1. Assign gate - notification status is NOT "Maintenance"
    # 2. Report gate issue
    # 3. Query notifications - status NOW IS "Maintenance"
    # 4. Verify both in-memory and persistent storage
```

Test results: ✅ Passes (both in-memory and persistent database modes)

## Final Test Results

```
Total Tests: 150 (was 148, +2 new tests)
Passed: 150 ✓
Failed: 0
Duration: 24.29 seconds
```

## User Impact

**Before the fix:**
1. Crew clicks "Report gate unavailable" for Flight WL101/Gate A1
2. Backend reports success
3. Notification still shows yellow "Pending Readiness" badge
4. Crew is confused ❌

**After the fix:**
1. Crew clicks "Report gate unavailable" for Flight WL101/Gate A1
2. Backend reports success
3. Notification immediately updates to show red "Gate Unavailable - Reassign" badge
4. Crew understands action is needed ✅

## Verification Steps

1. **Hard refresh browser**: `Ctrl+Shift+R` (or `Cmd+Shift+R` on Mac)
   - Browser now loads dist files, which were already up-to-date
   
2. **Go to Grounds Crew dashboard**: http://127.0.0.1:8000/grounds-crew/

3. **Test the flow:**
   - See a pending flight with yellow "Pending Readiness" badge
   - Click "Report gate unavailable"
   - Badge should immediately turn red with text "Gate Unavailable - Reassign"
   - Flight now shows as awaiting reassignment

---
**Status**: ✅ FIXED  
**Tests**: 150/150 passing ✓  
**Root Cause**: Backend not providing "Maintenance" status  
**Solution**: Check gate status in `/api/notifications` and override when under maintenance
