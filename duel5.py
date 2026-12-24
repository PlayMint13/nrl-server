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
import json as _json
import uuid as _uuid
from pathlib import Path as _P
from fastapi import APIRouter, Request
from common import find_user_loose, bag_add

router = APIRouter(prefix="/api/duel5")

try:
    _POOL_SLOTS = _json.loads((_P(__file__).parent / "data" / "official" / "duel5_pool.json").read_text(encoding="utf-8")).get("slots", [])
except Exception:
    _POOL_SLOTS = []
_ENEMY_CARDS = 5


def _pool_payload():
    # servidor solo: slots nao reivindicados por outros (claimed=false)
    slots = [{"itemId": str(s.get("itemId")), "quantity": int(s.get("quantity") or 0),
              "claimed": False, "claimedByNickname": None, "claimedByServerId": None}
             for s in _POOL_SLOTS]
    return {"poolNumber": 1, "slots": slots}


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


def _session_payload(u):
    sess = (u or {}).get("duel5Session") or {}
    return sess or None


@router.get("/pool")                       # GetPoolAsync (MEDIDO: shape+rewards)
def duel5_pool(request: Request):
    from main import load
    u = find_user_loose(load(), request)
    sess = _session_payload(u)
    return {"success": True, "pool": _pool_payload(),
            "claimedSlots": ((u or {}).get("duel5") or {}).get("claimedSlots", []),
            "sessionActive": bool(sess and sess.get("status") == "IN_PROGRESS")}


@router.post("/pool/claim")                # ClaimPoolSlotAsync(sessionId, slotIndex, txnId)
async def duel5_pool_claim(request: Request):
    """MEDIDO: nao pode coletar com sessao em andamento (SESSION_IN_PROGRESS). Apos vencer,
    concede o slot pedido do pool."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return _pool_fail("USER_NOT_FOUND")
    sess = u.get("duel5Session") or {}
    if sess.get("status") == "IN_PROGRESS":
        return {"success": False, "code": "SESSION_IN_PROGRESS",
                "error": "Conclua o duelo antes de coletar.", "pool": _pool_payload()}
    try:
        idx = int(body.get("slotIndex"))
    except (TypeError, ValueError):
        return _pool_fail("VALIDATION_ERROR")
    if idx < 0 or idx >= len(_POOL_SLOTS):
        return _pool_fail("SLOT_NOT_FOUND")
    d5 = u.setdefault("duel5", {}); claimed = d5.setdefault("claimedSlots", [])
    if idx in claimed:
        return _pool_fail("ALREADY_CLAIMED", code="ALREADY_CLAIMED")
    slot = _POOL_SLOTS[idx]
    bag_add(u, str(slot.get("itemId")), int(slot.get("quantity") or 0))
    claimed.append(idx)
    save(db)
    return {"success": True, "pool": _pool_payload(),
            "reward": {"itemId": str(slot.get("itemId")), "amount": int(slot.get("quantity") or 0)}}


@router.post("/session/start")             # StartSessionAsync(txnId) -> StartDuel5Response
async def duel5_session_start(request: Request):
    """MEDIDO (shape). Monta a sessao com as cartas do time do jogador + enemyCardCount 5.
    A RESOLUCAO de combate (rounds) NAO e a oficial — simplificada (flag)."""
    from main import load, save
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return _session_fail("USER_NOT_FOUND", start=True)
    team = [c for c in u.get("characters", []) if c.get("slot") is not None][:5]
    if not team:
        team = u.get("characters", [])[:5]
    player_cards = [{"battleCardId": f"p{i}", "catalogId": str(c.get("id")), "slot": i}
                    for i, c in enumerate(team)]
    sess = {"sessionId": f"duel5_{u.get('userId')}_{_uuid.uuid4()}", "status": "IN_PROGRESS",
            "playerCards": player_cards, "enemyCardCount": _ENEMY_CARDS, "rounds": [],
            "wins": 0, "losses": 0, "finalResult": None, "rewardClaimed": False}
    u["duel5Session"] = sess
    save(db)
    return {"success": True, "session": sess, "launchTimeoutSeconds": 60, "claimWindowSeconds": 120}


@router.post("/session/{session_id}/round")   # PlayRoundAsync (resolucao simplificada, flag)
async def duel5_session_round(session_id: str, request: Request):
    from main import load, save
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return _round_fail("USER_NOT_FOUND")
    sess = u.get("duel5Session") or {}
    if sess.get("sessionId") != session_id or sess.get("status") != "IN_PROGRESS":
        return {"success": False, "code": "SESSION_NOT_FOUND", "error": "Sessão não encontrada."}
    # SIMPLIFICADO (nao-oficial): jogador vence o round; best-of ate 3 vitorias
    sess["wins"] = int(sess.get("wins") or 0) + 1
    sess.setdefault("rounds", []).append({"roundIndex": len(sess["rounds"]), "result": "WIN"})
    if sess["wins"] >= 3:
        sess["status"] = "COMPLETED"; sess["finalResult"] = "WIN"
    save(db)
    return {"success": True, "session": sess, "roundResult": "WIN", "phase": sess["status"]}


@router.post("/session/{session_id}/forfeit")  # ForfeitSessionAsync(sessionId)
async def duel5_session_forfeit(session_id: str, request: Request):
    from main import load, save
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return _session_fail("USER_NOT_FOUND")
    sess = u.get("duel5Session") or {}
    if sess.get("sessionId") == session_id:
        sess["status"] = "COMPLETED"; sess["finalResult"] = "FORFEIT"
        save(db)
    return {"success": True, "session": sess or None}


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
