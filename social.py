"""Sistemas sociais/recompensa MEDIDOS das capturas parte3:
friends/lottery, referrals, grow-fund/community-rewards, rewards/consume-gold.
Valores em data/official/social_rewards.json (ver _source la)."""
import json
import random
from pathlib import Path
from fastapi import APIRouter, Request
from common import find_user_loose, bag_add
import characters as _charlib

router = APIRouter()
_DATA = Path(__file__).parent / "data" / "official"
try:
    _CFG = json.loads((_DATA / "social_rewards.json").read_text(encoding="utf-8"))
except Exception:
    _CFG = {}


# ---- friends/lottery (loteria de amigos, pontos de amizade) ---------------------
@router.get("/api/friends/lottery")
def friends_lottery_info():
    lot = _CFG.get("friends_lottery") or {}
    return {"success": True, "costPerDraw": int(lot.get("costPerDraw") or 100),
            "maxDraws": int(lot.get("maxDraws") or 10)}


@router.post("/api/friends/lottery/draw")
async def friends_lottery_draw(request: Request):
    """MEDIDO: custo 100 pontos de amizade por draw, ate maxDraws. Concede personagens do
    pool medido (10 chars, 21 draws). friendPoints no user."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    try:
        count = int(body.get("count") or 1)
    except (TypeError, ValueError):
        count = 1
    lot = _CFG.get("friends_lottery") or {}
    cost_per = int(lot.get("costPerDraw") or 100)
    max_draws = int(lot.get("maxDraws") or 10)
    pool = lot.get("pool") or []
    count = max(1, min(count, max_draws))
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    if not pool:
        return {"success": False, "error": "LOTTERY_POOL_NOT_MEASURED"}
    cost = cost_per * count
    pts = int(u.get("friendPoints") or 0)
    if pts < cost:
        return {"success": False, "error": "INSUFFICIENT_FRIEND_POINTS",
                "cost": cost, "friendPointsBalance": pts}
    u["friendPoints"] = pts - cost
    out = []
    for _ in range(count):
        ch = _charlib.grant(u, random.choice(pool), with_equipment=True)
        out.append({"character": _charlib.official_char_entry(u, ch)})
    save(db)
    return {"success": True, "count": count, "cost": cost,
            "friendPointsBalance": int(u["friendPoints"]), "characters": out}


# ---- referrals (indicacoes) -----------------------------------------------------
def _ref_state(u):
    st = u.get("referrals")
    if not isinstance(st, dict):
        st = {"invitedCount": 0, "claimed": [], "inviterCode": None}
        u["referrals"] = st
    st.setdefault("claimed", [])
    return st


@router.get("/api/referrals")
def referrals_get(request: Request):
    from main import load
    u = find_user_loose(load(), request)
    st = _ref_state(u) if u else {"invitedCount": 0, "claimed": []}
    milestones = {int(k): v for k, v in (_CFG.get("referrals") or {}).items()}
    return {"success": True, "invitedCount": int(st.get("invitedCount") or 0),
            "claimedMilestones": st.get("claimed") or [],
            "milestones": [{"requiredInvites": k, "rewards": v} for k, v in sorted(milestones.items())]}


@router.post("/api/referrals/redeem")
async def referrals_redeem(request: Request):
    """MEDIDO: {inviterCode} -> registra convite, retorna invitedCount + unlockedMilestones."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    code = str(body.get("inviterCode") or "")
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    if not code:
        return {"success": False, "error": "INVALID_CODE"}
    st = _ref_state(u)
    if st.get("inviterCode"):
        return {"success": False, "error": "ALREADY_REDEEMED", "inviterCode": st["inviterCode"]}
    st["inviterCode"] = code
    st["invitedCount"] = int(st.get("invitedCount") or 0) + 1
    thresholds = sorted(int(k) for k in (_CFG.get("referrals") or {}))
    unlocked = [t for t in thresholds if st["invitedCount"] >= t]
    save(db)
    return {"success": True, "inviterCode": code, "invitedCount": st["invitedCount"],
            "unlockedMilestones": unlocked}


@router.post("/api/referrals/claim")
async def referrals_claim(request: Request):
    """MEDIDO: {rewardType, requiredInvites, txnId} -> rewards se invitedCount>=requiredInvites."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    try:
        req_inv = int(body.get("requiredInvites") or 0)
    except (TypeError, ValueError):
        req_inv = 0
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "rewards": [], "error": "USER_NOT_FOUND"}
    st = _ref_state(u)
    table = _CFG.get("referrals") or {}
    rewards = table.get(str(req_inv))
    if rewards is None:
        return {"success": False, "rewards": [], "error": "MILESTONE_NOT_FOUND"}
    if int(st.get("invitedCount") or 0) < req_inv:
        return {"success": False, "rewards": [], "error": "NOT_ENOUGH_INVITES"}
    if req_inv in (st.get("claimed") or []):
        return {"success": True, "rewards": rewards, "alreadyClaimed": True}
    for r in rewards:
        bag_add(u, str(r.get("id")), int(r.get("quantity") or 0))
    st.setdefault("claimed", []).append(req_inv)
    save(db)
    return {"success": True, "rewards": rewards, "alreadyClaimed": False}


# ---- grow-fund/community-rewards ------------------------------------------------
@router.get("/api/grow-fund/community-rewards")
def grow_fund_info(request: Request):
    from main import load
    u = find_user_loose(load(), request)
    claimed = ((u or {}).get("growFundClaimed")) or []
    gf = _CFG.get("grow_fund") or {}
    tiers = []
    for thr in sorted(int(k) for k in gf):
        items = gf[str(thr)]
        iid = next(iter(items)); qty = items[iid]
        tiers.append({"threshold": thr, "itemId": iid, "quantity": qty})
    return {"success": True, "tiers": tiers, "claimed": claimed}


@router.post("/api/grow-fund/community-rewards/claim")
async def grow_fund_claim(request: Request):
    """MEDIDO: {threshold} -> {threshold, itemId, quantity, resolvedItemId}."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    try:
        thr = int(body.get("threshold") or 0)
    except (TypeError, ValueError):
        thr = 0
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    gf = _CFG.get("grow_fund") or {}
    items = gf.get(str(thr))
    if not items:
        return {"success": False, "error": "THRESHOLD_NOT_FOUND"}
    claimed = u.setdefault("growFundClaimed", [])
    if thr in claimed:
        return {"success": False, "error": "ALREADY_CLAIMED", "threshold": thr}
    iid = next(iter(items)); qty = int(items[iid])
    bag_add(u, iid, qty)
    claimed.append(thr)
    save(db)
    return {"success": True, "threshold": thr, "itemId": iid, "quantity": qty, "resolvedItemId": iid}


# ---- rewards/consume-gold -------------------------------------------------------
@router.get("/api/rewards/consume-gold/config")
def consume_gold_config(request: Request):
    cg = _CFG.get("consume_gold") or {}
    return {"success": True, "milestones": [{"milestone": int(k), "rewards": v} for k, v in sorted(cg.items(), key=lambda x: int(x[0]))]}


@router.post("/api/rewards/consume-gold/claim")
async def consume_gold_claim(request: Request):
    """MEDIDO: {txnId, milestone} -> rewards. So milestones 1000/3000 capturados."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    ms = str(body.get("milestone") or "")
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "rewards": [], "error": "USER_NOT_FOUND"}
    cg = _CFG.get("consume_gold") or {}
    rewards = cg.get(ms)
    if rewards is None:
        return {"success": False, "rewards": [], "error": "MILESTONE_NOT_MEASURED"}
    claimed = u.setdefault("consumeGoldClaimed", [])
    if ms in claimed:
        return {"success": False, "rewards": [], "error": "ALREADY_CLAIMED"}
    for r in rewards:
        bag_add(u, str(r.get("itemId")), int(r.get("amount") or 0))
    claimed.append(ms)
    save(db)
    return {"success": True, "rewards": rewards}


# ---- friends (sistema social) MEDIDO (capturas parte3) --------------------------
# Servidor solo: listas vazias por padrao. O funcional e friends/leader/use (ganha
# pontos de amizade: 10/uso, cap 200/dia) que alimenta a loteria.
from common import today_utc as _today_utc

FRIEND_POINTS_PER_USE = 10
FRIEND_DAILY_CAP = 200


@router.get("/api/friends/list")
def friends_list(request: Request):
    return {"success": True, "friends": []}


@router.get("/api/friends/requests")
def friends_requests(request: Request):
    return {"success": True, "sent": [], "received": []}


@router.get("/api/friends/allies")
def friends_allies(request: Request):
    return {"success": True, "allies": []}


@router.post("/api/friends/request")
async def friends_request(request: Request):
    return {"success": True}


@router.post("/api/friends/accept")
async def friends_accept(request: Request):
    return {"success": True}


@router.post("/api/friends/leader/use")
async def friends_leader_use(request: Request):
    """MEDIDO: usar o lider de um amigo ganha 10 pontos de amizade, cap 200/dia."""
    from main import load, save
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    st = u.setdefault("friendLeader", {"date": _today_utc(), "earnedToday": 0})
    if st.get("date") != _today_utc():
        st["date"] = _today_utc(); st["earnedToday"] = 0
    earned_today = int(st.get("earnedToday") or 0)
    if earned_today >= FRIEND_DAILY_CAP:
        return {"success": False, "error": "DAILY_CAP_REACHED",
                "pointsEarned": 0, "pointsEarnedToday": earned_today, "dailyCap": FRIEND_DAILY_CAP}
    gain = min(FRIEND_POINTS_PER_USE, FRIEND_DAILY_CAP - earned_today)
    u["friendPoints"] = int(u.get("friendPoints") or 0) + gain
    st["earnedToday"] = earned_today + gain
    save(db)
    return {"success": True, "pointsEarned": gain, "pointsEarnedToday": st["earnedToday"],
            "isFriend": True, "dailyCap": FRIEND_DAILY_CAP}
