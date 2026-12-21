"""DojoApi (3.3.2, shapes medidos no metadata; campos publicos -> camelCase):
  GET  /api/dojo/formations             -> DojoFormationsResponse {success, teams:{key:{slots,leaderUid}}, error, code}
  POST /api/dojo/formations             body {teams:{key:{slots:[uid],leaderUid}}} -> DojoFormationsResponse
  GET  /api/dojo/formations/{userId}    -> DojoPublicFormationsResponse
  GET  /api/dojo/ranking/top20          -> DojoWindowResponse
  GET  /api/dojo/ranking/window         -> DojoWindowResponse
  GET  /api/dojo/rewards/info           -> DojoRewardsInfoResponse
  POST /api/dojo/series/start           body {opponentUserId, txnId} -> DojoSeriesResponse
  GET  /api/dojo/series/{seriesId}      -> DojoSeriesResponse
  POST /api/dojo/series/{seriesId}/claim   -> DojoSeriesResponse
  POST /api/dojo/series/{seriesId}/forfeit -> DojoSeriesResponse
  POST /api/dojo/series/{seriesId}/next    -> DojoSeriesResponse

DADOS MEDIDOS: DojoTeamRequest {slots:List<string>, leaderUid}; DTOs de response.
IMPLEMENTADO: formacoes salvas por conta (validando uids possuidos) — estado de forma, sem
  regra de jogo inventada. Limites (MaxPorTime/SlotCount/TeamKeys) NAO MEDIDOS: aceita as
  chaves enviadas pelo cliente.
NAO MEDIDO (erro explicito, sem inventar): ranking/posicao/ligas, tiers e horarios de
  recompensa (dailyHourBrt/weekly*), pareamento e serie de 3 jogos (oponente, medalhas,
  posicao). Tudo retorna *_NOT_MEASURED com o shape exato do DTO.
"""
from fastapi import APIRouter, Request
from common import find_user_loose

router = APIRouter(prefix="/api/dojo")


def _teams_out(u):
    st = (u or {}).get("dojoFormations") or {}
    return {str(k): {"slots": list((v or {}).get("slots") or []),
                     "leaderUid": (v or {}).get("leaderUid")} for k, v in st.items()}


def _formations_resp(u, success=True, error=None, code=None):
    return {"success": success, "teams": _teams_out(u) if success else {}, "error": error,
            "code": code}


def _owns(u, uid):
    return any(c.get("uid") == uid for c in (u or {}).get("characters", []))


@router.get("/formations")                 # GetFormationsAsync
def dojo_formations(request: Request):
    from main import load
    u = find_user_loose(load(), request)
    if u is None:
        return _formations_resp(None, success=False, error="USER_NOT_FOUND")
    return _formations_resp(u)


@router.post("/formations")                # SaveFormationsAsync(teams)
async def dojo_save_formations(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    raw = body.get("teams", body.get("Teams"))
    if not isinstance(raw, dict):
        return _formations_resp(None, success=False, error="VALIDATION_ERROR")
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return _formations_resp(None, success=False, error="USER_NOT_FOUND")
    clean = {}
    for key, team in raw.items():
        if not isinstance(team, dict):
            return _formations_resp(u, success=False, error="VALIDATION_ERROR")
        slots = [s for s in (team.get("slots") or []) if s]
        leader = team.get("leaderUid")
        if len(set(slots)) != len(slots):
            return _formations_resp(u, success=False, error="VALIDATION_ERROR")
        if any(not _owns(u, s) for s in slots):
            return _formations_resp(u, success=False, error="VALIDATION_ERROR")
        if leader and not _owns(u, leader):
            return _formations_resp(u, success=False, error="VALIDATION_ERROR")
        if not leader and slots:
            leader = slots[0]
        clean[str(key)] = {"slots": slots, "leaderUid": leader}
    u["dojoFormations"] = clean
    save(db)
    return _formations_resp(u)


def _public_formations_resp(user_id, u, error=None, success=True):
    teams = []
    if u is not None:
        cats = {str(c.get("uid")): c for c in u.get("characters", [])}
        for idx, (key, team) in enumerate((u.get("dojoFormations") or {}).items()):
            chars = []
            leader = (team or {}).get("leaderUid")
            for i, uid in enumerate((team or {}).get("slots") or []):
                c = cats.get(str(uid))
                if c is None:
                    continue
                chars.append({"characterUid": c["uid"], "catalogId": str(c["id"]),
                              "star": c.get("star"), "level": int(c.get("level") or 1),
                              "slot": i, "isLeader": uid == leader})
            teams.append({"index": idx, "hidden": False, "count": len(chars),
                          "characters": chars})
    return {"success": success, "userId": str(user_id or ""), "isBot": False,
            "position": None, "league": None,
            "nickname": (u or {}).get("nickname") or "", "teams": teams, "error": error}


@router.get("/formations/{user_id}")       # GetPublicFormationsAsync(userId)
def dojo_public_formations(user_id: str, request: Request):
    from main import load
    db = load()
    u = db.get("users", {}).get(user_id)
    if u is None:
        u = next((x for x in db.get("users", {}).values()
                  if x.get("accountUserId") == user_id or x.get("userId") == user_id), None)
    if u is None:
        return _public_formations_resp(user_id, None, error="USER_NOT_FOUND", success=False)
    return _public_formations_resp(user_id, u)


def _window_fail(error):
    return {"success": False, "myPos": 0, "entries": [], "error": error}


@router.get("/ranking/top20")              # GetTop20Async
def dojo_top20():
    return _window_fail("DOJO_RANKING_NOT_MEASURED")


@router.get("/ranking/window")             # GetRankWindowAsync
def dojo_rank_window():
    return _window_fail("DOJO_RANKING_NOT_MEASURED")


@router.get("/rewards/info")               # GetRewardsInfoAsync
def dojo_rewards_info():
    return {"success": False, "myPos": 0, "dailyMedals": 0, "weeklyMedals": 0,
            "weeklyGoldPreview": 0, "dailyHourBrt": 0, "weeklyWeekday": 0,
            "weeklyHourBrt": 0, "dailyTiers": [], "weeklyTiers": [],
            "error": "DOJO_REWARDS_NOT_MEASURED"}


def _series_fail(error, code=None):
    return {"success": False, "code": code, "error": error, "series": None, "game": None,
            "medals": 0, "newPosition": None, "previousPosition": None}


@router.post("/series/start")              # StartSeriesAsync(opponentUserId, txnId)
async def dojo_series_start(request: Request):
    try:
        await request.json()
    except Exception:
        pass
    return _series_fail("DOJO_SERIES_NOT_MEASURED")


@router.get("/series/{series_id}")         # GetSeriesAsync(seriesId)
def dojo_series_get(series_id: str):
    return _series_fail("DOJO_SERIES_NOT_MEASURED")


@router.post("/series/{series_id}/claim")  # ClaimSeriesAsync(seriesId)
async def dojo_series_claim(series_id: str, request: Request):
    return _series_fail("DOJO_SERIES_NOT_MEASURED")


@router.post("/series/{series_id}/forfeit")  # ForfeitSeriesAsync(seriesId)
async def dojo_series_forfeit(series_id: str, request: Request):
    return _series_fail("DOJO_SERIES_NOT_MEASURED")


@router.post("/series/{series_id}/next")   # NextGameAsync(seriesId)
async def dojo_series_next(series_id: str, request: Request):
    return _series_fail("DOJO_SERIES_NOT_MEASURED")
