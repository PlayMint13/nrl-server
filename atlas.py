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
from fastapi import APIRouter, Request
from common import find_user_loose, claim_response

router = APIRouter(prefix="/api/atlas")


def _atlas(u):
    a = (u or {}).get("atlas") or {}
    return {"Discovered": list(a.get("discovered") or []),
            "DiscoveredBeasts": list(a.get("discoveredBeasts") or []),
            "MaxUniqueOwned": int(a.get("maxUniqueOwned") or 0)}


def _progress_response(u, error=None, success=True):
    a = _atlas(u)
    return {"Success": success, "Discovered": a["Discovered"],
            "DiscoveredBeasts": a["DiscoveredBeasts"],
            "MaxUniqueOwned": a["MaxUniqueOwned"], "Error": error}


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


@router.get("/rewards-config")               # GetAtlasRewardsConfigAsync
def atlas_rewards_config(request: Request):
    from main import load
    find_user_loose(load(), request)
    return {"Success": False, "Rewards": [], "CollectId": None,
            "LastCollectedIndex": 0, "CurrentProgress": 0,
            "Error": "ATLAS_REWARDS_CONFIG_NOT_MEASURED"}


@router.post("/claim")                       # ClaimAtlasRewardAsync(txnId)
async def atlas_claim(request: Request):
    try:
        await request.json()
    except Exception:
        pass
    return claim_response(success=False, error="ATLAS_REWARDS_NOT_MEASURED")
