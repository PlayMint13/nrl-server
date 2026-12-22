"""RewardsApi — check-ins e recompensas de treino (configs OFICIAIS em data/official/).

Endpoints implementados (shapes medidos no metadata 3.3.2 + capturas oficiais):
  GET  /api/rewards/status                 -> RewardsStatusResponse
  POST /api/rewards/seven-day/claim        -> ClaimRewardResponse (dias 1..7)
  POST /api/rewards/mensal-checkin/claim   -> ClaimRewardResponse (1 dia/dia, 31 dias)
  POST /api/rewards/survival/claim         -> ClaimRewardResponse (body {txnId, stageNumber})
  POST /api/rewards/survival/claim-all     -> ClaimRewardResponse (body {txnId})
  GET  /api/rewards/*/config               -> static_official.py (verbatim)

DADOS: rewards_seven_day_config, rewards_mensal_checkin_config, rewards_survival_config.
NAO MEDIDO (nao inventado):
  - fuso/data de corte dos check-ins: usamos a data UTC do servidor ("YYYY-MM-DD").
  - quadro-checkin / event-checkin / daily-*: sem config oficial -> status zerado,
    claim atendido pelo autostub (defaults) ou erro explicito.
  - vip2x: VIP inativo -> x1.
"""
import json
from pathlib import Path
from fastapi import APIRouter, Request
from common import (today_utc, find_user_loose, bag_add, claim_response,
                    reward_entry, CURRENCY_ITEM)

router = APIRouter()
DATA = Path(__file__).parent / "data" / "official"


def _claim_char_entry(ch):
    """Entrada de 'characters' no ClaimRewardResponse — shape MEDIDO na captura oficial
    (060 seven-day claim): {character:{9 campos minusculos}, equipments:[...]}. O
    charlib._user_character devolve o shape achatado com campos extras (name/stats/...) que
    o cliente NAO desserializa -> 'Nao foi possivel coletar a recompensa'. Aqui montamos o
    shape exato. equipments fica [] (o personagem concedido nao tem equipamento no servidor;
    o cliente trata lista vazia)."""
    import characters as cl
    e = cl.find_entry(ch["id"]) or {}
    star = cl.char_star(ch, e)
    try:
        star_s = str(int(float(star)))
    except Exception:
        star_s = str(star)
    eq = ch.get("equip") or {}
    return {
        "character": {
            "bloqueado": bool(ch.get("locked")),
            "equipedSlot": ch.get("slot") if ch.get("slot") is not None else -1,
            "equipmentUID0": eq.get("armor"),
            "equipmentUID1": eq.get("weapon"),
            "equipmentUID2": eq.get("bandana"),
            "estrelas": star_s,
            "exp": int(ch.get("exp") or 0),
            "id": str(ch["id"]),
            "petUid": "",
            "uid": ch["uid"],
        },
        "equipments": [],
    }


def _cfg(name, default):
    try:
        return json.loads((DATA / name).read_text(encoding="utf-8"))
    except Exception:
        return default


def _seven_day_config():
    return _cfg("rewards_seven_day_config.json", {"days": []})


def _mensal_config():
    return _cfg("rewards_mensal_checkin_config.json", {"rewards": []})


def _survival_config():
    return _cfg("rewards_survival_config.json", {"stages": []})


def _state(u):
    return u.setdefault("rewardsState", {})


# ---- status -------------------------------------------------------------------

def _survival_stage_statuses(u):
    """SurvivalTrainingStatus.Stages: [{StageNumber, IsCompleted, RewardCollected}]
    (RewardsStatusResponse e auto-properties -> PascalCase em todo o DTO)."""
    by = u.get("survival", {})
    done = {int(s.get("stageNumber")): s for s in by.get("stages", []) if s.get("isCompleted")}
    out = []
    for n in range(1, 16):  # rewards_survival_config cobre 1..15
        s = done.get(n)
        out.append({"StageNumber": n, "IsCompleted": bool(s),
                    "RewardCollected": bool(s and s.get("rewardCollected"))})
    return out


@router.get("/api/rewards/status")         # RewardsStatusResponse (PascalCase)
def rewards_status(request: Request):
    from main import load
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"Success": False, "Today": today_utc(), "DailyChest": {"Collected": False},
                "DailySelection": {"UsedToday": 0, "MaxPerDay": 0, "CanClaim": False,
                                   "StreakDays": 0, "AllowedToday": 0},
                "DailyBags": {"Collected": {}, "TotalTasks": 0, "TasksNeeded": []},
                "EventCheckin": {"CollectedToday": False, "TotalCollectedDays": 0,
                                 "FinalRewardCollected": False},
                "DailySilver": {"UsedToday": 0},
                "SurvivalTraining": {"Stages": []},
                "MensalCheckin": {"CollectedToday": False, "LastCollectedDayIndex": -1},
                "DailyRecharge": {"DayType": "", "Rewards": [], "Eligible": False, "ClaimedToday": False},
                "DailyExp": {"CollectedToday": False, "CollectedThisWindow": False,
                             "CurrentWindow": "", "WindowsPerDay": 0},
                "QuadroCheckin": {"CollectedToday": False, "TodayRandomItemId": ""},
                "Quests": [], "Error": "USER_NOT_FOUND"}
    today = today_utc()
    st = _state(u)
    last_idx = int(st.get("mensalLastDayIndex", -1))
    mensal_today = st.get("mensalLastDate") == today
    cd = st.get("dailyChestDate") == today
    return {
        "Success": True, "Today": today,
        "DailyChest": {"Collected": cd},
        "DailySelection": {"UsedToday": 0, "MaxPerDay": 0, "CanClaim": False,
                           "StreakDays": 0, "AllowedToday": 0},
        "DailyBags": {"Collected": {}, "TotalTasks": 0, "TasksNeeded": []},
        "EventCheckin": {"CollectedToday": False, "TotalCollectedDays": 0,
                         "FinalRewardCollected": False},
        "DailySilver": {"UsedToday": 0},
        "SurvivalTraining": {"Stages": _survival_stage_statuses(u)},
        "MensalCheckin": {"CollectedToday": mensal_today, "LastCollectedDayIndex": last_idx},
        "DailyRecharge": {"DayType": "", "Rewards": [], "Eligible": False, "ClaimedToday": False},
        "DailyExp": {"CollectedToday": False, "CollectedThisWindow": False,
                     "CurrentWindow": "", "WindowsPerDay": 0},
        "QuadroCheckin": {"CollectedToday": st.get("quadroLastDate") == today,
                          "TodayRandomItemId": st.get("quadroTodayItem") or ""},
        "Quests": [], "Error": None,
    }


# ---- seven-day ----------------------------------------------------------------

@router.post("/api/rewards/seven-day/claim")      # ClaimSevenDayAsync -> ClaimRewardResponse
async def seven_day_claim(request: Request):
    from main import load, save
    import characters as charlib
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return claim_response(False, error="USER_NOT_FOUND")
    days = _seven_day_config().get("days", [])
    sd = u.setdefault("sevenDay", {"claimed": []})
    day = next((d for d in days if d.get("day") not in sd["claimed"]), None)
    if day is None:
        return claim_response(False, error="ALREADY_CLAIMED")
    rewards_out = []
    chars_out = []
    for r in day.get("rewards", []):
        iid = str(r.get("itemId")); amt = int(r.get("amount", 1)); typ = r.get("type")
        if typ == "PersonagemData":
            last = None
            for _ in range(amt):
                last = charlib.grant(u, iid)
            if last is not None:
                chars_out.append(_claim_char_entry(last))
        else:
            bag_add(u, iid, amt)
        rewards_out.append(reward_entry(iid, amt, typ or "ItemData"))
    sd["claimed"].append(day.get("day"))
    save(db)
    return claim_response(True, rewards=rewards_out, characters=chars_out,
                          newGoldBalance=int(u.get("gold") or 0))


# ---- mensal check-in (1 por dia, 31 dias, config oficial) ---------------------

@router.post("/api/rewards/mensal-checkin/claim")  # ClaimMensalCheckinAsync
async def mensal_checkin_claim(request: Request):
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return claim_response(False, error="USER_NOT_FOUND")
    today = today_utc()
    st = _state(u)
    if st.get("mensalLastDate") == today:
        return claim_response(False, error="ALREADY_CLAIMED")
    rewards = _mensal_config().get("rewards", [])
    idx = int(st.get("mensalLastDayIndex", -1)) + 1
    if idx >= len(rewards):
        return claim_response(False, error="ALREADY_CLAIMED")
    r = rewards[idx]
    iid = str(r.get("itemId")); amt = int(r.get("amount", 1))
    bag_add(u, iid, amt)
    st["mensalLastDayIndex"] = idx
    st["mensalLastDate"] = today
    save(db)
    return claim_response(True, rewards=[reward_entry(iid, amt, "ItemData")],
                          newGoldBalance=int(u.get("gold") or 0))


# ---- survival rewards (config oficial; requer etapa concluida no survival) ----

def _survival_stage_reward(stage):
    for s in _survival_config().get("stages", []):
        if int(s.get("minStage", 0)) <= stage <= int(s.get("maxStage", 0)):
            return s.get("rewards", [])
    return None


def _claim_survival_stage(u, stage):
    """Tenta reclamar 1 etapa. Retorna (ok, erro, rewards)."""
    surv = u.get("survival") or {}
    st = next((s for s in surv.get("stages", []) if int(s.get("stageNumber", 0)) == stage), None)
    if st is None or not st.get("isCompleted"):
        return False, "STAGE_NOT_COMPLETED", []
    if st.get("rewardCollected"):
        return False, "ALREADY_CLAIMED", []
    cfg_rewards = _survival_stage_reward(stage)
    if cfg_rewards is None:
        return False, "REWARD_NOT_FOUND", []
    out = []
    for r in cfg_rewards:
        iid = str(r.get("itemId")); amt = int(r.get("amount", 1))
        bag_add(u, iid, amt)
        out.append(reward_entry(iid, amt, "ItemData"))
    st["rewardCollected"] = True
    return True, None, out


@router.post("/api/rewards/survival/claim")       # ClaimSurvivalRewardAsync
async def survival_claim(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return claim_response(False, error="USER_NOT_FOUND")
    try:
        stage = int((body or {}).get("stageNumber"))
    except Exception:
        return claim_response(False, error="VALIDATION_ERROR")
    ok, err, rewards = _claim_survival_stage(u, stage)
    if not ok:
        return claim_response(False, error=err)
    save(db)
    return claim_response(True, rewards=rewards, claimedStages=[stage],
                          newGoldBalance=int(u.get("gold") or 0))


@router.post("/api/rewards/survival/claim-all")   # ClaimAllSurvivalRewardsAsync
async def survival_claim_all(request: Request):
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return claim_response(False, error="USER_NOT_FOUND")
    claimed = []
    rewards = []
    for st in (u.get("survival") or {}).get("stages", []):
        if st.get("isCompleted") and not st.get("rewardCollected"):
            ok, _err, rw = _claim_survival_stage(u, int(st["stageNumber"]))
            if ok:
                claimed.append(int(st["stageNumber"]))
                rewards.extend(rw)
    if not claimed:
        return claim_response(False, error="NO_REWARDS")
    save(db)
    return claim_response(True, rewards=rewards, claimedStages=sorted(claimed),
                          newGoldBalance=int(u.get("gold") or 0))
