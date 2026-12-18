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
# equipamento default concedido em cada carta sacada. OBSERVADO p/ 6046 (1 amostra):
# armor id "1", weapon id "2", bandana id "9", todos star "2".
_PULL_EQUIP = (("1", "armor"), ("2", "weapon"), ("9", "bandana"))
_PULL_EQUIP_STAR = "2"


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
    """Concede a carta + 3 equipamentos default. equipedSlot fica -1 (banco)."""
    ch = charlib.grant(user, cid)        # grant seta slot=None -> equipedSlot -1
    ch["star"] = float(star)
    equips, uids = [], []
    for eid, slotname in _PULL_EQUIP:
        euid = str(uuid.uuid4())
        equips.append({"uid": euid, "id": eid, "star": _PULL_EQUIP_STAR, "exp": 0,
                       "ownerUID": ch["uid"], "slot": slotname})
        uids.append(euid)
    ch["equip"] = {"armor": uids[0], "weapon": uids[1], "bandana": uids[2]}
    user.setdefault("equipments", []).extend(equips)
    return ch, equips, uids


def _pulled_character_dto(ch, cid, star, uids):
    base_star = int(_CAT.get(str(cid), {}).get("baseStar") or int(star) or 4)
    return {"bloqueado": False, "equipedSlot": -1,
            "equipmentUID0": uids[0], "equipmentUID1": uids[1], "equipmentUID2": uids[2],
            "estrelas": str(base_star), "exp": 0, "id": str(cid), "petUid": "", "uid": ch["uid"]}


def _purchase_result(user, ch, cid, star, equips, uids):
    p = user["pack4"]
    return {"success": True,
            "characters": [{"character": _pulled_character_dto(ch, cid, star, uids),
                            "equipments": [{"exp": 0, "id": e["id"], "star": e["star"],
                                            "ownerUID": e["ownerUID"], "uid": e["uid"]} for e in equips]}],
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
    ch, equips, uids = _grant_pulled(u, cid, star)
    u["gold"] = max(0, int(u.get("gold") or 0) - _COST_PACK4)
    save(db)
    return _purchase_result(u, ch, cid, star, equips, uids)


@router.post("/purchase/random-5star")   # pacote 5 estrelas garantido (shape NAO capturado)
async def purchase_5star(request: Request):
    from main import load, save, find_user
    db = load(); u = find_user(db, request)
    if u is None:
        return _fail("USER_NOT_FOUND")
    cid = random.choice(_POOL.get(5) or [_BANNER_FEATURED])
    star = int(_CAT.get(str(cid), {}).get("baseStar") or 5)
    ch, equips, uids = _grant_pulled(u, cid, star)
    u["gold"] = max(0, int(u.get("gold") or 0) - _COST_5STAR)
    save(db)
    res = _purchase_result(u, ch, cid, star, equips, uids)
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
    from main import load, save, find_user
    db = load(); u = find_user(db, request)
    if u is None:
        return _fail("USER_NOT_FOUND")
    # pull aleatorio do pool; banner favorece featured. Shape reaproveita o do pack4
    # (o shape real do banner NAO foi capturado).
    cid = _BANNER_FEATURED if random.random() < 0.5 else random.choice(_POOL.get(5) or [_BANNER_FEATURED])
    star = int(_CAT.get(str(cid), {}).get("baseStar") or 5)
    ch, equips, uids = _grant_pulled(u, cid, star)
    u["gold"] = max(0, int(u.get("gold") or 0) - _COST_BANNER)
    u["summonPity"] = 0
    save(db)
    res = _purchase_result(u, ch, cid, star, equips, uids)
    res.pop("packDrawnIds", None); res.pop("packRemainingIds", None)   # banner nao e pack4
    return res
