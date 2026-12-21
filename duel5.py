"""Duel5Api + Duel5MatchApi (3.3.2, shapes medidos no metadata; campos publicos -> camelCase):
  GET  /api/duel5/pool                     -> Duel5PoolResponse
  POST /api/duel5/pool/claim               body {sessionId, slotIndex, txnId} -> Duel5PoolResponse
  POST /api/duel5/session/start            body {txnId} -> StartDuel5Response
  POST /api/duel5/session/{sessionId}/round   body {roundIndex, playerCardIndex} -> Duel5RoundResponse
  POST /api/duel5/session/{sessionId}/forfeit -> Duel5SessionResponse
  *    /api/duel5/match/{matchId}/ready | /pick | /sync | /forfeit -> Duel5MatchResponse
       (verbos do Duel5MatchApi nao vieram no metadata; aceita GET e POST)

NAO MEDIDO: pool de cartas/recompensas, distribuicao de maos, regras de rodada/tiebreak,
  pareamento PvP (match), timeouts e janela de claim. Tudo e estado de servidor que nao
  veio nos artefatos -> erro explicito *_NOT_MEASURED com o shape exato do DTO.
"""
from fastapi import APIRouter, Request

router = APIRouter(prefix="/api/duel5")


def _pool_fail(error, code=None):
    return {"success": False, "code": code, "error": error, "pool": None, "reward": None,
            "claimWindowSeconds": 0}


def _session_fail(error, code=None, start=False):
    r = {"success": False, "code": code, "error": error, "session": None}
    if start:
        r.update({"launchTimeoutSeconds": 0, "claimWindowSeconds": 0})
    return r


def _round_fail(error, code=None):
    return {"success": False, "code": code, "error": error, "session": None, "enemyCard": None,
            "phase": None, "roundResult": None, "tiebreak": False}


def _match_fail(error, code=None):
    return {"success": False, "code": code, "error": error, "match": None, "outcome": None}


@router.get("/pool")                       # GetPoolAsync
def duel5_pool():
    return _pool_fail("DUEL5_POOL_NOT_MEASURED")


@router.post("/pool/claim")                # ClaimPoolSlotAsync(sessionId, slotIndex, txnId)
async def duel5_pool_claim(request: Request):
    try:
        await request.json()
    except Exception:
        pass
    return _pool_fail("DUEL5_POOL_NOT_MEASURED")


@router.post("/session/start")             # StartSessionAsync(txnId) -> StartDuel5Response
async def duel5_session_start(request: Request):
    try:
        await request.json()
    except Exception:
        pass
    return _session_fail("DUEL5_SESSION_NOT_MEASURED", start=True)


@router.post("/session/{session_id}/round")   # PlayRoundAsync(sessionId, roundIndex, playerCardIndex)
async def duel5_session_round(session_id: str, request: Request):
    try:
        await request.json()
    except Exception:
        pass
    return _round_fail("DUEL5_SESSION_NOT_MEASURED")


@router.post("/session/{session_id}/forfeit")  # ForfeitSessionAsync(sessionId)
async def duel5_session_forfeit(session_id: str, request: Request):
    return _session_fail("DUEL5_SESSION_NOT_MEASURED")


@router.api_route("/match/{match_id}/ready", methods=["GET", "POST"])    # ReadyAsync
async def duel5_match_ready(match_id: str, request: Request):
    return _match_fail("DUEL5_MATCH_NOT_MEASURED")


@router.api_route("/match/{match_id}/pick", methods=["GET", "POST"])     # PickAsync
async def duel5_match_pick(match_id: str, request: Request):
    return _match_fail("DUEL5_MATCH_NOT_MEASURED")


@router.api_route("/match/{match_id}/sync", methods=["GET", "POST"])     # SyncAsync
async def duel5_match_sync(match_id: str, request: Request):
    return _match_fail("DUEL5_MATCH_NOT_MEASURED")


@router.api_route("/match/{match_id}/forfeit", methods=["GET", "POST"])  # ForfeitAsync
async def duel5_match_forfeit(match_id: str, request: Request):
    return _match_fail("DUEL5_MATCH_NOT_MEASURED")
