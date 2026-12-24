"""AtlasApi (3.3.2, shapes medidos no metadata; DTOs de propriedades em PascalCase):
  GET  /api/atlas/progress        -> AtlasProgressResponse {Success, Discovered, DiscoveredBeasts, MaxUniqueOwned, Error}
  POST /api/atlas/sync            body {discovered:[], discoveredBeasts:[]} -> AtlasProgressResponse
  GET  /api/atlas/rewards-config  -> AtlasRewardsConfigResponse {Success, Rewards, CollectId, LastCollectedIndex, CurrentProgress, Error}
  POST /api/atlas/claim           body {txnId} -> ClaimRewardResponse

DADOS MEDIDOS: listas descobertas vem do proprio cliente via SyncAtlasProgressAsync
(descoberta e visual — o cliente informa o que ja viu). Persistimos por conta em
user["atlas"] = {discovered, discoveredBeasts, maxUniqueOwned}.
NAO MEDIDO:
  - maxUniqueOwned: o servidor oficial contabiliza algo proprio; aqui so mantemos o
    valor persistido (0 por padrao, nunca inventado a partir de contagem local).
  - tabela de recompensas do atlas (thresholds/rewards) e indice coletado -> erro explicito.
"""
import json as _json
from pathlib import Path as _P
from fastapi import APIRouter, Request
from common import find_user_loose, claim_response, bag_add, today_utc

router = APIRouter(prefix="/api/atlas")

try:
    _ATLAS_REWARDS = _json.loads((_P(__file__).parent / "data" / "official" / "atlas_rewards.json").read_text(encoding="utf-8")).get("rewards", [])
except Exception:
    _ATLAS_REWARDS = []


def _max_unique(u):
    """maxUniqueOwned = quantidade de ids de personagem distintos que a conta possui."""
    ids = {str(c.get("id")) for c in (u or {}).get("characters", []) if c.get("id") is not None}
    return len(ids)


def _progress_response(u, error=None, success=True):
    a = (u or {}).get("atlas") or {}
    return {"success": success, "discovered": list(a.get("discovered") or []),
            "discoveredBeasts": list(a.get("discoveredBeasts") or []),
            "maxUniqueOwned": _max_unique(u), "error": error}


@router.get("/progress")                     # GetAtlasProgressAsync
def atlas_progress(request: Request):
    from main import load
    u = find_user_loose(load(), request)
    return _progress_response(u)


@router.post("/sync")                        # SyncAtlasProgressAsync(discovered, discoveredBeasts)
async def atlas_sync(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}

    def _strs(v):
        if isinstance(v, list):
            return [str(x) for x in v if x is not None and str(x)]
        return []

    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return _progress_response(None, error="USER_NOT_FOUND", success=False)
    a = u.setdefault("atlas", {})
    discovered = body.get("discovered", body.get("Discovered"))
    beasts = body.get("discoveredBeasts", body.get("DiscoveredBeasts"))
    if discovered is not None:
        a["discovered"] = _strs(discovered)
    if beasts is not None:
        a["discoveredBeasts"] = _strs(beasts)
    a.setdefault("discovered", [])
    a.setdefault("discoveredBeasts", [])
    a.setdefault("maxUniqueOwned", 0)
    save(db)
    return _progress_response(u)


@router.get("/rewards-config")               # GetAtlasRewardsConfigAsync (MEDIDO)
def atlas_rewards_config(request: Request):
    from main import load
    u = find_user_loose(load(), request)
    claimed = ((u or {}).get("atlas") or {}).get("claimed") or []
    return {"success": True, "rewards": _ATLAS_REWARDS, "collectId": None,
            "lastCollectedIndex": (max(claimed) if claimed else -1),
            "currentProgress": _max_unique(u), "error": None}


@router.post("/claim")                       # ClaimAtlasRewardAsync(txnId) (MEDIDO)
async def atlas_claim(request: Request):
    """MEDIDO: exige txnId. Concede recompensas dos thresholds atingidos (maxUniqueOwned)."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    if not body.get("txnId"):
        return {"success": False, "error": "[\n  {\n    \"code\": \"invalid_type\",\n    \"expected\": \"string\",\n    \"received\": \"undefined\",\n    \"path\": [\n      \"txnId\"\n    ],\n    \"message\": \"Required\"\n  }\n]"}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return claim_response(success=False, error="USER_NOT_FOUND")
    unique = _max_unique(u)
    a = u.setdefault("atlas", {})
    claimed = a.setdefault("claimed", [])
    granted = []
    for idx, rw in enumerate(_ATLAS_REWARDS):
        if unique >= int(rw.get("threshold") or 0) and idx not in claimed:
            iid = str(rw.get("reward")); amt = int(rw.get("rewardValue") or 0)
            bag_add(u, iid, amt)
            granted.append({"itemId": iid, "amount": amt})
            claimed.append(idx)
    if not granted:
        return {"success": False, "code": "NOTHING_TO_CLAIM", "rewards": [],
                "currentProgress": unique}
    save(db)
    return {"success": True, "rewards": granted, "currentProgress": unique}
