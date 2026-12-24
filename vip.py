"""VipApi (3.3.2, shapes medidos no metadata):
  GET  /api/user/vip          -> VipStatusResponse {success, nivel, vipAtivo, vipExpiresAt, error}
  GET  /api/user/vip/{userId} -> VipStatusResponse (consulta outro usuario)
  GET  /api/vip               -> VipOverviewResponse {success, enabled, active, permanent, level,
                                                       goldRecharged, expiresAt, nextLevelGold,
                                                       serverTime, levels, rewards, error}
  POST /api/vip/claim         body {txnId} -> VipClaimResponse

MEDIDO: shape dos DTOs; estado do usuario guardado em user["vipLevel"]/["vipActive"]/["vipExpiresAt"]/
  ["vipGoldRecharged"] (default 0/false — conta sem recarga nao tem VIP).
NAO MEDIDO: tabela de niveis VIP (requiredGold, dailyEnergy, dailyChestItemId, monthlyCoupons,
  discountPercent, bonus etc.), recompensas e custo/regra do claim. Sem a tabela o overview
  fica com enabled=false/levels=[] e o claim responde VIP_REWARDS_NOT_MEASURED.
"""
import json as _json
from pathlib import Path as _P
from datetime import datetime, timezone
from fastapi import APIRouter, Request
from common import find_user_loose, now_iso, today_utc, bag_add

router = APIRouter()

try:
    _VIP_LEVELS = _json.loads((_P(__file__).parent / "data" / "official" / "vip_levels.json").read_text(encoding="utf-8")).get("levels", [])
except Exception:
    _VIP_LEVELS = []


def _level_for_gold(gold):
    lvl = 0
    nxt = None
    for L in _VIP_LEVELS:
        if gold >= int(L.get("requiredGold") or 0):
            lvl = int(L.get("level") or 0)
        elif nxt is None:
            nxt = int(L.get("requiredGold") or 0)
    return lvl, nxt


def _level_cfg(level):
    return next((L for L in _VIP_LEVELS if int(L.get("level") or 0) == level), None)


def _status(u, error=None, success=True):
    u = u or {}
    nivel = int(u.get("vipLevel") or 0)
    expires = u.get("vipExpiresAt")
    active = bool(u.get("vipActive"))
    if active and expires:
        try:
            exp = datetime.fromisoformat(str(expires).replace("Z", "+00:00"))
            active = exp > datetime.now(timezone.utc)
        except Exception:
            pass
    return {"success": success, "nivel": nivel, "vipAtivo": active,
            "vipExpiresAt": expires, "error": error}


def _overview(u, error=None, success=True):
    u = u or {}
    gold = int(u.get("vipGoldRecharged") or 0)
    level, next_gold = _level_for_gold(gold)
    active = bool(u.get("vipActive"))
    can_claim = active and level > 0 and (u.get("vipClaimDate") != today_utc())
    return {
        "success": success, "enabled": True, "active": active,
        "permanent": bool(u.get("vipPermanent")), "level": level,
        "goldRecharged": gold, "expiresAt": u.get("vipExpiresAt"),
        "nextLevelGold": next_gold, "serverTime": now_iso(), "levels": _VIP_LEVELS,
        "rewards": {"energy": int((_level_cfg(level) or {}).get("dailyEnergy") or 0) if level else 0,
                    "dailyItems": [], "couponItems": [],
                    "canClaim": can_claim, "nextDailyAt": None},
        "error": error,
    }


@router.get("/api/user/vip")               # GetMyVipStatusAsync
def vip_my_status(request: Request):
    from main import load
    u = find_user_loose(load(), request)
    return _status(u)


@router.get("/api/user/vip/{user_id}")     # GetUserVipStatusAsync(userId)
def vip_user_status(user_id: str, request: Request):
    from main import load
    db = load()
    u = db.get("users", {}).get(user_id)
    if u is None:
        u = next((x for x in db.get("users", {}).values()
                  if x.get("accountUserId") == user_id or x.get("userId") == user_id), None)
    if u is None:
        return _status(None, error="USER_NOT_FOUND", success=False)
    return _status(u)


@router.get("/api/vip")                    # GetOverviewAsync
def vip_overview(request: Request):
    from main import load
    u = find_user_loose(load(), request)
    return _overview(u)


@router.post("/api/vip/claim")             # ClaimAsync(txnId)
async def vip_claim(request: Request):
    """MEDIDO: exige txnId. VIP inativo -> code INACTIVE. Ativo -> concede energia diaria +
    item do bau diario do nivel (dailyChestItemId), 1x/dia."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    if not body.get("txnId"):
        return {"success": False, "error": "INVALID_REQUEST", "details": [
            {"code": "invalid_type", "expected": "string", "received": "undefined",
             "path": ["txnId"], "message": "Required"}]}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    gold = int(u.get("vipGoldRecharged") or 0)
    level, _ = _level_for_gold(gold)
    if not u.get("vipActive") or level <= 0:
        return {"success": False, "replay": False, "code": "INACTIVE",
                "dailyItems": [], "couponItems": [], "overview": _overview(u)}
    if u.get("vipClaimDate") == today_utc():
        return {"success": False, "replay": True, "code": "ALREADY_CLAIMED",
                "dailyItems": [], "couponItems": [], "overview": _overview(u)}
    cfg = _level_cfg(level) or {}
    daily_items = []
    chest = cfg.get("dailyChestItemId")
    if chest:
        bag_add(u, str(chest), 1)
        daily_items.append({"itemId": str(chest), "amount": 1})
    energy = int(cfg.get("dailyEnergy") or 0)
    if energy:
        u["energy"] = int(u.get("energy") or 0) + energy
    u["vipClaimDate"] = today_utc()
    save(db)
    return {"success": True, "replay": False, "code": None,
            "dailyItems": daily_items, "couponItems": [], "energy": energy,
            "overview": _overview(u)}
