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
from common import find_user_loose, now_iso, bag_count, bag_take, bag_add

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


@router.post("/api/spirits/level-up")
async def spirits_level_up(request: Request):
    """LevelUpSpiritResponse {success,newLevel,itemsConsumed,remainingItems}.
    Item de exp conhecido: 36 Pedra de Alma (500 Exp cada, medido no catalogo).
    Curva de exp por nivel NAO MEDIDA -> erro explicito, sem inventar nivel."""
    from main import load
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
                "error": "SPIRIT_NOT_FOUND"}
    return {"success": False, "newLevel": int(s.get("nivel") or 1), "itemsConsumed": 0,
            "remainingItems": bag_count(u, SOUL_STONE_ITEM),
            "error": "LEVEL_CURVE_NOT_MEASURED"}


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


def _not_measured_generate():
    return {"success": False, "isProposal": False, "attributes": [], "code": None,
            "error": "WAR_SCREAM_GEN_NOT_MEASURED", "goldSpent": 0, "newGoldBalance": None,
            "dailyRolls": None, "nextCost": None}


@router.post("/api/spirits/war-scream/generate")
async def spirits_war_scream_generate():
    return _not_measured_generate()


@router.post("/api/spirits/search")
async def spirits_search(request: Request):
    return {"success": False, "rewards": [], "totalCost": 0,
            "updatedResources": {"silver": 0}, "error": "SEARCH_TABLE_NOT_MEASURED"}


@router.post("/api/spirits/claim-scroll")
async def spirits_claim_scroll(request: Request):
    # ClaimScrollRequest {scrollPartIds:string[], amount:int} ->
    # ClaimScrollResponse {success, claimed:[{spiritId, spiritUid}], error}.
    #
    # A tabela OFICIAL de drop (qual pergaminho -> qual pool -> taxa) NAO FOI MEDIDA.
    # Conta normal: continua recusando com SCROLL_TABLE_NOT_MEASURED (nao inventamos taxas).
    # Conta de TESTE (u["debugUnlockAll"]): pool de teste EXPLICITO sobre os ids REAIS do
    # catalogo (8500-8509), uniforme — NAO sao as taxas oficiais. So pra destravar o teste.
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}

    db = load()
    u = find_user_loose(db, request)
    if not u:
        return {"success": False, "claimed": [], "error": "USER_NOT_FOUND"}
    if not u.get("debugUnlockAll"):
        return {"success": False, "claimed": [], "error": "SCROLL_TABLE_NOT_MEASURED"}

    catalog_ids = [str(c["id"]) for c in _load_catalog() if c.get("id") is not None]
    if not catalog_ids:
        return {"success": False, "claimed": [], "error": "SPIRIT_CATALOG_EMPTY"}

    try:
        amount = int(body.get("amount") or 1)
    except (TypeError, ValueError):
        amount = 1
    amount = max(1, min(amount, 10))   # Pesquisar=1, Pesquisar 10x=10

    spirits = _user_spirits(u)
    claimed = []
    for _ in range(amount):
        sid = random.choice(catalog_ids)   # TEST_POOL_NOT_OFFICIAL_RATES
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
