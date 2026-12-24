"""TowerApi (Torre Ninja) MEDIDO das capturas parte4.
state/floors/ranking/replays servem dados medidos. A conta capturada estava TOWER_LOCKED
(precisa vencer a 24-10 da campanha), entao fight/sweep/attempts vem com o erro oficial;
auto/fight exige VIP 4. Template do state em data/official/tower_state.json, oponentes de
andar em data/official/tower_floors.json."""
import json as _json
from pathlib import Path as _P
from fastapi import APIRouter, Request

router = APIRouter(prefix="/api/tower")
_DATA = _P(__file__).parent / "data" / "official"
_LOCKED = "Após vencer a 24-10 da Campanha da Jornada, a função Torre Ninja será ativada"
_AUTO_MSG = "A Batalha Automática é exclusiva para VIP 4 ativo e libera no 30º andar (0/30)."

try:
    _STATE_TPL = _json.loads((_DATA / "tower_state.json").read_text(encoding="utf-8")).get("state", {})
except Exception:
    _STATE_TPL = {}
try:
    _FLOORS = _json.loads((_DATA / "tower_floors.json").read_text(encoding="utf-8")).get("floors", [])
except Exception:
    _FLOORS = []


@router.get("/state")                      # GetStateAsync (MEDIDO)
def tower_state():
    st = dict(_STATE_TPL)
    st["success"] = True
    st["floors"] = _FLOORS
    st["autoLockedMessage"] = _AUTO_MSG
    return st


@router.get("/floors")                     # GetFloorsAsync (MEDIDO)
def tower_floors():
    return {"success": True, "floors": _FLOORS}


@router.get("/ranking")                    # GetRankingAsync
def tower_ranking():
    # ranking e de outros jogadores; servidor solo -> vazio (shape medido)
    return {"success": True, "top": [], "me": None}


@router.get("/floors/{floor}/replays")     # GetFloorReplaysAsync(floor)
def tower_floor_replays(floor: int):
    return {"success": True, "floor": int(floor), "best": []}


@router.post("/sweep")                     # SweepAsync(txnId)  -> TOWER_LOCKED (medido)
async def tower_sweep(request: Request):
    return {"success": False, "code": "TOWER_LOCKED", "error": _LOCKED}


@router.post("/attempts/purchase")         # PurchaseAttemptAsync -> TOWER_LOCKED (medido)
async def tower_purchase_attempt(request: Request):
    return {"success": False, "code": "TOWER_LOCKED", "error": _LOCKED}


@router.post("/auto/fight")                # AutoFightAsync -> AUTO_VIP_REQUIRED (medido)
async def tower_auto_fight(request: Request):
    return {"success": False, "code": "AUTO_VIP_REQUIRED", "error": _AUTO_MSG}


@router.post("/chests/open")               # OpenChestAsync(floor) -> NO_PENDING_CHEST (medido)
async def tower_chest_open(request: Request):
    return {"success": False, "code": "NO_PENDING_CHEST",
            "error": "Nenhum Baú da Torre esperando para ser aberto."}
