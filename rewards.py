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

def _seven_day_state(u):
    sd = u.setdefault("sevenDay", {"claimed": []})
    sd.setdefault("claimed", [])
    return sd


@router.get("/api/rewards/seven-day/config")   # DINAMICO: reflete progresso do usuario
def seven_day_config_get(request: Request):
    from main import load
    u = find_user_loose(load(), request)
    days = _seven_day_config().get("days", [])
    if u is None:
        return {"success": True, "currentDay": 0, "isCollectedToday": False, "days": days}
    sd = _seven_day_state(u)
    # currentDay (0-indexado) = quantos dias ja coletados = proximo dia a coletar.
    current = min(len(sd["claimed"]), len(days))
    collected_today = (sd.get("lastClaimDate") == today_utc())
    return {"success": True, "currentDay": current, "isCollectedToday": collected_today, "days": days}


@router.post("/api/rewards/seven-day/claim")      # ClaimSevenDayAsync -> ClaimRewardResponse
async def seven_day_claim(request: Request):
    from main import load, save
    import characters as charlib
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return claim_response(False, error="USER_NOT_FOUND")
    days = _seven_day_config().get("days", [])
    sd = _seven_day_state(u)
    # GATING: 1 coleta por dia real, em sequencia (dia 1..7). Impede coletar os 7 de uma vez.
    if sd.get("lastClaimDate") == today_utc():
        return claim_response(False, error="ALREADY_CLAIMED_TODAY")
    day_num = len(sd["claimed"]) + 1          # proximo dia sequencial (1-indexado)
    day = next((d for d in days if d.get("day") == day_num), None)
    if day is None:
        return claim_response(False, error="ALL_CLAIMED")
    rewards_out = []
    chars_out = []
    for r in day.get("rewards", []):
        iid = str(r.get("itemId")); amt = int(r.get("amount", 1)); typ = r.get("type")
        if typ == "PersonagemData":
            # concede amt personagens e lista TODOS (oficial 060: 4x 6035 = 4 entradas),
            # nao so o ultimo. Cada um com os 3 equipamentos default (via grant).
            for _ in range(amt):
                ch = charlib.grant(u, iid)
                ch["locked"] = True          # MEDIDO: Kakashi do claim 060 vem bloqueado:true
                chars_out.append(charlib.official_char_entry(u, ch))
        else:
            bag_add(u, iid, amt)
        rewards_out.append(reward_entry(iid, amt, typ or "ItemData"))
    sd["claimed"].append(day_num)
    sd["lastClaimDate"] = today_utc()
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


# ---- coletas diarias MEDIDAS (capturas context rewards/*/claim) ----------------
_DAILY = _cfg("daily_rewards.json", {})


def _simple_daily(u, state_key, rewards):
    """Coleta 1x/dia: concede rewards na mochila, gating por data. (ok, rewards_out)."""
    st = _state(u)
    if st.get(state_key) == today_utc():
        return False, []
    out = []
    for r in rewards:
        iid = str(r.get("itemId")); amt = int(r.get("amount") or 0)
        bag_add(u, iid, amt)
        out.append({"itemId": iid, "amount": amt})
    st[state_key] = today_utc()
    return True, out


@router.post("/api/rewards/daily-chest/claim")
async def daily_chest_claim(request: Request):
    from main import load, save
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "rewards": [], "error": "USER_NOT_FOUND"}
    ok, out = _simple_daily(u, "dailyChestDate", _DAILY.get("daily-chest") or [])
    if not ok:
        return {"success": False, "rewards": [], "error": "ALREADY_CLAIMED"}
    save(db)
    return {"success": True, "rewards": out}


@router.post("/api/rewards/daily-exp/claim")
async def daily_exp_claim(request: Request):
    from main import load, save
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "rewards": [], "error": "USER_NOT_FOUND"}
    ok, out = _simple_daily(u, "dailyExpDate", _DAILY.get("daily-exp") or [])
    if not ok:
        return {"success": False, "rewards": [], "error": "ALREADY_CLAIMED"}
    save(db)
    return {"success": True, "rewards": out}


@router.post("/api/rewards/event-checkin/claim")
async def event_checkin_claim(request: Request):
    from main import load, save
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "rewards": [], "error": "USER_NOT_FOUND"}
    ok, out = _simple_daily(u, "eventCheckinDate", _DAILY.get("event-checkin") or [])
    if not ok:
        return {"success": False, "rewards": [], "error": "ALREADY_CLAIMED"}
    save(db)
    return {"success": True, "rewards": out}


@router.post("/api/rewards/daily-selection/claim")
async def daily_selection_claim(request: Request):
    # AMOSTRA MEDIDA (pool/selecao variavel): concede o conjunto capturado, 1x/dia.
    from main import load, save
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "rewards": [], "error": "USER_NOT_FOUND"}
    ok, out = _simple_daily(u, "dailySelectionDate", _DAILY.get("daily-selection") or [])
    if not ok:
        return {"success": False, "rewards": [], "error": "ALREADY_CLAIMED"}
    save(db)
    return {"success": True, "rewards": out, "missedRewards": []}


@router.post("/api/rewards/quadro-checkin/claim")
async def quadro_checkin_claim(request: Request):
    from main import load, save
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "rewards": [], "error": "USER_NOT_FOUND"}
    cfg = _DAILY.get("quadro-checkin") or {}
    ok, out = _simple_daily(u, "quadroLastDate", cfg.get("rewards") or [])
    if not ok:
        return {"success": False, "rewards": [], "error": "ALREADY_CLAIMED"}
    save(db)
    return {"success": True, "rewards": out, "fortunaAmount": cfg.get("fortunaAmount", 0),
            "randomPoolSize": cfg.get("randomPoolSize", 0)}


@router.post("/api/rewards/quest/claim-all")
async def quest_claim_all(request: Request):
    # AMOSTRA MEDIDA (depende de quests concluidas): concede o conjunto capturado, 1x/dia.
    from main import load, save
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "rewards": [], "error": "USER_NOT_FOUND"}
    cfg = _DAILY.get("quest-claim-all") or {}
    ok, out = _simple_daily(u, "questClaimAllDate", cfg.get("rewards") or [])
    if not ok:
        return {"success": False, "rewards": [], "claimedQuests": [], "claimedBags": [],
                "error": "ALREADY_CLAIMED"}
    save(db)
    return {"success": True, "rewards": out, "claimedQuests": cfg.get("claimedQuests") or [],
            "claimedBags": []}


@router.post("/api/rewards/daily-bag/claim")
async def daily_bag_claim(request: Request):
    # MEDIDO A9: {txnId, bagId}. Baus 0,1,2; so bag 1 teve reward capturado ([310,50]).
    # Bags sem reward medido vem LOCKED (honesto). 1x/dia por bagId.
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    bag_id = str(body.get("bagId") if body.get("bagId") is not None else "")
    cfg = _DAILY.get("daily-bag") or {}
    bags = cfg.get("bags") or {}
    max_bag = int(cfg.get("maxBagId") or 2)
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "rewards": [], "error": "USER_NOT_FOUND"}
    if not bag_id.isdigit() or int(bag_id) > max_bag:
        return {"success": False, "code": "BAG_NOT_FOUND",
                "error": f"Bag {bag_id} não encontrada na config do catalog"}
    st = _state(u)
    claimed = st.setdefault("dailyBagsClaimed", {})
    if claimed.get(bag_id) == today_utc():
        return {"success": False, "code": "ALREADY_CLAIMED", "error": f"Bag {bag_id} já coletada hoje."}
    if bag_id not in bags:
        # bau real mas sem reward medido (gated por missoes) -> erro oficial
        return {"success": False, "code": "DAILY_BAG_LOCKED",
                "error": "Complete mais missões de hoje para abrir este baú."}
    out = []
    for r in bags[bag_id]:
        iid = str(r.get("itemId")); amt = int(r.get("amount") or 0)
        bag_add(u, iid, amt); out.append({"itemId": iid, "amount": amt})
    claimed[bag_id] = today_utc()
    save(db)
    return {"success": True, "rewards": out}


@router.post("/api/rewards/daily-silver/claim")
async def daily_silver_claim(request: Request):
    # MEDIDO A10: silver (311) aleatorio ~10000-20000, critico ~8x. 1x/dia.
    import random as _r
    from main import load, save
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "rewards": [], "error": "USER_NOT_FOUND"}
    st = _state(u)
    if st.get("dailySilverDate") == today_utc():
        return {"success": False, "rewards": [], "error": "ALREADY_CLAIMED"}
    cfg = _DAILY.get("daily-silver") or {}
    iid = str(cfg.get("itemId") or "311")
    amt = _r.randint(int(cfg.get("min") or 10000), int(cfg.get("max") or 20000))
    is_crit = _r.random() < float(cfg.get("critChance") or 0.25)
    if is_crit:
        amt = int(amt * float(cfg.get("critMult") or 8))
    bag_add(u, iid, amt)
    st["dailySilverDate"] = today_utc()
    save(db)
    return {"success": True, "rewards": [{"itemId": iid, "amount": amt}],
            "isCritical": is_crit, "newGoldBalance": int(u.get("gold") or 0)}


# ---- milestones MEDIDO (captura context GET milestones) ------------------------
_MILESTONES = _cfg("milestones.json", {}).get("milestones", [])


@router.get("/api/milestones")
def milestones_list():
    return {"success": True, "milestones": _MILESTONES, "error": None}


@router.post("/api/friends/gift/send-all")
async def friends_gift_send_all(request: Request):
    # MEDIDO (captura context): acao diaria. 1x/dia -> ok; senao erro oficial.
    from main import load, save
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    st = _state(u)
    if st.get("friendsGiftDate") == today_utc():
        return {"success": False, "error": "Você já enviou energia para todos os amigos hoje."}
    st["friendsGiftDate"] = today_utc()
    save(db)
    return {"success": True, "error": None}


# ============================ parte6: promo codes + level-rush ============================
def _promo_cfg():
    return _cfg("promo_codes.json", {"codes": {}}).get("codes", {})


@router.post("/api/rewards/promo/claim")      # RedeemPromoAsync(code) MEDIDO parte6
async def rewards_promo_claim(request: Request):
    """Resgata codigo promocional. MEDIDO: FELIZNATAL -> item13 x2. 1x por codigo por conta."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "rewards": [], "error": "USER_NOT_FOUND"}
    code = str(body.get("code") or "").strip()
    codes = _promo_cfg()
    reward = codes.get(code) or codes.get(code.upper())
    if not reward:
        return {"success": False, "rewards": [], "error": "Código inválido ou expirado."}
    used = u.setdefault("promoClaimed", [])
    if code in used or code.upper() in used:
        return {"success": False, "rewards": [], "error": "Código já utilizado."}
    out = []
    for r in reward:
        bag_add(u, str(r["itemId"]), int(r["amount"]))
        out.append({"itemId": str(r["itemId"]), "amount": int(r["amount"])})
    used.append(code.upper())
    save(db)
    return {"success": True, "rewards": out}


def _level_rush_cfg():
    return _cfg("level_rush.json", {"enabled": False, "tiers": []})


@router.get("/api/rewards/level-rush/status")   # GetLevelRushAsync MEDIDO parte6
async def level_rush_status(request: Request):
    """Evento de subida de nivel. enabled do config (captura: false = encerrado).
    state por tier: claimed / claimable (nivel atingido) / in_progress."""
    from main import load, save
    db = load(); u = find_user_loose(db, request)
    cfg = _level_rush_cfg()
    level = int((u or {}).get("nivel") or (u or {}).get("level") or 1)
    claimed = set((u or {}).get("levelRushClaimed", [])) if u else set()
    enabled = bool(cfg.get("enabled"))
    tiers = []
    for t in cfg.get("tiers", []):
        if t["level"] in claimed:
            state = "claimed"
        elif level >= t["level"]:
            state = "claimable"
        else:
            state = "in_progress"
        tiers.append({"days": t.get("days"), "level": t["level"], "state": state,
                      "rewards": t["rewards"]})
    if u is not None:
        save(db)
    return {"success": True, "enabled": enabled, "active": enabled,
            "startedAt": cfg.get("startedAt"), "endsAt": cfg.get("endsAt"),
            "currentLevel": level, "tiers": tiers}


@router.post("/api/rewards/level-rush/claim")   # ClaimLevelRushAsync(level) MEDIDO parte6
async def level_rush_claim(request: Request):
    """Reivindica um tier. Inativo -> erro oficial MEDIDO. Ativo -> exige nivel atingido."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "rewards": [], "error": "USER_NOT_FOUND"}
    cfg = _level_rush_cfg()
    if not cfg.get("enabled"):
        return {"success": False, "rewards": [], "error": "O evento de subida de nível não está ativo."}
    try:
        lv = int(body.get("level"))
    except (TypeError, ValueError):
        return {"success": False, "rewards": [], "error": "VALIDATION_ERROR"}
    tier = next((t for t in cfg.get("tiers", []) if int(t["level"]) == lv), None)
    if not tier:
        return {"success": False, "rewards": [], "error": "Tier inválido."}
    claimed = u.setdefault("levelRushClaimed", [])
    if lv in claimed:
        return {"success": False, "rewards": [], "error": "Já reivindicado."}
    if int(u.get("nivel") or u.get("level") or 1) < lv:
        return {"success": False, "rewards": [], "error": "Nível insuficiente."}
    out = []
    for r in tier["rewards"]:
        bag_add(u, str(r["itemId"]), int(r["amount"]))
        out.append({"itemId": str(r["itemId"]), "amount": int(r["amount"])})
    claimed.append(lv)
    save(db)
    return {"success": True, "rewards": out}


@router.post("/api/silver/reward/{battle_id}")   # ClaimBattleSilverAsync (MEDIDO parte12)
async def silver_reward_claim(battle_id: str, request: Request):
    """Claim do reward em prata de uma batalha (ex. battleToken do ataque de altar).
    MEDIDO parte12: tokens expiram rapido -> 'Batalha nao encontrada' quando nao existe.
    Nenhum claim com sucesso foi capturado (sempre expirado), entao sem battle armazenado -> erro oficial."""
    from main import load, find_user
    db = load(); u = find_user(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    pending = (u.get("pendingBattleRewards") or {}).get(str(battle_id))
    if not pending:
        return {"success": False, "error": "Batalha nao encontrada."}
    from main import save
    bag = u.setdefault("bag", {})
    bag["silver"] = int(bag.get("silver", 0)) + int(pending.get("silver", 0))
    u["pendingBattleRewards"].pop(str(battle_id), None)
    save(db)
    return {"success": True, "silver": int(pending.get("silver", 0))}
