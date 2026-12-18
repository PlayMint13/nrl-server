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

# ---- ECONOMIA ----
# Custos por pacote:
#   _COST_BANNER = 280  -> MEDIDO. Ouro 3000->2720 na gravacao do tutorial original
#                          (3051251.mp4), rotulo "Consumo: 280" na tela de revelacao.
#   _COST_5STAR  = 4000 -> EXIBIDO na loja do original ("Extrai sempre cartas de 5
#                          estrelas"); nao verificado por delta de ouro.
#   _COST_4STAR  = 150  -> NAO MEDIDO (placeholder herdado; trocar quando capturar).
_COST_BANNER = 280
_COST_5STAR = 4000
_COST_4STAR = 150                                  # NAO MEDIDO
_COST_GOLD = _COST_BANNER                          # custo do pull padrao (compat)
_PITY_5STAR = 100                                  # APROXIMADO (nao esta no cliente)
_RATES = [(5, 0.03), (4, 0.12), (3, 0.25), (2, 0.60)]  # APROXIMADO (nao esta no cliente)

# Starter forcado no tutorial. MEDIDO (1 amostra, 3051251.mp4): a 1a recruta do
# tutorial foi Tsunade (id 6046, baseStar 4, Element_Cure). Forcado SO durante o
# tutorial (firstTime ausente das flags) p/ o fluxo guiado "ver propriedades da
# carta" achar a carta esperada; fora do tutorial o pull volta a ser aleatorio.
_TUTORIAL_STARTER_ID = "6046"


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


def _in_tutorial(user):
    """True enquanto o tutorial newbie nao foi concluido (flag firstTime ausente)."""
    t = (user or {}).get("tutorial") or {}
    return "firstTime" not in (t.get("flags") or [])


def _do_pull(user, cost, forced_star=None, forced_cid=None):
    pity = int(user.get("summonPity") or 0)
    if forced_cid is not None:
        cid = str(forced_cid)
        c = _CAT.get(cid) or {}
        star = int(c.get("baseStar") or forced_star or _MIN_STAR)
    else:
        star = forced_star if forced_star else _roll_star(pity)
        if not _POOL.get(star):
            star = _MIN_STAR
        cid = _pick(star)
    ch = charlib.grant(user, cid)
    user["summonPity"] = 0 if star >= 5 else pity + 1           # pity reseta no 5*
    user["gold"] = max(0, int(user.get("gold") or 0) - int(cost))  # custo (clamp em 0)
    return cid, star, ch


def _char_response(ch, cid, star):
    """UserCharacterResponse minimo (shape MEDIDO no dump) com dados REAIS do catalogo.
    O cliente (GachaBanner.SortearPack) le result.characters[].character.id para carregar
    a arte via Addressables; sem isso a revelacao fica vazia. Campos de valor (name,
    elementType, baseStar, values) sao do catalogo. ASSUMIDO: formato de 'estrelas' = "<baseStar>.1"
    (observado "2.1" na captura character_base_info; sublevel .1 nao confirmado p/ pull fresco)."""
    c = _CAT.get(str(cid)) or {}
    base_star = int(c.get("baseStar") or int(star) or 2)
    character = {
        "uid": ch.get("uid"), "id": str(cid), "name": c.get("name") or "",
        "elementType": c.get("elementType") or "", "baseStar": base_star,
        "estrelas": f"{base_star}.1", "level": 1, "exp": 0,
        "stats": None, "suitBonus": [], "affinityPoints": 0, "equipment": None,
        "values": c.get("values"), "bloqueado": False, "equipedSlot": 0,
        "petUid": None, "skillLevels": None,
    }
    return {"character": character, "equipments": [], "finalStats": None,
            "guildLab": None, "progression": None, "leaderSkill": None}


def _purchase_result(user, cid, star, ch):
    return {"success": True, "characters": [_char_response(ch, cid, star)], "star": float(star),
            "newPity": int(user.get("summonPity") or 0), "tokenRemaining": None,
            "newGoldBalance": int(user.get("gold") or 0), "usageTotal": None,
            # packDrawn* preenchidos p/ o SortPack4KPanel montar o fluxo de virar/pegar a carta
            # (o passo [9] summon.pick_ready do tutorial depende do painel entrar no modo pick).
            "grantedCharacterId": str(cid), "packDrawnIds": [str(cid)], "packDrawnStars": [float(star)],
            "packRemainingIds": [], "packRemainingStars": [], "packRemainingCount": 0,
            "bannerFlags": None, "packStars": [float(star)], "paidWith": "gold", "error": None}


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
    return {"success": True, "currentPity": pity, "costGold": _COST_BANNER,
            "usageTotal": 0, "endsAt": None, "error": None}


@router.post("/purchase/banner")     # PurchaseResult
async def purchase_banner(request: Request):
    from main import load, save, find_user
    db = load(); u = find_user(db, request)
    if u is None:
        return _fail("USER_NOT_FOUND")
    # no tutorial a 1a recruta e forcada (Tsunade) p/ o fluxo guiado ser deterministico
    fcid = _TUTORIAL_STARTER_ID if _in_tutorial(u) else None
    cid, star, ch = _do_pull(u, _COST_BANNER, forced_cid=fcid)
    save(db)
    return _purchase_result(u, cid, star, ch)


@router.post("/purchase/random-4star")   # PurchaseResult (garante 4*)
async def purchase_4(request: Request):
    from main import load, save, find_user
    db = load(); u = find_user(db, request)
    if u is None:
        return _fail("USER_NOT_FOUND")
    cid, star, ch = _do_pull(u, _COST_4STAR, forced_star=4)
    save(db)
    return _purchase_result(u, cid, star, ch)


@router.post("/purchase/random-5star")   # PurchaseResult (garante 5*)
async def purchase_5(request: Request):
    from main import load, save, find_user
    db = load(); u = find_user(db, request)
    if u is None:
        return _fail("USER_NOT_FOUND")
    cid, star, ch = _do_pull(u, _COST_5STAR, forced_star=5)
    save(db)
    return _purchase_result(u, cid, star, ch)
