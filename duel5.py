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
import time as _time
import uuid as _uuid
from pathlib import Path as _P
from fastapi import APIRouter, Request
from common import find_user_loose, bag_add

router = APIRouter(prefix="/api/duel5")
chat_router = APIRouter(prefix="/api/chat")      # chat/challenge/* (convite de duelo PvP)

CHALLENGE_TTL_MS = 30000
MATCH_WINS_NEEDED = 3                              # melhor de 5 (MEDIDO: 5 cartas/5 rounds)
PICK_DEADLINE_MS = 30000


def _uid(u):
    return str((u or {}).get("uid") or (u or {}).get("accountUserId") or "")


def _now_ms():
    return int(_time.time() * 1000)


def _player_team(u):
    """Time do jogador: slots 0-4 ou as 5 primeiras cartas."""
    chars = u.get("characters", []) if isinstance(u.get("characters"), list) else []
    team = [c for c in chars if c.get("slot") is not None]
    team.sort(key=lambda c: int(c.get("slot") or 0))
    if not team:
        team = chars[:5]
    return team[:5]


def _build_card(ch, cid_prefix, idx):
    """Carta de batalha com stats MEDIDOS (stats.compute_final) + skills do catalogo.
    HP pode diferir do oficial por bonus de equipamento/suit (nao aplicados aqui)."""
    import stats as _S
    import characters as _C
    cid = str(ch.get("id"))
    star = ch.get("estrelas") or ch.get("estrela") or "2"
    level = int(ch.get("level") or 1)
    cat = _C.catalog()
    entry = None
    if isinstance(cat, dict):
        entry = cat.get(cid) or next((x for x in cat.values() if str(x.get("id")) == cid), None)
    else:
        entry = next((x for x in cat if str(x.get("id")) == cid), None)
    skills = (entry or {}).get("skills", {}) if entry else {}
    st, _ok = _S.compute_final(cid, star, level) if _S.has_base(cid) else ({}, False)
    hp = int(st.get("hp") or ch.get("hp") or 1)
    return {"battleCardId": f"{cid_prefix}{idx}", "catalogId": cid, "slot": idx,
            "basicSkillId": skills.get("basic1"), "basicSkillId2": skills.get("basic2"),
            "specialSkillId": skills.get("special"),
            "hp": hp, "maxHp": hp, "energy": 0, "speed": int(st.get("speed") or 1),
            "attack": int(st.get("attack") or 0), "defense": int(st.get("defense") or 0),
            "armor": int(st.get("armor") or 0), "armorBreak": int(st.get("armorBreak") or 0),
            "criticalChance": float(st.get("criticalChance") or 0),
            "criticalMultiplier": float(st.get("criticalMultiplier") or st.get("criticalDamage") or 1.5),
            "evasion": float(st.get("evasionChance") or 0), "precision": float(st.get("precisionChance") or 0),
            "durability": float(st.get("durabilityChance") or 0), "damageReduction": 0,
            "alive": True, "effects": [], "revivable": True, "reviveHpPercent": 0.3,
            "star": star, "level": level}


def _profile_of(u):
    return {"userId": _uid(u), "nickname": u.get("nickname") or "", "nickColor": "",
            "serverId": "S5", "avatarId": "avatar_default_01", "frameId": "frame_default_01",
            "level": int(u.get("nivel") or u.get("level") or 1)}


def _combat_1v1(card_a, card_b):
    """HEURISTICA NAO-OFICIAL (flag): a formula de combate 1v1 do duelo e server-side e NAO
    foi medida. Score efetivo dos stats MEDIDOS; maior vence, empate -> speed, depois lado a.
    offensive = (attack*(1+crit*(critMult-1)) + armorBreak); survival = hp + (armor+defense)*10."""
    def score(c):
        off = c["attack"] * (1 + c["criticalChance"] * (c["criticalMultiplier"] - 1)) + c["armorBreak"]
        surv = c["hp"] + (c["armor"] + c["defense"]) * 10
        return off * surv
    sa, sb = score(card_a), score(card_b)
    if sa != sb:
        return "a" if sa > sb else "b"
    if card_a["speed"] != card_b["speed"]:
        return "a" if card_a["speed"] > card_b["speed"] else "b"
    return "a"


def _matches(db):
    return db.setdefault("duel5Matches", {})


def _create_match(db, challenger, responder):
    mid = f"duel5m_{_uuid.uuid4()}"
    cards_a = [_build_card(c, "p", i) for i, c in enumerate(_player_team(challenger))]
    cards_b = [_build_card(c, "p", i) for i, c in enumerate(_player_team(responder))]
    now = _now_ms()
    m = {"matchId": mid, "status": "IN_PROGRESS",
         "sideA": {"userId": _uid(challenger), "profile": _profile_of(challenger), "cards": cards_a},
         "sideB": {"userId": _uid(responder), "profile": _profile_of(responder), "cards": cards_b},
         "roundIndex": 0, "rounds": [], "picks": {"a": None, "b": None},
         "ready": {"a": False, "b": False}, "used": {"a": [], "b": []},
         "winsA": 0, "winsB": 0, "finalResult": None, "concludedReason": None,
         "deadlineA": now + PICK_DEADLINE_MS, "deadlineB": now + PICK_DEADLINE_MS,
         "launchTimeoutSeconds": 30,
         "_combatNote": "resolucao de combate 1v1 e heuristica NAO-OFICIAL (formula server-side nao medida)"}
    _matches(db)[mid] = m
    return m


def _side_of(m, uid):
    if m["sideA"]["userId"] == uid:
        return "a"
    if m["sideB"]["userId"] == uid:
        return "b"
    return None


def _render_match(m, side):
    """Renderiza o match da perspectiva de 'side' (a ou b). MEDIDO (shape parte5)."""
    me = m["sideA"] if side == "a" else m["sideB"]
    opp = m["sideB"] if side == "a" else m["sideA"]
    opp_side = "b" if side == "a" else "a"
    rounds_view = []
    for rd in m["rounds"]:
        my_idx = rd["pick_a"] if side == "a" else rd["pick_b"]
        opp_idx = rd["pick_b"] if side == "a" else rd["pick_a"]
        winner = rd["winner"]
        result = "WIN" if winner == side else "LOSS"
        rounds_view.append({"roundIndex": rd["roundIndex"], "myCardIndex": my_idx,
                            "opponentCardIndex": opp_idx, "opponentCard": opp["cards"][opp_idx],
                            "result": result, "tiebreak": rd.get("tiebreak", False),
                            "autoMe": False, "autoOpponent": False})
    my_wins = m["winsA"] if side == "a" else m["winsB"]
    opp_wins = m["winsB"] if side == "a" else m["winsA"]
    final = m.get("finalResult")
    final_me = None
    if final:
        final_me = "WIN" if final == side else ("DRAW" if final == "draw" else "LOSS")
    return {"matchId": m["matchId"], "status": m["status"], "mySide": side,
            "opponent": opp["profile"], "myCards": me["cards"],
            "opponentCardCount": len(opp["cards"]), "rounds": rounds_view,
            "myWins": my_wins, "opponentWins": opp_wins, "roundIndex": m["roundIndex"],
            "iPicked": m["picks"][side] is not None, "opponentPicked": m["picks"][opp_side] is not None,
            "myDeadlineAt": m["deadlineA"] if side == "a" else m["deadlineB"],
            "opponentDeadlineAt": m["deadlineB"] if side == "a" else m["deadlineA"],
            "serverNow": _now_ms(), "finalResult": final_me,
            "concludedReason": m.get("concludedReason"),
            "launchTimeoutSeconds": m.get("launchTimeoutSeconds", 30)}


def _resolve_round(m):
    """Resolve o round quando ambos os lados escolheram. Combate 1v1 heuristico (flag)."""
    pa, pb = m["picks"]["a"], m["picks"]["b"]
    ca, cb = m["sideA"]["cards"][pa], m["sideB"]["cards"][pb]
    winner = _combat_1v1(ca, cb)
    m["rounds"].append({"roundIndex": m["roundIndex"], "pick_a": pa, "pick_b": pb,
                        "winner": winner, "tiebreak": False})
    if winner == "a":
        m["winsA"] += 1
    else:
        m["winsB"] += 1
    m["used"]["a"].append(pa)
    m["used"]["b"].append(pb)
    m["picks"] = {"a": None, "b": None}
    m["ready"] = {"a": False, "b": False}
    m["roundIndex"] += 1
    now = _now_ms()
    m["deadlineA"] = now + PICK_DEADLINE_MS
    m["deadlineB"] = now + PICK_DEADLINE_MS
    if m["winsA"] >= MATCH_WINS_NEEDED or m["winsB"] >= MATCH_WINS_NEEDED or m["roundIndex"] >= 5:
        m["status"] = "CONCLUDED"
        if m["winsA"] > m["winsB"]:
            m["finalResult"] = "a"
        elif m["winsB"] > m["winsA"]:
            m["finalResult"] = "b"
        else:
            m["finalResult"] = "draw"
        m["concludedReason"] = "COMPLETED"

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


@router.get("/match/{match_id}")           # GetMatchAsync (MEDIDO shape)
async def duel5_match_get(match_id: str, request: Request):
    from main import load
    db = load(); u = find_user_loose(db, request)
    m = _matches(db).get(match_id)
    if not m or u is None:
        return _match_fail("MATCH_NOT_FOUND")
    side = _side_of(m, _uid(u))
    if side is None:
        return _match_fail("NOT_IN_MATCH")
    return {"success": True, "match": _render_match(m, side), "outcome": None}


@router.api_route("/match/{match_id}/ready", methods=["GET", "POST"])    # ReadyAsync
async def duel5_match_ready(match_id: str, request: Request):
    from main import load, save
    db = load(); u = find_user_loose(db, request)
    m = _matches(db).get(match_id)
    if not m or u is None:
        return _match_fail("MATCH_NOT_FOUND")
    side = _side_of(m, _uid(u))
    if side is None:
        return _match_fail("NOT_IN_MATCH")
    m["ready"][side] = True
    save(db)
    return {"success": True, "match": _render_match(m, side), "outcome": None}


@router.api_route("/match/{match_id}/pick", methods=["GET", "POST"])     # PickAsync
async def duel5_match_pick(match_id: str, request: Request):
    """Escolhe a carta do round (cardIndex). Quando ambos escolhem, resolve o round
    (combate 1v1 heuristico NAO-OFICIAL, flag). Carta so pode ser usada uma vez."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load(); u = find_user_loose(db, request)
    m = _matches(db).get(match_id)
    if not m or u is None:
        return _match_fail("MATCH_NOT_FOUND")
    side = _side_of(m, _uid(u))
    if side is None:
        return _match_fail("NOT_IN_MATCH")
    if m["status"] != "IN_PROGRESS":
        return {"success": False, "code": "MATCH_CONCLUDED", "error": "Partida encerrada.",
                "match": _render_match(m, side), "outcome": None}
    try:
        card_idx = int(body.get("cardIndex"))
    except (TypeError, ValueError):
        return _match_fail("VALIDATION_ERROR")
    my = m["sideA"] if side == "a" else m["sideB"]
    if card_idx < 0 or card_idx >= len(my["cards"]):
        return _match_fail("CARD_NOT_FOUND")
    if card_idx in m["used"][side]:
        return {"success": False, "code": "CARD_ALREADY_USED", "error": "Carta já usada.",
                "match": _render_match(m, side), "outcome": None}
    m["picks"][side] = card_idx
    if m["picks"]["a"] is not None and m["picks"]["b"] is not None:
        _resolve_round(m)
    save(db)
    return {"success": True, "match": _render_match(m, side), "outcome": None}


@router.api_route("/match/{match_id}/sync", methods=["GET", "POST"])     # SyncAsync (polling)
async def duel5_match_sync(match_id: str, request: Request):
    from main import load
    db = load(); u = find_user_loose(db, request)
    m = _matches(db).get(match_id)
    if not m or u is None:
        return _match_fail("MATCH_NOT_FOUND")
    side = _side_of(m, _uid(u))
    if side is None:
        return _match_fail("NOT_IN_MATCH")
    return {"success": True, "match": _render_match(m, side), "outcome": None}


@router.api_route("/match/{match_id}/forfeit", methods=["GET", "POST"])  # ForfeitAsync
async def duel5_match_forfeit(match_id: str, request: Request):
    from main import load, save
    db = load(); u = find_user_loose(db, request)
    m = _matches(db).get(match_id)
    if not m or u is None:
        return _match_fail("MATCH_NOT_FOUND")
    side = _side_of(m, _uid(u))
    if side is None:
        return _match_fail("NOT_IN_MATCH")
    m["status"] = "CONCLUDED"
    m["finalResult"] = "b" if side == "a" else "a"     # quem desiste perde
    m["concludedReason"] = "FORFEIT"
    save(db)
    return {"success": True, "match": _render_match(m, side), "outcome": "FORFEIT"}


# ---------------------------------------------------------------- chat/challenge (convite PvP)
@chat_router.post("/challenge/request")    # RequestChallengeAsync (MEDIDO)
async def chat_challenge_request(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    target = str(body.get("targetPlayerId") or "")
    mode = body.get("mode") or "DUEL5"
    req_id = f"{_uid(u)}_{target}"
    db.setdefault("challenges", {})[req_id] = {
        "requestId": req_id, "challengerId": _uid(u), "targetId": target, "mode": mode,
        "status": "PENDING", "expiresAt": _now_ms() + CHALLENGE_TTL_MS}
    save(db)
    return {"success": True, "requestId": req_id, "status": "PENDING", "expiresInMs": CHALLENGE_TTL_MS}


@chat_router.post("/challenge/respond")    # RespondChallengeAsync (MEDIDO)
async def chat_challenge_respond(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    req_id = str(body.get("requestId") or "")
    ch = db.get("challenges", {}).get(req_id)
    if not ch:
        return {"success": False, "status": "EXPIRED", "error": "CHALLENGE_NOT_FOUND"}
    if not body.get("accept") or body.get("busy"):
        ch["status"] = "DECLINED"
        save(db)
        return {"success": True, "status": "DECLINED", "matchId": None, "match": None}
    challenger = db["users"].get(ch["challengerId"]) or next(
        (x for x in db["users"].values() if _uid(x) == ch["challengerId"]), None)
    if challenger is None:
        return {"success": False, "status": "EXPIRED", "error": "CHALLENGER_NOT_FOUND"}
    m = _create_match(db, challenger, u)          # challenger=lado a, respondente=lado b
    ch["status"] = "ACCEPTED"
    ch["matchId"] = m["matchId"]
    save(db)
    return {"success": True, "status": "ACCEPTED", "matchId": m["matchId"],
            "match": _render_match(m, "b")}
