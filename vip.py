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
from datetime import datetime, timezone
from fastapi import APIRouter, Request
from common import find_user_loose, now_iso

router = APIRouter()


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
    return {
        "success": success, "enabled": False, "active": bool(u.get("vipActive")),
        "permanent": False, "level": int(u.get("vipLevel") or 0),
        "goldRecharged": int(u.get("vipGoldRecharged") or 0),
        "expiresAt": u.get("vipExpiresAt"), "nextLevelGold": None,
        "serverTime": now_iso(), "levels": [],
        "rewards": {"energy": 0, "dailyItems": [], "couponItems": [],
                    "canClaim": False, "nextDailyAt": None},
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
    from main import load
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    u = find_user_loose(load(), request)
    return {"success": False, "code": None, "replay": False, "dailyItems": [],
            "couponItems": [], "overview": _overview(u, error="VIP_REWARDS_NOT_MEASURED"),
            "error": "VIP_REWARDS_NOT_MEASURED"}
