"""game/shop/* — Invocacao (pack4 do tutorial + banner).

SHAPES MEDIDOS nas respostas oficiais (zip tutorial_loja_ninja, conta TutProbe5NRL):
  GET  game/shop/pack4/state           -> {success, packDrawnIds, packDrawnStars,
                                           packRemainingIds, packRemainingStars, packRemainingCount}
  POST game/shop/purchase/random-4star -> saca 1 do pack4 (corpo {}). custo 280 ouro.
                                          retorna characters:[{character(minimo), equipments[3]}],
                                          tokenRemaining, grantedCharacterId, star, pack*.
  GET  game/shop/banner/info           -> {success, currentPity, costGold:4000, usageTotal, endsAt}
  GET  game/shop/banner/showcase       -> {success, characters:[{id:"6193",star:5}], featuredId, endsAt}

PACK4 (tutorial): pool de 9 cartas por conta, do qual se saca 1 por vez (280 ouro cada).
  MEDIDO: 9 cartas; a 1a recruta e 4 estrelas (6046 na captura); char entra com
  equipedSlot:-1 (banco) + 3 equipamentos default; apos 1 saque packRemainingCount=8.
  ASSUMIDO (1 amostra): composicao 8x4* + 1x3*; equip default armor=1/weapon=2/bandana=9 star 2.

BANNER: pacote separado de 4000 ouro (NAO e o do tutorial). costGold:4000 e featured 6193
  sao MEDIDOS; o shape do pull do banner NAO foi capturado (mantido aproximado).
"""
import json
import random
import uuid
from pathlib import Path
from fastapi import APIRouter, Request
import characters as charlib

router = APIRouter(prefix="/api/game/shop")
BASE = Path(__file__).parent
_CAT = {str(c["id"]): c for c in json.load(open(BASE / "data" / "characters_catalog.json", encoding="utf-8"))}

# ---- CUSTOS ----
# _COST_PACK4  = 280  -> MEDIDO (ouro 3000->2720 na compra random-4star do tutorial).
# _COST_BANNER = 4000 -> MEDIDO (banner/info costGold:4000).
# _COST_5STAR  = NAO MEDIDO (sem captura; placeholder marcado).
_COST_PACK4 = 280
_COST_BANNER = 4000
_COST_5STAR = 4000                                  # NAO MEDIDO (usa banner como proxy)
_BANNER_ENDS_AT = "2026-12-31T03:00:00.000Z"        # MEDIDO (banner/info e showcase)
_BANNER_FEATURED = "6193"                           # MEDIDO (showcase featuredId, 5 estrelas)

# ---- PACK4 ----
_PACK4_4STAR = 8                                    # ASSUMIDO (1 amostra)
_PACK4_3STAR = 1                                    # ASSUMIDO (1 amostra)
# equipamento default: AGORA vem por personagem do catalogo (characters_catalog[cid].equipment),
# via charlib.grant. O hardcode 1/2/9 (observado so pro 6046) foi removido - estava errado
# pros demais (ex.: 6035 = weapon 4, armor 2, bandana 14, medido no summon oficial 015).


def _pool_by_star():
    pool = {}
    for cid, c in _CAT.items():
        if c.get("isInSummonPool"):
            pool.setdefault(int(c.get("baseStar") or 2), []).append(cid)
    return pool


_POOL = _pool_by_star()


# ---------- PACK4 state ----------
def _roll_pack4():
    """Monta o pool de 9 cartas. MEDIDO: 9 cartas distintas do pool de invocacao.
    ASSUMIDO (1 amostra): 8 de 4 estrelas + 1 de 3 estrelas."""
    four = list(_POOL.get(4, []))
    three = list(_POOL.get(3, []))
    pick4 = random.sample(four, min(_PACK4_4STAR, len(four)))
    pick3 = random.sample(three, min(_PACK4_3STAR, len(three)))
    ids = pick4 + pick3
    random.shuffle(ids)
    stars = [int(_CAT[i].get("baseStar") or 4) for i in ids]
    return ids, stars


def _ensure_pack4(user):
    p = user.get("pack4")
    if not p or not (p.get("remainingIds") or p.get("drawnIds")):
        ids, stars = _roll_pack4()
        p = {"drawnIds": [], "drawnStars": [], "remainingIds": ids, "remainingStars": stars}
        user["pack4"] = p
    return p


def _pack4_state(user):
    p = _ensure_pack4(user)
    return {"success": True,
            "packDrawnIds": list(p["drawnIds"]), "packDrawnStars": list(p["drawnStars"]),
            "packRemainingIds": list(p["remainingIds"]), "packRemainingStars": list(p["remainingStars"]),
            "packRemainingCount": len(p["remainingIds"])}


def _pack4_draw(user):
    """Saca 1 carta do pack4 (move de remaining p/ drawn). Prefere 4 estrelas
    (o tutorial promete 'ninja de 4 estrelas'); se so sobrar 3*, saca 3*."""
    p = _ensure_pack4(user)
    rem = p["remainingIds"]
    if not rem:
        return None
    four_idx = [i for i, _ in enumerate(rem) if int(p["remainingStars"][i]) >= 4]
    idx = random.choice(four_idx) if four_idx else random.randrange(len(rem))
    cid = p["remainingIds"].pop(idx)
    star = p["remainingStars"].pop(idx)
    p["drawnIds"].append(cid)
    p["drawnStars"].append(star)
    return str(cid), int(star)


# ---------- grant + DTOs ----------
def _grant_pulled(user, cid, star):
    """Concede a carta com os 3 equipamentos default DO CATALOGO (por personagem, via
    charlib.grant). equipedSlot fica -1 (banco). O equipamento default NAO e fixo: vem de
    characters_catalog[cid].equipment (medido), nao mais hardcoded 1/2/9."""
    ch = charlib.grant(user, cid)        # grant seta slot=None (equipedSlot -1) + 3 equipamentos
    return ch


def _purchase_result(user, ch, cid, star):
    p = user["pack4"]
    return {"success": True,
            "characters": [charlib.official_char_entry(user, ch)],
            "tokenRemaining": 0, "grantedCharacterId": str(cid), "star": int(star),
            "packDrawnIds": list(p["drawnIds"]), "packDrawnStars": list(p["drawnStars"]),
            "packRemainingIds": list(p["remainingIds"]), "packRemainingStars": list(p["remainingStars"]),
            "packRemainingCount": len(p["remainingIds"])}


def _fail(err):
    return {"success": False, "characters": None, "tokenRemaining": None,
            "grantedCharacterId": None, "star": None, "packDrawnIds": None,
            "packDrawnStars": None, "packRemainingIds": None, "packRemainingStars": None,
            "packRemainingCount": None, "error": err}


# ---------- endpoints ----------
@router.get("/pack4/state")
def pack4_state(request: Request):
    from main import load, find_user
    u = find_user(load(), request)
    if u is None:
        return _fail("USER_NOT_FOUND")
    return _pack4_state(u)


@router.post("/purchase/random-4star")   # saque do pack4 do tutorial
async def purchase_pack4(request: Request):
    from main import load, save, find_user
    db = load(); u = find_user(db, request)
    if u is None:
        return _fail("USER_NOT_FOUND")
    drawn = _pack4_draw(u)
    if drawn is None:
        return _fail("PACK_EMPTY")
    cid, star = drawn
    ch = _grant_pulled(u, cid, star)
    u["gold"] = max(0, int(u.get("gold") or 0) - _COST_PACK4)
    save(db)
    return _purchase_result(u, ch, cid, star)


@router.post("/purchase/random-5star")   # pacote 5 estrelas garantido (shape NAO capturado)
async def purchase_5star(request: Request):
    from main import load, save, find_user
    db = load(); u = find_user(db, request)
    if u is None:
        return _fail("USER_NOT_FOUND")
    cid = random.choice(_POOL.get(5) or [_BANNER_FEATURED])
    star = int(_CAT.get(str(cid), {}).get("baseStar") or 5)
    ch = _grant_pulled(u, cid, star)
    u["gold"] = max(0, int(u.get("gold") or 0) - _COST_5STAR)
    save(db)
    res = _purchase_result(u, ch, cid, star)
    res.pop("packDrawnIds", None); res.pop("packRemainingIds", None)
    return res


@router.get("/banner/info")              # BannerInfoResult (MEDIDO)
def banner_info(request: Request):
    from main import load, find_user
    u = find_user(load(), request)
    pity = int((u or {}).get("summonPity") or 0)
    return {"success": True, "currentPity": pity, "costGold": _COST_BANNER,
            "usageTotal": 0, "endsAt": _BANNER_ENDS_AT}


@router.get("/banner/showcase")          # BannerShowcaseResult (MEDIDO)
def banner_showcase(request: Request):
    return {"success": True, "characters": [{"id": _BANNER_FEATURED, "star": 5}],
            "featuredId": _BANNER_FEATURED, "endsAt": _BANNER_ENDS_AT}


@router.post("/purchase/banner")         # banner separado (shape NAO capturado)
async def purchase_banner(request: Request):
    """Banner 10-pull MEDIDO (parte6): 1x 5 estrelas garantido + 9x 4 estrelas.
    bannerFlags marca o featured; newPity zera quando sai featured, senao +1.
    payWith 'token' (consome 1 token) ou 'gold' (_COST_BANNER). Taxa de featured ~0.35 APROXIMADA."""
    from main import load, save, find_user
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load(); u = find_user(db, request)
    if u is None:
        return _fail("USER_NOT_FOUND")
    pay = body.get("payWith") or "token"
    slot = body.get("slot") or "banner"
    tokens = int(u.get("summonTokens") or 0)
    if pay == "token":
        if tokens < 1:
            return _fail("INSUFFICIENT_TOKEN")
        u["summonTokens"] = tokens - 1
    else:
        if int(u.get("gold") or 0) < _COST_BANNER:
            return _fail("Ouro insuficiente.")
        u["gold"] = int(u.get("gold") or 0) - _COST_BANNER
    pool4 = _POOL.get(4) or [_BANNER_FEATURED]
    pool5 = _POOL.get(5) or [_BANNER_FEATURED]
    five_idx = random.randrange(10)                 # posicao do 5 estrelas no 10-pull
    is_featured = random.random() < 0.35            # APROXIMADO (3/10 dos 5* medidos)
    chars, flags, stars = [], [], []
    for i in range(10):
        if i == five_idx:
            cid = _BANNER_FEATURED if is_featured else random.choice(pool5)
            star = 5
            flag = is_featured and str(cid) == str(_BANNER_FEATURED)
        else:
            cid = random.choice(pool4)
            star = int(_CAT.get(str(cid), {}).get("baseStar") or 4)
            flag = False
        ch = _grant_pulled(u, cid, star)
        chars.append(charlib.official_char_entry(u, ch))   # {character, equipments} (mesma shape do pack4)
        flags.append(flag)
        stars.append(star)
    if any(flags):
        u["summonPity"] = 0
    else:
        u["summonPity"] = int(u.get("summonPity") or 0) + 1
    save(db)
    return {"success": True, "characters": chars, "bannerFlags": flags, "packStars": stars,
            "newPity": int(u.get("summonPity") or 0), "usageTotal": int(u.get("summonUsage") or 0),
            "tokenRemaining": int(u.get("summonTokens") or 0), "paidWith": pay, "slot": slot}
