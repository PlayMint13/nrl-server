"""game/shop/* — Invocacao (summon / banner).

Endpoints e DTOs MEDIDOS no cliente (ShopApi):
  GET  game/shop/banner/showcase       -> BannerShowcaseResult {success, characters:[{id,star}], featuredId, endsAt, error}
  GET  game/shop/banner/info           -> BannerInfoResult {success, currentPity, costGold, usageTotal, endsAt, error}
  POST game/shop/purchase/banner       -> PurchaseResult (pull padrao do banner)
  POST game/shop/purchase/random-4star -> PurchaseResult (garante 4*)
  POST game/shop/purchase/random-5star -> PurchaseResult (garante 5*)

Pool de invocacao = catalogo real (campo isInSummonPool): 56 cartas
  (2*:12, 3*:4, 4*:21, 5*:19). baseStar define a raridade.

APROXIMACAO MARCADA: custo, taxas por estrela e pity eram computados pelo SERVIDOR
original e NAO existem no cliente/bundles. Uso defaults razoaveis abaixo; troco pelos
valores reais quando capturarmos o trafego do original.
"""
import json
import random
from pathlib import Path
from fastapi import APIRouter, Request
import characters as charlib

router = APIRouter(prefix="/api/game/shop")
BASE = Path(__file__).parent
_CAT = {str(c["id"]): c for c in json.load(open(BASE / "data" / "characters_catalog.json", encoding="utf-8"))}

# ---- ECONOMIA (APROXIMADA; nao esta no cliente) ----
_COST_GOLD = 150                                   # custo por pull
_PITY_5STAR = 100                                  # 5* garantido ao atingir o pity
_RATES = [(5, 0.03), (4, 0.12), (3, 0.25), (2, 0.60)]  # taxas por estrela


def _pool_by_star():
    pool = {}
    for cid, c in _CAT.items():
        if c.get("isInSummonPool"):
            pool.setdefault(int(c.get("baseStar") or 2), []).append(cid)
    return pool


_POOL = _pool_by_star()
_MIN_STAR = min(_POOL.keys()) if _POOL else 2


def _roll_star(pity):
    if pity + 1 >= _PITY_5STAR and _POOL.get(5):
        return 5
    r = random.random()
    acc = 0.0
    for star, rate in _RATES:
        acc += rate
        if r <= acc and _POOL.get(star):
            return star
    return _MIN_STAR


def _pick(star):
    cands = _POOL.get(star) or _POOL.get(_MIN_STAR) or [next(iter(_CAT))]
    return random.choice(cands)


def _do_pull(user, forced_star=None):
    pity = int(user.get("summonPity") or 0)
    star = forced_star if forced_star else _roll_star(pity)
    if not _POOL.get(star):
        star = _MIN_STAR
    cid = _pick(star)
    charlib.grant(user, cid)
    user["summonPity"] = 0 if star >= 5 else pity + 1           # pity reseta no 5*
    user["gold"] = max(0, int(user.get("gold") or 0) - _COST_GOLD)  # custo (clamp em 0)
    return cid, star


def _purchase_result(user, cid, star):
    return {"success": True, "characters": [], "star": float(star),
            "newPity": int(user.get("summonPity") or 0), "tokenRemaining": None,
            "newGoldBalance": int(user.get("gold") or 0), "usageTotal": None,
            "grantedCharacterId": str(cid), "packDrawnIds": None, "packDrawnStars": None,
            "packRemainingIds": None, "packRemainingStars": None, "packRemainingCount": None,
            "bannerFlags": None, "packStars": None, "paidWith": "gold", "error": None}


def _fail(err):
    return {"success": False, "characters": None, "star": None, "newPity": None,
            "tokenRemaining": None, "newGoldBalance": None, "usageTotal": None,
            "grantedCharacterId": None, "packDrawnIds": None, "packDrawnStars": None,
            "packRemainingIds": None, "packRemainingStars": None, "packRemainingCount": None,
            "bannerFlags": None, "packStars": None, "paidWith": None, "error": err}


@router.get("/banner/showcase")      # BannerShowcaseResult
def showcase(request: Request):
    chars = [{"id": cid, "star": float(c.get("baseStar") or 2)}
             for cid, c in _CAT.items() if c.get("isInSummonPool")]
    featured = (_POOL.get(5) or [None])[0]
    return {"success": True, "characters": chars, "featuredId": featured, "endsAt": None, "error": None}


@router.get("/banner/info")          # BannerInfoResult
def info(request: Request):
    from main import load, find_user
    u = find_user(load(), request)
    pity = int((u or {}).get("summonPity") or 0)
    return {"success": True, "currentPity": pity, "costGold": _COST_GOLD,
            "usageTotal": 0, "endsAt": None, "error": None}


@router.post("/purchase/banner")     # PurchaseResult
async def purchase_banner(request: Request):
    from main import load, save, find_user
    db = load(); u = find_user(db, request)
    if u is None:
        return _fail("USER_NOT_FOUND")
    cid, star = _do_pull(u)
    save(db)
    return _purchase_result(u, cid, star)


@router.post("/purchase/random-4star")   # PurchaseResult (garante 4*)
async def purchase_4(request: Request):
    from main import load, save, find_user
    db = load(); u = find_user(db, request)
    if u is None:
        return _fail("USER_NOT_FOUND")
    cid, star = _do_pull(u, forced_star=4)
    save(db)
    return _purchase_result(u, cid, star)


@router.post("/purchase/random-5star")   # PurchaseResult (garante 5*)
async def purchase_5(request: Request):
    from main import load, save, find_user
    db = load(); u = find_user(db, request)
    if u is None:
        return _fail("USER_NOT_FOUND")
    cid, star = _do_pull(u, forced_star=5)
    save(db)
    return _purchase_result(u, cid, star)
