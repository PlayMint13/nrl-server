"""FormationApi (shapes medidos no metadata 3.3.2):
  GET  /api/formation            -> FormationTeamsResponse {success, teams:{key:[uid]}, leaders:{key:uid}, error}
  POST /api/formation            body {key, slots:[uid], leaderUid} -> FormationTeamsResponse
  GET  /api/formation/arena      -> ArenaDefenseResponse {success, slots, leaderUid, error}
  POST /api/formation/arena      body {slots, leaderUid} -> ArenaDefenseResponse
  GET  /api/formation/ninja-war  -> NinjaWarFormationResponse
  POST /api/formation/ninja-war  body {slots, leaderUid} -> NinjaWarFormationResponse

Chaves de contexto (enum FormationContext do cliente, medido):
  Standard, Survival, GhostKingdom, JourneyFriend, Dojo, RankingDefense, WeekendRanked.
Estado por conta em user['formations'] = {key: {slots:[uid], leaderUid}}.
Validacao: uids precisam existir na conta e nao repetir (erro VALIDATION_ERROR).
"""
from fastapi import APIRouter, Request
from common import find_user_loose

router = APIRouter(prefix="/api/formation")


def _owns(u, uid):
    return any(c.get("uid") == uid for c in u.get("characters", []))


def _clean(u, slots, leader):
    slots = [s for s in (slots or []) if s]
    if len(set(slots)) != len(slots):
        return None
    for s in slots:
        if not _owns(u, s):
            return None
    if leader and not _owns(u, leader):
        return None
    if not leader and slots:
        leader = slots[0]
    return {"slots": slots, "leaderUid": leader}


def _team_state(u):
    return u.setdefault("formations", {})


@router.get("")                           # FormationTeamsResponse
def formation_get(request: Request):
    from main import load
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "teams": {}, "leaders": {}, "error": "USER_NOT_FOUND"}
    st = _team_state(u)
    if not st:
        # default: time atual (Standard) montado a partir dos slots da conta
        slots = [c["uid"] for c in sorted(u.get("characters", []),
                                           key=lambda c: (c.get("slot") is None, c.get("slot") or 0))
                 if c.get("slot") is not None]
        if slots:
            st["Standard"] = {"slots": slots, "leaderUid": u.get("leaderUID") or slots[0]}
    teams = {k: list(v.get("slots", [])) for k, v in st.items()}
    leaders = {k: v.get("leaderUid") for k, v in st.items()}
    return {"success": True, "teams": teams, "leaders": leaders, "error": None}


@router.post("")                          # FormationTeamsResponse
async def formation_save(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "teams": {}, "leaders": {}, "error": "USER_NOT_FOUND"}
    key = str(body.get("key") or "")
    clean = _clean(u, body.get("slots"), body.get("leaderUid"))
    if not key or clean is None:
        st = _team_state(u)
        return {"success": False, "teams": {k: list(v.get("slots", [])) for k, v in st.items()},
                "leaders": {k: v.get("leaderUid") for k, v in st.items()},
                "error": "VALIDATION_ERROR"}
    st = _team_state(u)
    st[key] = clean
    save(db)
    return {"success": True, "teams": {k: list(v.get("slots", [])) for k, v in st.items()},
            "leaders": {k: v.get("leaderUid") for k, v in st.items()}, "error": None}


# ---- arena defense / ninja war ------------------------------------------------

def _get_single(u, field):
    st = u.get(field) or {}
    return {"success": True, "slots": list(st.get("slots", [])),
            "leaderUid": st.get("leaderUid"), "error": None}


async def _save_single(request, field):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "slots": [], "leaderUid": None, "error": "USER_NOT_FOUND"}
    clean = _clean(u, body.get("slots"), body.get("leaderUid"))
    if clean is None:
        return {"success": False, "slots": [], "leaderUid": None, "error": "VALIDATION_ERROR"}
    u[field] = clean
    save(db)
    return {"success": True, "slots": clean["slots"], "leaderUid": clean["leaderUid"], "error": None}


@router.get("/arena")
def arena_get(request: Request):
    from main import load
    u = find_user_loose(load(), request)
    if u is None:
        return {"success": False, "slots": [], "leaderUid": None, "error": "USER_NOT_FOUND"}
    return _get_single(u, "arenaDefense")


@router.post("/arena")
async def arena_save(request: Request):
    return await _save_single(request, "arenaDefense")


@router.get("/ninja-war")
def ninja_war_get(request: Request):
    from main import load
    u = find_user_loose(load(), request)
    if u is None:
        return {"success": False, "slots": [], "leaderUid": None, "error": "USER_NOT_FOUND"}
    return _get_single(u, "ninjaWarFormation")


@router.post("/ninja-war")
async def ninja_war_save(request: Request):
    return await _save_single(request, "ninjaWarFormation")
