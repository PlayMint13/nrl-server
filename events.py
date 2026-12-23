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


import json as _json
from pathlib import Path as _P
try:
    _ENERGY_CFG = _json.loads((_P(__file__).parent / "data" / "official" / "energy_purchase.json").read_text(encoding="utf-8"))
except Exception:
    _ENERGY_CFG = {}
_ENERGY_COSTS = _ENERGY_CFG.get("costByPurchase") or [20, 30, 50, 70, 90, 120]
_ENERGY_AMOUNT = int(_ENERGY_CFG.get("amountPerPurchase") or 120)


def _energy_cost(purchases_today):
    i = max(0, min(int(purchases_today), len(_ENERGY_COSTS) - 1))
    return int(_ENERGY_COSTS[i])


@router.post("/api/energy/purchase")       # BuyEnergyAsync(expectedCost)
async def energy_purchase(request: Request):
    """MEDIDO (capturas A7): +120 energia por compra; custo gold escala por compra do dia
    (20,30,50,...); txnId obrigatorio (idempotencia); purchasesToday reseta diariamente."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    energy = int((u or {}).get("energy") or 0)
    gold = int((u or {}).get("gold") or 0)

    def _fail(err, extra=None):
        out = {"success": False, "previousEnergy": energy, "newEnergy": energy,
               "amount": 0, "code": None, "error": err,
               "goldSpent": None, "newGoldBalance": gold,
               "purchasesToday": 0, "nextCost": None}
        if extra:
            out.update(extra)
        return out

    txn = str(body.get("txnId") or "")
    if not txn:
        return _fail("Validation failed", {"details": [
            {"code": "invalid_type", "expected": "string", "received": "undefined",
             "path": ["txnId"], "message": "txnId é obrigatório"}]})
    if u is None:
        return _fail("USER_NOT_FOUND")

    state = u.setdefault("energyBuy", {"purchasesToday": 0, "resetDate": today_utc(), "txns": {}})
    if state.get("resetDate") != today_utc():
        state["purchasesToday"] = 0
        state["resetDate"] = today_utc()
    # idempotencia por txnId
    prev = (state.get("txns") or {}).get(txn)
    if prev:
        out = dict(prev)
        out["idempotent"] = True
        return out

    today_count = int(state.get("purchasesToday") or 0)
    cost = _energy_cost(today_count)
    if gold < cost:
        return _fail("INSUFFICIENT_GOLD", {"nextCost": cost})

    u["gold"] = gold - cost
    u["energy"] = energy + _ENERGY_AMOUNT
    state["purchasesToday"] = today_count + 1
    result = {"success": True, "newEnergy": int(u["energy"]), "previousEnergy": energy,
              "amount": _ENERGY_AMOUNT, "idempotent": False, "goldSpent": cost,
              "newGoldBalance": int(u["gold"]), "purchasesToday": state["purchasesToday"],
              "nextCost": _energy_cost(state["purchasesToday"])}
    state.setdefault("txns", {})[txn] = {k: v for k, v in result.items() if k != "idempotent"}
    save(db)
    return result
