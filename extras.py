"""Endpoints menores MEDIDOS da parte5:
  - GET  /api/ranking/rank-rewards       (recompensas por posicao de ranking; arena/geral)
  - GET  /api/players/{id}/battle-profile (perfil de batalha de um jogador; alvo de duelo/guerra)
Ambos ANTES do autostub.
"""
from fastapi import APIRouter, Request
from common import find_user_loose

ranking_router = APIRouter(prefix="/api/ranking")
players_router = APIRouter(prefix="/api/players")
daily_router = APIRouter(prefix="/api/daily-limits")

# MEDIDO parte5: painel generico de limite diario (bijuu/elite/reino/etc.) — OBJETO PURO (sem success).
# Reset 03:00 UTC. bag_expansion tem handler proprio (bag.py, registrado antes).
_PANEL_FREE_LIMIT = 10
_PANEL_PAID_LIMIT = 10
_PANEL_COSTS = [20, 30, 50, 70, 90, 120]
_RAID_LIMIT = 30                            # MEDIDO: raid phase totalLimit 30


def _next_reset_iso():
    from datetime import datetime, timezone, timedelta
    now = datetime.now(timezone.utc)
    nxt = now.replace(hour=3, minute=0, second=0, microsecond=0)
    if now >= nxt:
        nxt = nxt + timedelta(days=1)
    return nxt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


@daily_router.get("/panel/{panel_id}/summary")   # PanelSummary generico (MEDIDO, objeto puro)
async def daily_panel_summary(panel_id: str, request: Request):
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    free_used = paid_purch = paid_used = 0
    if u is not None:
        st = u.setdefault("dailyPanels", {}).get(panel_id, {})
        free_used = int(st.get("freeUsed") or 0)
        paid_purch = int(st.get("paidPurchased") or 0)
        paid_used = int(st.get("paidUsed") or 0)
        save(db)
    total = max(_PANEL_FREE_LIMIT - free_used, 0) + max(paid_purch - paid_used, 0)
    can_purchase = paid_purch < _PANEL_PAID_LIMIT
    next_cost = _PANEL_COSTS[min(paid_purch, len(_PANEL_COSTS) - 1)] if can_purchase else 0
    return {"freeLimit": _PANEL_FREE_LIMIT, "freeUsed": free_used,
            "paidPurchased": paid_purch, "paidPurchaseLimit": _PANEL_PAID_LIMIT, "paidUsed": paid_used,
            "totalAvailable": total, "canConsume": total > 0, "canPurchase": can_purchase,
            "nextResetAt": _next_reset_iso(), "nextPurchaseCost": next_cost,
            "purchaseCosts": _PANEL_COSTS}


@daily_router.get("/raid/{raid_id}/phase/{phase}/summary")   # RaidPhaseSummary (MEDIDO, objeto puro)
async def daily_raid_summary(raid_id: str, phase: str, request: Request):
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    used = 0
    if u is not None:
        st = u.setdefault("raidPanels", {}).get(f"{raid_id}:{phase}", {})
        used = int(st.get("used") or 0)
        save(db)
    return {"totalLimit": _RAID_LIMIT, "used": used, "available": max(_RAID_LIMIT - used, 0),
            "canConsume": used < _RAID_LIMIT, "nextResetAt": _next_reset_iso(),
            "baseLimit": _RAID_LIMIT, "purchased": 0, "canPurchase": False, "nextPurchaseCost": 0}

# MEDIDO parte5 (arena ranking/rank-rewards): alcance a posicao <= threshold -> item 310 x rewardValue
_RANK_REWARDS = [
    {"threshold": 1000, "rewardValue": 50,   "reward": 310},
    {"threshold": 700,  "rewardValue": 100,  "reward": 310},
    {"threshold": 500,  "rewardValue": 150,  "reward": 310},
    {"threshold": 200,  "rewardValue": 200,  "reward": 310},
    {"threshold": 100,  "rewardValue": 250,  "reward": 310},
    {"threshold": 50,   "rewardValue": 300,  "reward": 310},
    {"threshold": 20,   "rewardValue": 350,  "reward": 310},
    {"threshold": 10,   "rewardValue": 400,  "reward": 310},
    {"threshold": 1,    "rewardValue": 1000, "reward": 310},
]


@ranking_router.get("/rank-rewards")       # GetRankRewardsAsync (MEDIDO)
async def rank_rewards(request: Request):
    """Recompensas de marco por melhor posicao de ranking (item 310). collectId achiev-rank.
    currentRankPos nao computado neste servidor (sem ranking global real) -> flag."""
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    last = -1
    cur_pos = None
    if u is not None:
        st = u.setdefault("rankRewards", {})
        last = int(st.get("lastCollectedIndex", -1))
        cur_pos = st.get("currentRankPos")
        save(db)
    out = {"success": True, "rewards": _RANK_REWARDS, "collectId": "achiev-rank",
           "lastCollectedIndex": last, "currentRankPos": cur_pos}
    if cur_pos is None:
        out["_note"] = "currentRankPos nao computado (sem ranking global real neste servidor)"
    return out


# MEDIDO parte6 (ranking/position-rewards): recompensa semanal por posicao (ranqueada dia de semana).
# Reset sexta (weekday 5) 23:59 BRT. Diferente do rank-rewards (marcos por melhor posicao).
_POSITION_REWARDS = {
    "weeklyWeekday": 5, "weeklyHourBrt": 23, "weeklyMinuteBrt": 59,
    "tiers": [
        {"minPos": 1, "maxPos": 1, "rewards": [{"itemId": 310, "amount": 450}]},
        {"minPos": 2, "maxPos": 2, "rewards": [{"itemId": 310, "amount": 300}]},
        {"minPos": 3, "maxPos": 3, "rewards": [{"itemId": 310, "amount": 150}]},
        {"minPos": 4, "maxPos": 10, "rewards": [{"itemId": 311, "amount": 50000}]},
        {"minPos": 11, "maxPos": 100, "rewards": [{"itemId": 311, "amount": 30000}]},
    ],
}


@ranking_router.get("/position-rewards")   # GetPositionRewardsAsync (MEDIDO parte6)
async def position_rewards(request: Request):
    """Recompensa semanal por posicao de ranking. myPos nao computado (sem ranking global real)."""
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    pos = None
    if u is not None:
        pos = u.setdefault("rankRewards", {}).get("currentRankPos")
        save(db)
    out = {"success": True, **_POSITION_REWARDS, "myPos": pos, "myTierIndex": -1}
    if pos is None:
        out["_note"] = "myPos nao computado (sem ranking global real neste servidor)"
    return out


@players_router.get("/{pid}/battle-profile")   # GetBattleProfileAsync (MEDIDO)
async def battle_profile(pid: str, request: Request):
    """Perfil de batalha de um jogador (alvo de duelo/guerra). MEDIDO parte5."""
    from main import load
    db = load()
    target = db.get("users", {}).get(str(pid)) or next(
        (x for x in db.get("users", {}).values()
         if str(x.get("uid") or x.get("accountUserId")) == str(pid)), None)
    if target is None:
        return {"success": False, "error": "PLAYER_NOT_FOUND"}
    chars = target.get("characters", []) if isinstance(target.get("characters"), list) else []
    leader = next((c for c in chars if c.get("slot") == 0), chars[0] if chars else None)
    leader_card = None
    if leader:
        leader_card = {"characterId": str(leader.get("id")), "level": int(leader.get("level") or 1),
                       "stars": leader.get("estrelas")}
    return {"success": True, "playerId": str(pid),
            "nickname": target.get("nickname") or "", "serverId": "S5",
            "level": int(target.get("nivel") or 1), "power": int(target.get("power") or 0),
            "leaderCharacter": leader_card, "canBeAttacked": True, "reason": None,
            "requiresApproval": False, "crossServer": False}
