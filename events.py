"""EventCalendarApi + EnergyApi (3.3.2, shapes medidos no metadata):
  GET  /api/event-calendar/status -> EventCalendarStatusResponse (auto-props -> PascalCase)
       {Success, Error, Active, Today, Calendar, Progress}
  POST /api/event-calendar/claim  body {txnId} -> EventCalendarClaimResponse (PascalCase)
  POST /api/energy/purchase       body {txnId, expectedCost} -> EnergyPurchaseResponse
       (campos publicos -> camelCase)

NAO MEDIDO: calendario de eventos (EventCalendarInfoDto/dias/recompensas) e custo/quantidade
  da compra de energia (config do cliente/servidor nao veio nos artefatos). Estado inativo e
  erro explicito — nao inventa evento nem preco.
"""
from fastapi import APIRouter, Request
from common import find_user_loose, today_utc

router = APIRouter()


@router.get("/api/event-calendar/status")  # GetStatusAsync
def event_calendar_status():
    return {"Success": True, "Error": None, "Active": False, "Today": today_utc(),
            "Calendar": None, "Progress": None}


@router.post("/api/event-calendar/claim")  # ClaimAsync(txnId)
async def event_calendar_claim(request: Request):
    try:
        await request.json()
    except Exception:
        pass
    return {"Success": False, "Code": None, "Error": "EVENT_CALENDAR_NOT_MEASURED",
            "Day": 0, "Rewards": [], "Cosmetics": [], "Stickers": [], "Progress": None}


@router.post("/api/energy/purchase")       # BuyEnergyAsync(expectedCost)
async def energy_purchase(request: Request):
    from main import load
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    energy = int((u or {}).get("energy") or 0)
    gold = int((u or {}).get("gold") or 0)
    return {"success": False, "previousEnergy": str(energy), "newEnergy": energy,
            "amount": 0, "code": None, "error": "ENERGY_PURCHASE_NOT_MEASURED",
            "goldSpent": None, "newGoldBalance": gold,
            "purchasesToday": 0, "nextCost": None}
