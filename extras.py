"""Endpoints menores MEDIDOS da parte5:
  - GET  /api/ranking/rank-rewards       (recompensas por posicao de ranking; arena/geral)
  - GET  /api/players/{id}/battle-profile (perfil de batalha de um jogador; alvo de duelo/guerra)
Ambos ANTES do autostub.
"""
from fastapi import APIRouter, Request
from common import find_user_loose

ranking_router = APIRouter(prefix="/api/ranking")
players_router = APIRouter(prefix="/api/players")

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
