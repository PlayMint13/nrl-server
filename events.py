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


import json as __json
from pathlib import Path as __P
try:
    _EVENT_CAL = __json.loads((__P(__file__).parent / "data" / "official" / "event_calendar.json").read_text(encoding="utf-8")).get("calendar") or {}
except Exception:
    _EVENT_CAL = {}


def _ec_active(cal):
    sd, ed = cal.get("startDate"), cal.get("endDate")
    t = today_utc()
    return bool(sd and ed and sd <= t <= ed)


def _ec_state(u):
    st = u.get("eventCalendar")
    if not isinstance(st, dict) or st.get("calendarId") != _EVENT_CAL.get("id"):
        st = {"calendarId": _EVENT_CAL.get("id"), "collectedDays": 0, "lastCollectedDay": None, "txns": {}}
        u["eventCalendar"] = st
    st.setdefault("txns", {})
    return st


def _ec_progress(st):
    total = len(_EVENT_CAL.get("days") or [])
    collected = int(st.get("collectedDays") or 0)
    return {"collectedDays": collected, "totalDays": total,
            "lastCollectedDay": st.get("lastCollectedDay"),
            "canClaimToday": _ec_active(_EVENT_CAL) and st.get("lastCollectedDay") != today_utc() and collected < total,
            "completed": collected >= total}


@router.get("/api/event-calendar/status")  # GetStatusAsync (MEDIDO)
def event_calendar_status(request: Request):
    from main import load
    u = find_user_loose(load(), request)
    st = _ec_state(u) if u else {"collectedDays": 0, "lastCollectedDay": None}
    return {"success": True, "error": None, "active": _ec_active(_EVENT_CAL),
            "today": today_utc(), "calendar": _EVENT_CAL, "progress": _ec_progress(st)}


@router.post("/api/event-calendar/claim")  # ClaimAsync(txnId) (MEDIDO)
async def event_calendar_claim(request: Request):
    from main import load, save
    from common import bag_add
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "code": None, "error": "USER_NOT_FOUND",
                "day": 0, "rewards": [], "cosmetics": [], "stickers": [], "progress": None}
    if not _ec_active(_EVENT_CAL):
        return {"success": False, "code": "EVENT_NOT_ACTIVE", "error": "O evento não está ativo.",
                "day": 0, "rewards": [], "cosmetics": [], "stickers": [], "progress": _ec_progress(_ec_state(u))}

    st = _ec_state(u)
    txn = str(body.get("txnId") or "")
    if txn and txn in st["txns"]:
        return {**st["txns"][txn], "progress": _ec_progress(st)}
    total = len(_EVENT_CAL.get("days") or [])
    if int(st.get("collectedDays") or 0) >= total:
        return {"success": False, "code": "ALL_CLAIMED", "error": "Tudo coletado.",
                "day": 0, "rewards": [], "cosmetics": [], "stickers": [], "progress": _ec_progress(st)}
    if st.get("lastCollectedDay") == today_utc():
        return {"success": False, "code": "ALREADY_CLAIMED_TODAY", "error": "Já coletado hoje.",
                "day": int(st["collectedDays"]), "rewards": [], "cosmetics": [], "stickers": [],
                "progress": _ec_progress(st)}

    day_num = int(st["collectedDays"]) + 1
    day = (_EVENT_CAL.get("days") or [])[day_num - 1]
    cosmetics_owned = u.setdefault("cosmetics", [])
    rewards, cosmetics, stickers = [], [], []
    for r in (day.get("rewards") or []):
        kind = r.get("kind"); rtype = r.get("type")
        if kind == "cosmetic" or rtype in ("frame", "avatar", "title"):
            owned = r.get("itemId") in cosmetics_owned
            if not owned:
                cosmetics_owned.append(r.get("itemId"))
            cosmetics.append({**r, "alreadyOwned": owned})
        elif kind == "sticker" or rtype == "sticker":
            stickers.append(r)
        else:
            bag_add(u, str(r.get("itemId")), int(r.get("amount") or 0))
            rewards.append({"itemId": str(r.get("itemId")), "amount": int(r.get("amount") or 0)})

    st["collectedDays"] = day_num
    st["lastCollectedDay"] = today_utc()
    result = {"success": True, "day": day_num, "rewards": rewards,
              "cosmetics": cosmetics, "stickers": stickers}
    if txn:
        st["txns"][txn] = result
    save(db)
    return {**result, "progress": _ec_progress(st)}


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
