"""WeekendRankedApi (Rankeado de Fim de Semana) MEDIDO das capturas parte5.

Janela: Sexta 03:00 UTC -> Domingo 03:00 UTC (computada do relogio).
status/pool/defense/ranking servem dados medidos; tierRules/weeklyRewards/attempts/
requirement sao MEDIDOS (data/official/weekend_ranked.json). O combate do /match nunca
foi capturado com sucesso (todas as capturas = CLOSED, fora da janela), entao:
  - fora da janela -> erro oficial CLOSED (MEDIDO)
  - dentro da janela, sem oponentes (servidor solo) -> NO_OPPONENTS
O matchmaking real e server-side (pool de defesas de outros jogadores) e nao e
reproduzivel num servidor privado solo.
"""
import json as _json
from datetime import datetime, timezone, timedelta
from pathlib import Path as _P
from fastapi import APIRouter, Request

from common import find_user_loose, bag_count, bag_take

router = APIRouter(prefix="/api/weekend-ranked")
_DATA = _P(__file__).parent / "data" / "official"

try:
    _CFG = _json.loads((_DATA / "weekend_ranked.json").read_text(encoding="utf-8"))
except Exception:
    _CFG = {}

_TIER_RULES = _CFG.get("tierRules", {})
_REQ = _CFG.get("requirement", {"kind": "level", "level": 10})
_REQ_LEVEL = int(_REQ.get("level") or 10)


def _uid(u):
    return str((u or {}).get("uid") or (u or {}).get("accountUserId") or "")


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _window(now=None):
    """Janela Sex 03:00 UTC -> Dom 03:00 UTC. Retorna (start, end, active, next_start)."""
    now = now or _now()
    days_since_fri = (now.weekday() - 4) % 7          # sexta = weekday 4
    this_fri = (now - timedelta(days=days_since_fri)).replace(
        hour=3, minute=0, second=0, microsecond=0)
    start, end = this_fri, this_fri + timedelta(days=2)
    if now >= end:                                    # janela desta semana ja fechou
        start = this_fri + timedelta(days=7)
        end = start + timedelta(days=2)
    active = start <= now < end
    next_start = start if now < start else start + timedelta(days=7)
    return start, end, active, next_start


def _week_key(dt):
    """weekKey = sexta da janela (YYYY-MM-DD)."""
    days_since_fri = (dt.weekday() - 4) % 7
    return (dt - timedelta(days=days_since_fri)).strftime("%Y-%m-%d")


def _tier_for_points(points):
    """Mapeia pontos -> {id, division, minPoints, nextPoints} usando tierRules MEDIDO."""
    pts = int(points or 0)
    tiers = _TIER_RULES.get("tiers", [])
    top = _TIER_RULES.get("topTier", {})
    # constroi lista linear de (id, division, minPoints)
    rungs = []
    for t in tiers:
        for di, mp in enumerate(t.get("divisions", [])):
            rungs.append((t.get("id"), di + 1, int(mp)))
    if top:
        rungs.append((top.get("id"), 1, int(top.get("minPoints") or 1750)))
    cur = rungs[0]
    for r in rungs:
        if pts >= r[2]:
            cur = r
        else:
            break
    idx = rungs.index(cur)
    nxt = rungs[idx + 1][2] if idx + 1 < len(rungs) else None
    return {"id": cur[0], "division": cur[1], "minPoints": cur[2], "nextPoints": nxt}


def _wr_state(user):
    """Estado persistente do rankeado no usuario (pontos/attempts/defesa), por weekKey."""
    wr = user.setdefault("weekendRanked", {})
    wk = _week_key(_now())
    if wr.get("weekKey") != wk:                        # reset semanal
        carry = int(round(int(wr.get("points") or 0) *
                          float(_TIER_RULES.get("seasonCarryFactor") or 0.5))) if wr else 0
        att = _CFG.get("attempts", {})
        wr.clear()
        wr.update({
            "weekKey": wk, "points": carry,
            "wins": 0, "losses": 0, "defenseWins": 0, "defenseLosses": 0,
            "freeUsed": 0, "paidPurchased": 0, "paidUsed": 0,
            "defenseTeam": wr.get("defenseTeam"), "defenseSpiritId": wr.get("defenseSpiritId"),
            "autoDefense": True,
        })
        _ = att
    return wr


def _attempts_block(wr):
    att = _CFG.get("attempts", {})
    free_limit = int(att.get("freeLimit") or 30)
    paid_limit = int(att.get("paidPurchaseLimit") or 10)
    costs = att.get("purchaseCosts") or [20, 30, 50, 70, 90, 120]
    free_used = int(wr.get("freeUsed") or 0)
    paid_purch = int(wr.get("paidPurchased") or 0)
    paid_used = int(wr.get("paidUsed") or 0)
    total_avail = (free_limit - free_used) + (paid_purch - paid_used)
    _, _, _, next_start = _window()
    next_cost = costs[min(paid_purch, len(costs) - 1)] if paid_purch < paid_limit else None
    return {
        "freeLimit": free_limit, "freeUsed": free_used,
        "paidPurchased": paid_purch, "paidPurchaseLimit": paid_limit, "paidUsed": paid_used,
        "totalAvailable": total_avail, "canConsume": total_avail > 0,
        "canPurchase": paid_purch < paid_limit,
        "nextResetAt": _iso(next_start.replace(hour=3, minute=0, second=0, microsecond=0)),
        "nextPurchaseCost": next_cost, "purchaseCosts": costs,
    }


def _player_card(user, wr):
    prof = user.get("profile", {}) if isinstance(user.get("profile"), dict) else {}
    pts = int(wr.get("points") or 0)
    return {
        "userId": str(user.get("uid") or user.get("id") or ""),
        "nickname": prof.get("nickname") or user.get("nickname") or "",
        "nivel": int(user.get("nivel") or user.get("level") or 1),
        "nickColor": "", "isVip": bool(user.get("vip")), "vipLevel": int(user.get("vipLevel") or 0),
        "vipHidden": False, "isAdm": False,
        "equippedFrameId": prof.get("frameId") or "frame_default_01",
        "equippedAvatarId": prof.get("avatarId") or "avatar_default_01",
        "equippedImageId": prof.get("imageId") or "",
        "guildName": user.get("guildName") or "", "likesCount": 0,
        "points": pts, "wins": int(wr.get("wins") or 0), "losses": int(wr.get("losses") or 0),
        "defenseWins": int(wr.get("defenseWins") or 0),
        "defenseLosses": int(wr.get("defenseLosses") or 0),
        "defensePower": int(wr.get("defensePower") or 0),
        "position": 1, "tier": _tier_for_points(pts),
    }


@router.get("/status")                     # GetStatusAsync (MEDIDO)
async def wr_status(request: Request):
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    now = _now()
    start, end, active, next_start = _window(now)
    week_key = _week_key(now)
    rank_week = (datetime.strptime(week_key, "%Y-%m-%d").replace(tzinfo=timezone.utc)
                 - timedelta(days=7)).strftime("%Y-%m-%d")
    level = int((u or {}).get("nivel") or (u or {}).get("level") or 1)
    unlocked = level >= _REQ_LEVEL
    season = dict(_CFG.get("season", {"number": 2, "weeks": 4}))
    out = {
        "success": True, "enabled": True, "unlocked": unlocked,
        "requirement": _REQ, "lockedMessage": _CFG.get("lockedMessage", ""),
        "active": active, "weekKey": week_key, "rankingWeekKey": rank_week,
        "startsAt": _iso(start), "endsAt": _iso(end), "nextStartsAt": _iso(next_start),
        "startingPoints": int(_CFG.get("startingPoints") or 0),
        "season": season, "weeklyRewards": _CFG.get("weeklyRewards", {}),
        "tierRules": _TIER_RULES,
    }
    if u is not None:
        wr = _wr_state(u)
        out["player"] = _player_card(u, wr)
        out["me"] = out["player"]
        out["attempts"] = _attempts_block(wr)
        save(db)
    return out


def _roster(user):
    chars = user.get("characters", []) if isinstance(user.get("characters"), list) else []
    out = []
    for c in chars:
        out.append({"id": str(c.get("id")), "power": int(c.get("combatPower") or 0),
                    "level": int(c.get("level") or 1), "estrelas": c.get("estrelas"),
                    "attributes": c.get("stats") or {}})
    return out


@router.get("/pool")                       # GetPoolAsync (MEDIDO shape)
async def wr_pool(request: Request):
    """Roster do jogador p/ montar defesa. teamSize=5 MEDIDO. power nao computado (0) -> flag."""
    from main import load
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    return {
        "success": True, "weekKey": _week_key(_now()), "preview": False,
        "star": int(u.get("estrela") or u.get("star") or 0),
        "level": int(u.get("nivel") or u.get("level") or 1), "exp": int(u.get("exp") or 0),
        "teamSize": 5, "characters": _roster(u),
        "pets": u.get("pets", []), "spirits": u.get("spirits", []),
        "limitedGroups": [], "bonds": [],
        "_powerNote": "combatPower nao computado neste servidor (formula de poder nao medida)",
    }


@router.get("/defense")                    # GetDefenseAsync (MEDIDO)
async def wr_defense_get(request: Request):
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    wr = _wr_state(u)
    save(db)
    return {
        "success": True, "weekKey": wr.get("weekKey"),
        "autoDefense": bool(wr.get("autoDefense", True)),
        "team": wr.get("defenseTeam") or [],
        "spiritId": wr.get("defenseSpiritId"),
        "power": int(wr.get("defensePower") or 0), "bonds": [],
    }


@router.post("/defense")                   # SetDefenseAsync (MEDIDO)
async def wr_defense_set(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    wr = _wr_state(u)
    team = body.get("team")
    if isinstance(team, list) and team:
        wr["defenseTeam"] = [{"characterId": str(t.get("characterId")), "slot": int(t.get("slot") or 0)}
                             for t in team if isinstance(t, dict)]
        wr["autoDefense"] = False
    if body.get("spiritId") is not None:
        wr["defenseSpiritId"] = str(body.get("spiritId"))
    save(db)
    return {
        "success": True, "weekKey": wr.get("weekKey"),
        "autoDefense": bool(wr.get("autoDefense", False)),
        "team": wr.get("defenseTeam") or [],
        "spiritId": wr.get("defenseSpiritId"),
        "power": int(wr.get("defensePower") or 0), "bonds": [],
    }


@router.get("/ranking")                    # GetRankingAsync (MEDIDO shape)
async def wr_ranking(request: Request):
    """Servidor solo: top so contem o proprio jogador (sem outros defensores)."""
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    now = _now()
    _, end, active, _ = _window(now)
    rank_week = (datetime.strptime(_week_key(now), "%Y-%m-%d").replace(tzinfo=timezone.utc)
                 - timedelta(days=7)).strftime("%Y-%m-%d")
    top, me = [], None
    if u is not None:
        wr = _wr_state(u)
        card = _player_card(u, wr)
        card["likedByMe"] = False
        card["defensePower"] = int(wr.get("defensePower") or 0)
        top = [card]
        me = card
        save(db)
    return {"success": True, "weekKey": rank_week, "active": active,
            "endsAt": _iso(end), "top": top, "me": me}


def _opponent_pool(db, me_uid):
    """Defensores reais: outros usuarios com defesa montada no rankeado."""
    out = []
    for uid, usr in db.get("users", {}).items():
        if _uid(usr) == me_uid:
            continue
        wr = usr.get("weekendRanked") or {}
        if wr.get("defenseTeam"):
            out.append(usr)
    return out


@router.post("/match")                     # MatchAsync (MEDIDO parte10: battle + pointsDelta + tier)
async def wr_match(request: Request):
    """Fora da janela -> CLOSED (MEDIDO). Dentro -> batalha contra um defensor; resultado ajusta
    pontos (win +winPoints, loss -attackLossPoints, piso 0) MEDIDO. Sem defensor real -> bot
    sinalizado. O resultado do combate em si usa poder dos times (heuristica sinalizada)."""
    import random as _r
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    _, _, active, _ = _window()
    if not active:
        return {"success": False, "code": "CLOSED",
                "error": _CFG.get("closedMessage",
                                  "O Rankeado de Fim de Semana abre na sexta e fecha no sábado às 23:59.")}
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    wr = _wr_state(u)
    tr = _TIER_RULES
    win_pts = int(tr.get("winPoints") or 25)
    loss_pts = int(tr.get("attackLossPoints") or 10)
    # escolhe defensor: real se houver, senao bot sinalizado
    pool = _opponent_pool(db, _uid(u))
    opp = _r.choice(pool) if pool else None
    my_power = sum(int(c.get("combatPower") or 0) for c in (u.get("characters") or [])[:5])
    if opp is not None:
        owr = opp.get("weekendRanked") or {}
        opp_power = int(owr.get("defensePower") or 0)
        opp_card = _player_card(opp, owr)
        opp_def = {"team": owr.get("defenseTeam") or [], "spiritId": owr.get("defenseSpiritId"),
                   "power": opp_power, "bonds": []}
        bot = False
    else:
        opp_power = int(my_power * _r.uniform(0.8, 1.2)) or 10000
        opp_def = {"team": [], "spiritId": None, "power": opp_power, "bonds": []}
        opp_card = {"userId": "bot_wr", "nickname": "Defensor", "nivel": int(u.get("nivel") or 1),
                    "isVip": False, "vipLevel": 0, "points": 0, "tier": _tier_for_points(0)}
        bot = True
    # resultado: poder + ruido (heuristica sinalizada; combate exato server-side)
    win = (my_power * _r.uniform(0.85, 1.15)) >= (opp_power * _r.uniform(0.85, 1.15))
    result = "PLAYER_WIN" if win else "ENEMY_WIN"
    if win:
        delta = win_pts
        wr["wins"] = int(wr.get("wins") or 0) + 1
    else:
        delta = -min(loss_pts, int(wr.get("points") or 0))     # piso 0 (MEDIDO: 0->0)
        wr["losses"] = int(wr.get("losses") or 0) + 1
    wr["points"] = max(0, int(wr.get("points") or 0) + delta)
    wr["freeUsed"] = int(wr.get("freeUsed") or 0) + 1
    save(db)
    now = _now()
    return {
        "success": True,
        "battle": {"battleId": f"wr_{_uid(u)}_{_r.randint(10**6,10**7)}",
                   "battleType": "WEEKEND_RANKED", "result": result, "createdAt": _iso(now)},
        "phase": None,
        "pointsDelta": delta, "points": int(wr["points"]),
        "opponentPointsDelta": 0, "opponentPoints": int((opp.get("weekendRanked") or {}).get("points") or 0) if opp else 0,
        "playerBonds": [], "enemyBonds": [],
        "opponent": opp_card, "opponentDefense": opp_def,
        "tier": _tier_for_points(int(wr["points"])), "revealSeconds": 20,
        "_note": None if not bot else "sem defensor real (servidor solo) -> bot sinalizado; resultado por poder dos times, combate exato server-side nao medido"}
