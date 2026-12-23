"""SurvivalApi (shapes medidos no metadata 3.3.2):
  GET  /api/survival/state           -> SurvivalStateResponse
  POST /api/survival/team            body {survivalTeamUIDs:[uid], survivalLeaderUid} -> SurvivalStateResponse
  POST /api/survival/battle-end      body {stageNumber, won, enemyHpRatio, playerHpRatios, battleId} -> SurvivalStateResponse
  POST /api/survival/reroll-opponent body {stageNumber} -> SurvivalStateResponse
  POST /api/survival/renew           -> SurvivalStateResponse
  POST /api/survival/auto/fight      body {txnId} -> SurvivalAutoFightResponse

MEDIDO: 15 etapas (rewards_survival_config), shape de SurvivalStateResponse/SurvivalStageDTO.
NAO MEDIDO (marcado, nao inventado):
  - geracao de oponentes: o oficial sorteia contas/bots; aqui geramos um time BOT
    deterministico a partir de data/characters_catalog.json (semente = userId+data+etapa).
  - opponentPower: formula de poder nao medida -> 0.
  - renovacoesRestantes: limite diario desconhecido -> 0 (Renew responde NO_RENEWALS_LEFT
    ate o valor ser medido; se existir data/official/survival_settings.json com
    {"renewalsPerDay": N}, usa N).
  - auto/fight: usa o motor de combate do projeto (battles.simulate) etapa a etapa.
"""
import json
import random
from pathlib import Path
from fastapi import APIRouter, Request
from common import find_user_loose, today_utc

router = APIRouter(prefix="/api/survival")
BASE = Path(__file__).parent
STAGE_COUNT = 15

_CAT = json.loads((BASE / "data" / "characters_catalog.json").read_text(encoding="utf-8"))
_CAT_BY_ID = {str(c["id"]): c for c in _CAT}
_CAT_IDS = [str(c["id"]) for c in _CAT if str(c.get("baseStar")) in ("2", "3", "4")]


def _renewals_per_day():
    p = BASE / "data" / "official" / "survival_settings.json"
    try:
        return int(json.loads(p.read_text(encoding="utf-8")).get("renewalsPerDay", 0))
    except Exception:
        return 0


def _bot_opponent(user, stage, today):
    """Time bot deterministico por (userId, data, etapa) — NAO e dado oficial."""
    seed = "%s|%s|%d" % (user.get("userId", ""), today, stage)
    rng = random.Random(seed)
    size = 3
    picks = rng.sample(_CAT_IDS, min(size, len(_CAT_IDS)))
    leader = picks[0]
    ent = _CAT_BY_ID.get(leader) or {}
    # opponentPower: MEDIDO (capturas A8) que oponentes NPC star-2 ficam na faixa ~10000-10600
    # (stages iniciais vs "jogadores" vinham 0). Sem formula exata -> valor deterministico na
    # faixa medida por (seed), escalado pela estrela. Aproximado (flag), nao a formula oficial.
    star = float(ent.get("baseStar") or 2)
    base = rng.randint(10000, 10600)             # faixa MEDIDA p/ star 2
    power = int(base * (star / 2.0))             # escala por estrela (extrapolado > star2)
    return {
        "opponentUserId": "bot:%s:%d" % (today, stage),
        "opponentNickname": str(ent.get("name") or leader),
        "opponentIsLegendWin": False,
        "opponentIsAdm": False,
        "opponentNickColor": "#FFFFFF",
        "opponentPower": power,                   # faixa medida (aproximado, nao formula oficial)
        "leaderID": leader,
        "leaderStar": str(ent.get("baseStar") or "2"),
        "_teamIds": picks,
    }


def _fresh_state(user, today):
    stages = []
    for n in range(1, STAGE_COUNT + 1):
        opp = _bot_opponent(user, n, today)
        stages.append({
            "stageNumber": n,
            **{k: v for k, v in opp.items() if not k.startswith("_")},
            "isCompleted": False, "rewardCollected": False,
            "enemyHpRatio": 1.0, "enemyTeamState": {},
            "_teamIds": opp["_teamIds"],
        })
    return {"lastResetDate": today, "renovacoesRestantes": _renewals_per_day(),
            "stages": stages, "playerHpRatios": {}, "survivalTeamUIDs": [],
            "survivalLeaderUid": None}


def _ensure_state(user):
    today = today_utc()
    st = user.get("survival")
    if not st or st.get("lastResetDate") != today:
        st = _fresh_state(user, today)
        user["survival"] = st
    return st


def _state_response(u, st, error=None, success=True):
    stages = [{k: v for k, v in s.items() if not k.startswith("_")} for s in st.get("stages", [])]
    return {
        "success": success, "lastResetDate": st.get("lastResetDate"),
        "renovacoesRestantes": int(st.get("renovacoesRestantes") or 0),
        "stages": stages, "playerHpRatios": st.get("playerHpRatios") or {},
        "survivalTeamUIDs": st.get("survivalTeamUIDs") or [],
        "survivalLeaderUid": st.get("survivalLeaderUid"),
        "error": error,
        "used": sum(1 for s in st.get("stages", []) if s.get("isCompleted")),
        "cap": STAGE_COUNT, "level": int(u.get("nivel") or 1),
    }


def _fail_state(u, error):
    st = (u or {}).get("survival") or {}
    return _state_response(u or {}, st, error=error, success=False)


def _user_team_raw(u, st):
    """Time do survival em formato de card raw (battles._mk_players).
    Usa survivalTeamUIDs; se vazio, o time atual (slots preenchidos)."""
    by_uid = {c["uid"]: c for c in u.get("characters", [])}
    uids = list(st.get("survivalTeamUIDs") or [])
    if not uids:
        uids = [c["uid"] for c in sorted(u.get("characters", []),
                                          key=lambda c: c.get("slot") is None) if c.get("slot") is not None]
    out = []
    for i, uid in enumerate(uids):
        c = by_uid.get(uid)
        if not c:
            continue
        ent = _CAT_BY_ID.get(str(c["id"])) or {}
        star = c.get("star") if c.get("star") is not None else ent.get("baseStar")
        out.append({"characterUid": uid, "battleCardId": uid, "catalogId": str(c["id"]),
                    "star": star, "level": c.get("level", 1), "slot": i})
    return out


def _opponent_raw(stage):
    ids = stage.get("_teamIds") or [stage.get("leaderID")]
    star = stage.get("leaderStar")
    out = []
    for i, cid in enumerate(ids):
        ent = _CAT_BY_ID.get(str(cid)) or {}
        out.append({"battleCardId": "e%d" % i, "catalogId": str(cid),
                    "star": float(star) if i == 0 and star else ent.get("baseStar"),
                    "level": 1, "slot": i})
    return out


# ---- endpoints ----------------------------------------------------------------

@router.get("/state")
def survival_state(request: Request):
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return _fail_state(None, "USER_NOT_FOUND")
    before = u.get("survival")
    st = _ensure_state(u)
    if st is not before:
        save(db)
    return _state_response(u, st)


@router.post("/team")
async def survival_team(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return _fail_state(None, "USER_NOT_FOUND")
    st = _ensure_state(u)
    owned = {c["uid"] for c in u.get("characters", [])}
    uids = [x for x in (body.get("survivalTeamUIDs") or []) if x]
    leader = body.get("survivalLeaderUid")
    if len(set(uids)) != len(uids) or any(x not in owned for x in uids) or (leader and leader not in owned):
        save(db)
        return _state_response(u, st, error="VALIDATION_ERROR", success=False)
    st["survivalTeamUIDs"] = uids
    st["survivalLeaderUid"] = leader or (uids[0] if uids else None)
    save(db)
    return _state_response(u, st)


def _find_stage(st, stage_number):
    return next((s for s in st.get("stages", []) if int(s.get("stageNumber", 0)) == int(stage_number)), None)


@router.post("/battle-end")
async def survival_battle_end(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return _fail_state(None, "USER_NOT_FOUND")
    st = _ensure_state(u)
    try:
        stage_no = int(body.get("stageNumber"))
    except Exception:
        return _state_response(u, st, error="VALIDATION_ERROR", success=False)
    stage = _find_stage(st, stage_no)
    if stage is None:
        return _state_response(u, st, error="STAGE_NOT_FOUND", success=False)
    won = bool(body.get("won"))
    if won:
        stage["isCompleted"] = True
        stage["enemyHpRatio"] = 0.0
    else:
        try:
            stage["enemyHpRatio"] = float(body.get("enemyHpRatio"))
        except Exception:
            pass
    if isinstance(body.get("playerHpRatios"), dict):
        st["playerHpRatios"] = body["playerHpRatios"]
    save(db)
    return _state_response(u, st)


@router.post("/reroll-opponent")
async def survival_reroll(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return _fail_state(None, "USER_NOT_FOUND")
    st = _ensure_state(u)
    try:
        stage_no = int(body.get("stageNumber"))
    except Exception:
        return _state_response(u, st, error="VALIDATION_ERROR", success=False)
    stage = _find_stage(st, stage_no)
    if stage is None:
        return _state_response(u, st, error="STAGE_NOT_FOUND", success=False)
    if stage.get("isCompleted"):
        return _state_response(u, st, error="STAGE_ALREADY_COMPLETED", success=False)
    today = st.get("lastResetDate") or today_utc()
    rng = random.Random("%s|%s|%d|reroll|%d" % (u.get("userId", ""), today, stage_no,
                                                 int(u.get("_survivalRerolls", 0)) + 1))
    u["_survivalRerolls"] = int(u.get("_survivalRerolls", 0)) + 1
    opp = _bot_opponent(u, stage_no, today)
    opp["_teamIds"] = rng.sample(_CAT_IDS, 3) if len(_CAT_IDS) >= 3 else _CAT_IDS
    for k, v in opp.items():
        stage[k] = v
    save(db)
    return _state_response(u, st)


@router.post("/renew")
async def survival_renew(request: Request):
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return _fail_state(None, "USER_NOT_FOUND")
    st = _ensure_state(u)
    if int(st.get("renovacoesRestantes") or 0) <= 0:
        return _state_response(u, st, error="NO_RENEWALS_LEFT", success=False)
    st["renovacoesRestantes"] = int(st["renovacoesRestantes"]) - 1
    for s in st.get("stages", []):
        if not s.get("isCompleted"):
            opp = _bot_opponent(u, int(s["stageNumber"]), st.get("lastResetDate") or today_utc())
            for k, v in opp.items():
                s[k] = v
    save(db)
    return _state_response(u, st)


@router.post("/auto/fight")
async def survival_auto_fight(request: Request):
    """Luta automaticamente as etapas ainda nao concluidas, em ordem, com o motor de
    combate do projeto. Para na primeira derrota."""
    from main import load, save
    import battles
    try:
        body = await request.json()
    except Exception:
        body = {}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "code": None, "error": "USER_NOT_FOUND", "steps": [],
                "currentStage": None, "playerHpRatios": {}}
    st = _ensure_state(u)
    praw = _user_team_raw(u, st)
    if not praw:
        return {"success": False, "code": None, "error": "NO_TEAM", "steps": [],
                "currentStage": None, "playerHpRatios": st.get("playerHpRatios") or {}}
    players = battles._mk_players(praw, {})
    hp_by_uid = {c["uid"]: c["hp"] for c in players}
    steps = []
    current = None
    for stage in sorted(st.get("stages", []), key=lambda s: int(s["stageNumber"])):
        if stage.get("isCompleted"):
            continue
        current = int(stage["stageNumber"])
        eraw = _opponent_raw(stage)
        enemies = [battles._mk_card(e, "ENEMY", i) for i, e in enumerate(eraw)]
        # restaura HP dos aliados proporcional ao playerHpRatios salvo (se houver)
        ratios = st.get("playerHpRatios") or {}
        for c in players:
            r = ratios.get(c["uid"])
            if r is not None:
                c["hp"] = max(1.0, float(r) * c["maxHp"])
            c["alive"] = c["hp"] > 0
        _init, rounds, final, result = battles.simulate(players, enemies, pvp=False)
        won = result == "PLAYER_WIN"
        steps.append({"stageNumber": current, "opponentNickname": stage.get("opponentNickname"),
                      "opponentPower": int(stage.get("opponentPower") or 0), "won": won,
                      "battleId": body.get("txnId") or ("auto-%d" % current),
                      "timeMs": int(len(rounds) * 1000)})
        # atualiza ratios de HP dos jogadores
        st["playerHpRatios"] = {c["uid"]: round(max(0.0, c["hp"]) / max(1.0, c["maxHp"]), 4)
                                for c in players}
        if won:
            stage["isCompleted"] = True
            stage["enemyHpRatio"] = 0.0
        else:
            stage["enemyHpRatio"] = round(sum(c["hp"] for c in enemies if c["alive"]) /
                                          max(1.0, sum(c["maxHp"] for c in enemies)), 4)
            break
    save(db)
    return {"success": True, "code": "SURVIVAL_AUTO_DONE", "error": None, "steps": steps,
            "currentStage": current if steps else None,
            "playerHpRatios": st.get("playerHpRatios") or {}}
