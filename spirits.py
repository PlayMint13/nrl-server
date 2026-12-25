# spirits.py — sistema "Spirits" (novo no cliente 3.3.2; antes era "Bijuu").
# Shapes MEDIDOS do binario 3.3.2 (libil2cpp.so, REA IL2CPP metadata):
#   GET  /api/spirits                  -> List<SpiritCatalogEntry> (ARRAY PURO)
#   GET  /api/spirits/user             -> UserSpiritsResponse {success, spirits:[UserSpiritEntry]}
#   POST /api/spirits/grant            body {spiritId} -> GrantSpiritResponse {success, uid}
#   POST /api/spirits/equip            body {spiritUid} -> EquipSpiritResponse {success}
#   POST /api/spirits/lock             body {spiritUid, locked} -> SpiritLockResponse {success,isLocked,error}
#   POST /api/spirits/level-up         body {spiritUid, itemQuantity} -> LevelUpSpiritResponse
#   POST /api/spirits/absorb           body {receiverUid, donorUid} -> AbsorbSpiritResponse
#   POST /api/spirits/search           body {amount} -> SpiritSearchResponse
#   POST /api/spirits/claim-scroll     body {scrollPartIds, amount} -> ClaimScrollResponse
#   POST /api/spirits/war-scream/generate body {spiritUid, expectedCost} -> GenerateWarScreamResponse
#   POST /api/spirits/war-scream/confirm  body {spiritUid} -> ConfirmWarScreamResponse
#   POST /api/spirits/decompose-batch  body {ids} -> DecomposeBatchResponse
#
# SpiritCatalogEntry { id, name, mainAttribute, baseStar, levelMax, stats{...}, fury{...},
#                      attackSkillId, absorbAtk, path }
# UserSpiritEntry { uid, id, nivel, exp, isEquiped, isLocked,
#                   warScream:[WarScreamAttributeDto], warScreamProposal:[...],
#                   absorbedSpirits:[AbsorbedSpiritDto{catalogId,atk,donorUid,at}] }
#
# CATALOGO: servido verbatim de data/spirits_catalog.json ou bijuus_catalog.json (dado real).
# NAO MEDIDO (nao inventado — erro explicito `*_NOT_MEASURED`):
#   - curva de exp/nivel do spirit (item 36 Pedra de Alma = 500 Exp, mas a curva nao foi medida)
#   - tabela de custo/drops do search e do claim-scroll
#   - custo/atributos do war-scream generate
#   - recompensa do decompose-batch (DecomporSpiritRewardCalculator)
import json
import random
import uuid
from pathlib import Path
from fastapi import APIRouter, Request
from common import find_user_loose, now_iso, bag_count, bag_take, bag_add, today_utc

router = APIRouter()
DATA = Path(__file__).parent / "data"

# Item oficial "Pedra de Alma" (bag_items_catalog: tipo BijuuExp, "consome 500 Exp").
SOUL_STONE_ITEM = "36"


def _load_catalog():
    for fname in ("spirits_catalog.json", "bijuus_catalog.json"):
        p = DATA / fname
        if not p.exists():
            continue
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(d, list):
            return d
        if isinstance(d, dict):
            for k in ("spirits", "bijuus", "data", "catalog", "entries"):
                if isinstance(d.get(k), list):
                    return d[k]
    return []


def _catalog_by_id():
    return {str(c["id"]): c for c in _load_catalog()}


def _new_entry(spirit_id):
    return {"uid": str(uuid.uuid4()), "id": str(spirit_id), "nivel": 1, "exp": 0,
            "isEquiped": False, "isLocked": False, "warScream": [],
            "warScreamProposal": [], "absorbedSpirits": []}


def _user_spirits(u):
    return u.setdefault("spirits", [])


def _find_spirit(u, uid):
    return next((s for s in _user_spirits(u) if s.get("uid") == uid), None)


@router.get("/api/spirits")
def spirits_catalog():
    # ARRAY PURO — o cliente faz GetAllAsync() -> List<SpiritCatalogEntry>
    return _load_catalog()


@router.get("/api/spirits/user")
def spirits_user(request: Request):
    from main import load
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": True, "spirits": []}
    return {"success": True, "spirits": _user_spirits(u)}


@router.post("/api/spirits/grant")
async def spirits_grant(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    spirit_id = str(body.get("spiritId") or "")
    if spirit_id not in _catalog_by_id():
        return {"success": False, "uid": None}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "uid": None}
    e = _new_entry(spirit_id)
    _user_spirits(u).append(e)
    save(db)
    return {"success": True, "uid": e["uid"]}


@router.post("/api/spirits/equip")
async def spirits_equip(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    uid = (body or {}).get("spiritUid") if isinstance(body, dict) else None
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False}
    target = _find_spirit(u, uid)
    if target is None:
        return {"success": False}
    for s in _user_spirits(u):
        s["isEquiped"] = (s is target)
    u["equippedSpiritUid"] = target["uid"]
    save(db)
    return {"success": True}


@router.post("/api/spirits/lock")
async def spirits_lock(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    uid = body.get("spiritUid")
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "isLocked": False, "error": "USER_NOT_FOUND"}
    s = _find_spirit(u, uid)
    if s is None:
        return {"success": False, "isLocked": False, "error": "SPIRIT_NOT_FOUND"}
    s["isLocked"] = bool(body.get("locked"))
    save(db)
    return {"success": True, "isLocked": s["isLocked"], "error": None}


# Curva MEDIDA (8 level-ups oficiais A2): Pedras de Alma (item 36) CUMULATIVAS p/ atingir
# o nivel, a partir do nivel 1. Medido: L2=4,L3=5,L4=6,L5=8,L6=9,L7=11,L8=13,L11=18.
# L9,L10 INTERPOLADOS (13->18 em 3 passos); L12+ EXTRAPOLADOS (+2/nivel). Flag.
_SPIRIT_CUM = {1: 0, 2: 4, 3: 5, 4: 6, 5: 8, 6: 9, 7: 11, 8: 13, 9: 15, 10: 16, 11: 18}
_SPIRIT_MAX_MEASURED = 11


def _spirit_cum(level):
    level = int(level)
    if level in _SPIRIT_CUM:
        return _SPIRIT_CUM[level]
    if level < 1:
        return 0
    return _SPIRIT_CUM[_SPIRIT_MAX_MEASURED] + 2 * (level - _SPIRIT_MAX_MEASURED)   # extrapolado


def _spirit_level_for(cum_items):
    lvl = 1
    while _spirit_cum(lvl + 1) <= cum_items:
        lvl += 1
        if lvl > 200:
            break
    return lvl


@router.post("/api/spirits/level-up")
async def spirits_level_up(request: Request):
    """LevelUpSpiritResponse {success,newLevel,itemsConsumed,remainingItems}. Consome Pedra de
    Alma (item 36). Curva CUMULATIVA medida (L2-8,L11); L9,L10 interpolados, L12+ extrapolados."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "newLevel": 0, "itemsConsumed": 0, "remainingItems": 0,
                "error": "USER_NOT_FOUND"}
    s = _find_spirit(u, body.get("spiritUid"))
    if s is None:
        return {"success": False, "newLevel": 0, "itemsConsumed": 0, "remainingItems": 0,
                "error": "BIJUU_NOT_FOUND"}
    try:
        offered = int(body.get("itemQuantity") or 0)
    except (TypeError, ValueError):
        offered = 0
    have = bag_count(u, SOUL_STONE_ITEM)
    cur_level = int(s.get("nivel") or 1)
    if offered <= 0 or have <= 0:
        return {"success": False, "newLevel": cur_level, "itemsConsumed": 0,
                "remainingItems": have, "error": "INSUFFICIENT_ITEMS"}

    usable = min(offered, have)
    cur_cum = _spirit_cum(cur_level)
    new_level = _spirit_level_for(cur_cum + usable)
    if new_level <= cur_level:
        return {"success": False, "newLevel": cur_level, "itemsConsumed": 0,
                "remainingItems": have, "error": "NOT_ENOUGH_FOR_LEVEL"}

    consumed = _spirit_cum(new_level) - cur_cum
    bag_take(u, SOUL_STONE_ITEM, consumed)
    s["nivel"] = new_level
    s["exp"] = _spirit_cum(new_level)
    save(db)
    return {"success": True, "newLevel": new_level, "itemsConsumed": consumed,
            "remainingItems": bag_count(u, SOUL_STONE_ITEM), "error": None}


@router.post("/api/spirits/absorb")
async def spirits_absorb(request: Request):
    """Absorve o donor no receiver. O atk absorvido vem de catalog.absorbAtk (medido).
    NAO MEDIDO: custo/limite de absorcoes -> sem custo."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "absorbed": None, "receiverAbsorbed": [], "error": "USER_NOT_FOUND"}
    recv = _find_spirit(u, body.get("receiverUid"))
    donor = _find_spirit(u, body.get("donorUid"))
    if recv is None or donor is None or recv is donor:
        return {"success": False, "absorbed": None, "receiverAbsorbed": [], "error": "VALIDATION_ERROR"}
    # MEDIDO parte5: o receiver precisa estar no nivel maximo antes de absorver -> RECEIVER_NOT_MAX
    recv_cat = _catalog_by_id().get(str(recv["id"])) or {}
    recv_max = int(recv_cat.get("levelMax") or 0)
    if recv_max and int(recv.get("nivel") or 0) < recv_max:
        return {"success": False, "absorbed": None,
                "receiverAbsorbed": recv.get("absorbedSpirits", []), "error": "RECEIVER_NOT_MAX"}
    if donor.get("isLocked") or donor.get("isEquiped"):
        return {"success": False, "absorbed": None,
                "receiverAbsorbed": recv.get("absorbedSpirits", []), "error": "SPIRIT_LOCKED"}
    cat = _catalog_by_id().get(str(donor["id"])) or {}
    absorbed = {"catalogId": str(donor["id"]), "atk": int(cat.get("absorbAtk") or 0),
                "donorUid": donor["uid"], "at": now_iso()}
    recv.setdefault("absorbedSpirits", []).append(absorbed)
    u["spirits"] = [s for s in _user_spirits(u) if s["uid"] != donor["uid"]]
    save(db)
    return {"success": True, "absorbed": absorbed,
            "receiverAbsorbed": recv["absorbedSpirits"], "error": None}


@router.post("/api/spirits/war-scream/confirm")
async def spirits_war_scream_confirm(request: Request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "attributes": []}
    s = _find_spirit(u, body.get("spiritUid"))
    if s is None or not s.get("warScreamProposal"):
        return {"success": False, "attributes": []}
    s["warScream"] = list(s["warScreamProposal"])
    s["warScreamProposal"] = []
    save(db)
    return {"success": True, "attributes": s["warScream"]}


# War-scream MEDIDO (6 capturas generate): rola 1 atributo {type:0, value, amount} com
# amount = round(value*25/3) (13->108,17->142,15->125,2->17 batem). Custo por roll do dia:
# [0,30,50,70,90,120] CONFIRMADO (capturas ate roll 9). value: faixa exata NAO medida -> [1,20].
_WS_COST = [0, 30, 50, 70, 90, 120]


def _ws_cost(daily_rolls):
    i = max(0, min(int(daily_rolls), len(_WS_COST) - 1))
    return int(_WS_COST[i])


@router.post("/api/spirits/war-scream/generate")   # GenerateWarScreamResponse
async def spirits_war_scream_generate(request: Request):
    """MEDIDO: 1 atributo {type:0, value, amount=round(value*25/3)}; custo por roll do dia
    [0,30,50,...]; expectedCost tem que bater (senao PRICE_CHANGED)."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "isProposal": False, "attributes": [], "code": None,
                "error": "USER_NOT_FOUND", "goldSpent": 0, "newGoldBalance": None,
                "dailyRolls": None, "nextCost": None}
    s = _find_spirit(u, body.get("spiritUid"))
    if s is None:
        return {"success": False, "isProposal": False, "attributes": [], "code": None,
                "error": "BIJUU_NOT_FOUND", "goldSpent": 0, "newGoldBalance": int(u.get("gold") or 0),
                "dailyRolls": None, "nextCost": None}

    ws = u.setdefault("warScreamDaily", {"date": today_utc(), "rolls": {}})
    if ws.get("date") != today_utc():
        ws["date"] = today_utc()
        ws["rolls"] = {}
    uid = str(body.get("spiritUid"))
    rolls = int((ws["rolls"]).get(uid, 0))
    cost = _ws_cost(rolls)
    gold = int(u.get("gold") or 0)

    try:
        expected = int(body.get("expectedCost"))
    except (TypeError, ValueError):
        expected = None
    if expected is not None and expected != cost:
        return {"success": False, "code": "PRICE_CHANGED",
                "error": "O preço do grito mudou. Confira e tente de novo.",
                "nextCost": cost, "newGoldBalance": gold}
    if gold < cost:
        return {"success": False, "isProposal": False, "attributes": [], "code": "INSUFFICIENT_GOLD",
                "error": "INSUFFICIENT_GOLD", "goldSpent": 0, "newGoldBalance": gold,
                "dailyRolls": rolls, "nextCost": cost}

    value = random.randint(1, 20)                  # faixa exata nao medida
    amount = round(value * 25 / 3)                 # MEDIDO: 13->108,17->142,15->125,2->17
    attr = {"type": 0, "value": value, "amount": amount}
    u["gold"] = gold - cost
    ws["rolls"][uid] = rolls + 1
    s["warScreamProposal"] = [attr]
    save(db)
    return {"success": True, "isProposal": False, "attributes": [attr], "goldSpent": cost,
            "newGoldBalance": int(u["gold"]), "dailyRolls": rolls + 1,
            "nextCost": _ws_cost(rolls + 1), "error": None}


try:
    _SPIRIT_SEARCH = json.loads((DATA / "official" / "spirit_search.json").read_text(encoding="utf-8"))
except Exception:
    _SPIRIT_SEARCH = {}
try:
    _SPIRIT_SCROLLS = json.loads((DATA / "official" / "spirit_scrolls.json").read_text(encoding="utf-8"))
except Exception:
    _SPIRIT_SCROLLS = {}


def _weighted_pick(weights):
    """Escolhe uma chave por peso. weights: {id: peso}."""
    items = [(k, float(v)) for k, v in weights.items() if float(v) > 0]
    total = sum(w for _, w in items)
    if total <= 0:
        return random.choice(list(weights)) if weights else None
    r = random.uniform(0, total)
    acc = 0.0
    for k, w in items:
        acc += w
        if r <= acc:
            return k
    return items[-1][0]


@router.post("/api/spirits/search")   # SpiritSearchResponse (MEDIDO 130 capturas)
async def spirits_search(request: Request):
    """MEDIDO: custo 1000 silver por search; 1 item por draw dos 12 (37-48) por peso."""
    from main import load, save
    from common import bag_add
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    try:
        amount = int(body.get("amount") or 1)
    except (TypeError, ValueError):
        amount = 1
    amount = max(1, amount)

    unit_cost = int(_SPIRIT_SEARCH.get("cost") or 1000)
    pool = _SPIRIT_SEARCH.get("pool") or {}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "rewards": [], "totalCost": 0,
                "updatedResources": {"silver": 0}, "error": "USER_NOT_FOUND"}
    if not pool:
        return {"success": False, "rewards": [], "totalCost": 0,
                "updatedResources": {"silver": int(u.get("silver") or 0)},
                "error": "SEARCH_TABLE_NOT_MEASURED"}

    total_cost = unit_cost * amount
    silver = int(u.get("silver") or 0)
    if silver < total_cost:
        return {"success": False, "rewards": [], "totalCost": total_cost,
                "updatedResources": {"silver": silver}, "error": "INSUFFICIENT_SILVER"}

    u["silver"] = silver - total_cost
    rewards = []
    for _ in range(amount):
        iid = _weighted_pick(pool)
        bag_add(u, iid, 1)
        rewards.append({"itemId": iid, "quantity": 1, "weight": int(pool.get(iid) or 0)})
    save(db)
    return {"success": True, "rewards": rewards, "totalCost": total_cost,
            "updatedResources": {"silver": int(u["silver"])}, "error": None}


@router.post("/api/spirits/claim-scroll")   # ClaimScrollResponse (MEDIDO 15 capturas)
async def spirits_claim_scroll(request: Request):
    """MEDIDO: scrollPartIds = partes (itens 37-48); consome 1 de cada parte x amount e
    concede amount espiritos do pool do pergaminho. Pools medidos: [37,38]->8500/8501/8502;
    [39,40,41,42]->8503/8504/8505. Conjunto de partes desconhecido -> pool uniao (flag)."""
    from main import load, save
    from common import bag_count, bag_take
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}

    db = load()
    u = find_user_loose(db, request)
    if not u:
        return {"success": False, "claimed": [], "error": "USER_NOT_FOUND"}

    parts = body.get("scrollPartIds") or []
    parts = [str(p) for p in parts] if isinstance(parts, list) else []
    try:
        amount = int(body.get("amount") or 1)
    except (TypeError, ValueError):
        amount = 1
    amount = max(1, min(amount, 10))
    if not parts:
        return {"success": False, "claimed": [], "error": "VALIDATION_ERROR"}

    recipes = _SPIRIT_SCROLLS.get("recipes") or {}
    key = ",".join(parts)
    pool = recipes.get(key)
    if pool is None:
        key_sorted = ",".join(sorted(parts, key=lambda x: int(x) if x.isdigit() else x))
        pool = recipes.get(key_sorted)
    if pool is None:
        # conjunto de partes nao capturado -> uniao dos pools medidos (flag)
        pool = {}
        for p in recipes.values():
            for sid, w in p.items():
                pool[sid] = pool.get(sid, 0) + w
    if not pool:
        return {"success": False, "claimed": [], "error": "SCROLL_TABLE_NOT_MEASURED"}

    # consome 1 de cada parte x amount (MISSING_SCROLL_PART se faltar)
    for p in parts:
        if bag_count(u, p) < amount:
            return {"success": False, "claimed": [], "error": "MISSING_SCROLL_PART"}
    for p in parts:
        bag_take(u, p, amount)

    spirits = _user_spirits(u)
    claimed = []
    for _ in range(amount):
        sid = _weighted_pick(pool)
        entry = _new_entry(sid)
        spirits.append(entry)
        claimed.append({"spiritId": sid, "spiritUid": entry["uid"]})
    save(db)
    return {"success": True, "claimed": claimed, "error": None}


# ---- decompose-batch (FORMULA MEDIDA no binario) -------------------------------
# DecomporSpiritRewardCalculator.CalcularQuantidade @0x2687558 (kuna):
#   qty = floor(max(nivel-1, 0) / 5) + bonus
#   bonus = [star==3 -> 4, star==4 -> 6, star==5 -> 9] (tabela @0xf06718), senao 1.
#   (star = catalog baseStar do espirito; user spirit nao guarda estrela)
DEITY_ENERGY_ITEM = "80"     # Energia (bag_items_catalog type=energy)
_STAR_BONUS = {3: 4, 4: 6, 5: 9}


def spirit_decompose_quantity(level, base_star):
    lvl = int(level or 1)
    bonus = _STAR_BONUS.get(int(base_star or 0), 1)
    return max(lvl - 1, 0) // 5 + bonus


def _decompose_fail(err, code=None, ids=None):
    return {"success": False, "removedCount": 0, "rewards": [], "updatedResources": {},
            "decomposedIds": [], "goneIds": [], "removedEquipmentIds": [], "partial": False,
            "error": err, "code": code, "details": ids or []}


@router.post("/api/spirits/decompose-batch")
async def spirits_decompose_batch(request: Request):
    """DecomposeBatchResponse. Consome espiritos desbloqueados e nao equipados e credita
    Energia (item 80) pela formula medida. Bloqueado/equipado -> recusa (strings do
    cliente: 'Ha itens bloqueados/equipados na selecao...')."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    raw_ids = body.get("ids")
    if isinstance(raw_ids, str):
        raw_ids = [raw_ids]
    ids = [str(x) for x in (raw_ids or []) if x is not None and str(x)]
    if not ids:
        return _decompose_fail("VALIDATION_ERROR")
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return _decompose_fail("USER_NOT_FOUND")
    spirits = _user_spirits(u)
    by_uid = {s.get("uid"): s for s in spirits}
    cat = _catalog_by_id()
    picked = []
    for sid in ids:
        s = by_uid.get(sid)
        if s is None:
            return _decompose_fail("SPIRIT_NOT_FOUND", ids=[sid])
        if s.get("isLocked"):
            return _decompose_fail("SPIRIT_LOCKED", ids=[sid])
        if s.get("isEquiped"):
            return _decompose_fail("SPIRIT_EQUIPPED", ids=[sid])
        picked.append(s)
    total = 0
    breakdown = []
    for s in picked:
        c = cat.get(str(s.get("id"))) or {}
        qty = spirit_decompose_quantity(s.get("nivel", 1), c.get("baseStar"))
        total += qty
        breakdown.append({"uid": s["uid"], "id": s["id"], "baseStar": c.get("baseStar"),
                          "nivel": int(s.get("nivel") or 1), "energy": qty})
    picked_uids = {s["uid"] for s in picked}
    u["spirits"] = [s for s in spirits if s.get("uid") not in picked_uids]
    if total > 0:
        bag_add(u, DEITY_ENERGY_ITEM, total)
    save(db)
    return {"success": True, "removedCount": len(picked),
            "rewards": [{"type": "ItemData", "id": DEITY_ENERGY_ITEM,
                         "itemId": DEITY_ENERGY_ITEM, "amount": total}],
            "updatedResources": {"energy": int(u.get("energy") or 0)},
            "decomposedIds": list(picked_uids), "goneIds": list(picked_uids),
            "removedEquipmentIds": [], "partial": False, "error": None, "code": None,
            "details": breakdown}
