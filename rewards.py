"""Recompensas de login (seven-day). ClaimSevenDayAsync -> POST /api/rewards/seven-day/claim.
Config oficial em data/official/rewards_seven_day_config.json (days[].rewards[]).
O claim concede o proximo dia nao reclamado (personagens + itens na bag) e devolve
ClaimRewardResponse. Passo [70] do tutorial (seven_day.reward_collected) depende disto.
"""
import json
from pathlib import Path
from fastapi import APIRouter, Request

router = APIRouter()
DATA = Path(__file__).parent / "data" / "official"


def _seven_day_config():
    try:
        return json.loads((DATA / "rewards_seven_day_config.json").read_text(encoding="utf-8"))
    except Exception:
        return {"days": []}


def _claim_fail(err):
    return {"success": False, "rewards": [], "missedRewards": [], "cosmetics": [], "characters": [],
            "isCritical": False, "fortunaGained": 0, "guildFortuna": 0, "randomReward": None,
            "newGoldBalance": None, "claimedStages": [], "claimedQuests": [], "claimedBags": [],
            "error": err}


@router.post("/api/rewards/seven-day/claim")      # ClaimSevenDayAsync -> ClaimRewardResponse
async def seven_day_claim(request: Request):
    from main import load, save, find_user
    import characters as charlib
    db = load()
    u = find_user(db, request)
    if u is None and db["users"]:
        u = max(db["users"].values(), key=lambda x: x.get("createdMs", 0))
    if u is None:
        return _claim_fail("USER_NOT_FOUND")
    days = _seven_day_config().get("days", [])
    sd = u.setdefault("sevenDay", {"claimed": []})
    day = next((d for d in days if d.get("day") not in sd["claimed"]), None)
    if day is None:
        return _claim_fail("ALREADY_CLAIMED")
    rewards_out = []
    chars_out = []
    bag = u.setdefault("bag", {})
    for r in day.get("rewards", []):
        iid = str(r.get("itemId")); amt = int(r.get("amount", 1)); typ = r.get("type")
        if typ == "PersonagemData":
            last = None
            for _ in range(amt):
                last = charlib.grant(u, iid)
            if last is not None:
                chars_out.append(charlib._user_character(last))
        else:
            bag[iid] = int(bag.get(iid, 0)) + amt
        rewards_out.append({"itemId": iid, "amount": amt, "type": typ})
    sd["claimed"].append(day.get("day"))
    save(db)
    return {"success": True, "rewards": rewards_out, "missedRewards": [], "cosmetics": [],
            "characters": chars_out, "isCritical": False, "fortunaGained": 0, "guildFortuna": 0,
            "randomReward": None, "newGoldBalance": u.get("gold"), "claimedStages": [],
            "claimedQuests": [], "claimedBags": [], "error": None}
