"""NinjaTowerApi (3.3.2, shapes medidos no metadata):
  GET  /api/tower/state                  -> NinjaTowerStateResponse
  GET  /api/tower/floors?from=&to=       -> NinjaTowerFloorsResponse
  POST /api/tower/sweep                  body {txnId} -> NinjaTowerSweepResponse
  POST /api/tower/auto/fight             -> NinjaTowerAutoFightResponse
  POST /api/tower/attempts/purchase      -> NinjaTowerPurchaseResponse
  POST /api/tower/chests/open            body {floor?} -> NinjaTowerChestOpenResponse
  GET  /api/tower/ranking                -> NinjaTowerRankingResponse
  GET  /api/tower/floors/{floor}/replays -> NinjaTowerFloorReplaysResponse

NAO MEDIDO: geracao de andares (inimigos, recompensas, custo de tentativa/compra,
  sweep, drops de bau, ranking) — nada disso veio nos artefatos. Torre fica DESATIVADA
  (state.enabled=false, listas vazias) e as acoes devolvem *_NOT_MEASURED com o shape
  exato do DTO, sem inventar andar/recompensa.
"""
from fastapi import APIRouter, Request

router = APIRouter(prefix="/api/tower")


def _state_payload():
    return {
        "success": True, "error": None, "code": None, "enabled": False,
        "floor": 0, "bestFloor": 0, "autoLockedMessage": "",
        "attemptsLeft": 0, "freeAttemptsPerDay": 0, "usedToday": 0,
        "purchasedToday": 0, "maxPurchasesPerDay": 0, "purchasesLeft": 0,
        "nextPurchaseCost": 0, "canPurchase": False, "resetAt": None,
        "coinItemId": None, "chestItemId": None,
        "milestoneEvery": 0, "nextMilestone": 0,
        "pendingChests": [], "sweepFloor": 0,
    }


@router.get("/state")                      # GetStateAsync
def tower_state():
    return _state_payload()


@router.get("/floors")                     # GetFloorsAsync(from, to)
def tower_floors():
    return {"success": False, "error": "TOWER_FLOORS_NOT_MEASURED", "floors": []}


@router.post("/sweep")                     # SweepAsync(txnId)
async def tower_sweep(request: Request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    return {"success": False, "error": "TOWER_SWEEP_NOT_MEASURED", "code": None,
            "floor": 0, "rewards": [], "attemptsLeft": 0, "freeAttemptsPerDay": 0,
            "usedToday": 0, "purchasedToday": 0, "maxPurchasesPerDay": 0,
            "purchasesLeft": 0, "nextPurchaseCost": 0, "canPurchase": False}


@router.post("/auto/fight")                # AutoFightAsync(body)
async def tower_auto_fight(request: Request):
    return {"success": False, "error": "TOWER_AUTO_FIGHT_NOT_MEASURED",
            "code": None, "fights": []}


@router.post("/attempts/purchase")         # PurchaseAttemptAsync
async def tower_purchase_attempt(request: Request):
    from main import load
    from common import find_user_loose
    u = find_user_loose(load(), request)
    return {"success": False, "error": "TOWER_ATTEMPT_COST_NOT_MEASURED", "code": None,
            "goldRemaining": int((u or {}).get("gold") or 0), "costApplied": 0,
            "attemptsLeft": 0, "purchasedToday": 0, "maxPurchasesPerDay": 0,
            "purchasesLeft": 0, "nextPurchaseCost": 0, "canPurchase": False}


@router.post("/chests/open")               # OpenChestAsync(floor)
async def tower_chest_open(request: Request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    return {"success": False, "error": "TOWER_CHEST_NOT_MEASURED", "code": None,
            "floor": int(body.get("floor") or 0), "amount": 0, "rewards": [],
            "pendingChests": []}


@router.get("/ranking")                    # GetRankingAsync
def tower_ranking():
    return {"success": False, "error": "TOWER_RANKING_NOT_MEASURED", "top": [], "me": None}


@router.get("/floors/{floor}/replays")     # GetFloorReplaysAsync(floor)
def tower_floor_replays(floor: int):
    return {"success": False, "error": "TOWER_REPLAYS_NOT_MEASURED", "floor": int(floor),
            "best": [], "first": None, "recent": []}
