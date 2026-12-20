"""equipments/* — runas (equip/unequip/unlock-slot/auto/all) e equipamento (xp/upgrade-star).

ENDPOINTS (MEDIDOS por disasm do build nrl_r2, EquipmentApi):
  GET  users/me/equipments/{uid}        -> UserEquipmentResponse {success, equipment{...}}
  POST equipments/runes/equip           body {characterUid,equipmentUid,runeId,slot,txnId}
  POST equipments/runes/unequip         body {characterUid,equipmentUid,runeId?,slot}
  POST equipments/runes/unlock-slot     body {characterUid,equipmentUid,slot}
  POST equipments/runes/auto-equip      body {characterUid}  -> BulkRuneResponse
  POST equipments/runes/unequip-all     body {characterUid}  -> BulkRuneResponse
  POST users/me/equipments/{uid}/xp           body {items:[{itemId,amount}]}
  POST users/me/equipments/{uid}/upgrade-star body {}

SHAPES: UserEquipmentResponse/attributes MEDIDOS (capturas conta2_equipment_detalhe_*).
  Rune equipada (EquipmentRuneResponse): {slot, runeId, name, attribute, amount} — attribute/
  amount vem do item de runa (bag_items_catalog, isRune=true, attributeType+amount).
NAO MEDIDO: o objeto `character` (CharacterStateResponse) das respostas de equip/unequip nao
  foi capturado; devolvo um minimo estruturalmente valido (o cliente pode re-buscar team/all).
"""
import json
import uuid
from pathlib import Path
from fastapi import APIRouter, Request

router = APIRouter(prefix="/api")
BASE = Path(__file__).parent


def _load(p):
    d = json.load(open(BASE / "data" / "official" / p, encoding="utf-8"))
    return d if isinstance(d, list) else d.get("items", d.get("data", []))


_EQCAT = {str(e["id"]): e for e in _load("equipments_catalog.json")}
_BAG = {str(i["id"]): i for i in _load("bag_items_catalog.json")}
_RUNES = {k: v for k, v in _BAG.items() if v.get("isRune")}

# stats do catalogo -> campos de EquipmentAttributesResponse (MEDIDO na captura id4)
_STAT_MAP = [("attack", "attackBonus"), ("hp", "hpBonus"), ("defense", "defenseBonus"),
             ("precision", "precision"), ("criticalChance", "critical"),
             ("durability", "durability"), ("evasion", "evasion"),
             ("armorBreak", "armorBreakBonus"), ("armor", "armorBonus"),
             ("speed", "speedBonus"), ("criticalMultiplier", "criticalMultiplier"),
             ("cured", "curedBonus")]


# ---------- helpers ----------
def _equips(user):
    return user.setdefault("equipments", [])


def _find_equip(user, uid):
    for e in _equips(user):
        if str(e.get("uid")) == str(uid):
            return e
    return None


def _char_by_uid(user, uid):
    for c in user.get("characters", []) or []:
        if str(c.get("uid")) == str(uid):
            return c
    return None


def _bag_add(user, item_id, qty=1):
    bag = user.setdefault("bag", {})
    bag[str(item_id)] = int(bag.get(str(item_id), 0)) + int(qty)


def _bag_take(user, item_id, qty=1):
    bag = user.setdefault("bag", {})
    have = int(bag.get(str(item_id), 0))
    if have < qty:
        return False
    bag[str(item_id)] = have - qty
    return True


def _rune_entry(slot, rune_id):
    r = _RUNES.get(str(rune_id)) or {}
    return {"slot": slot, "runeId": str(rune_id), "name": r.get("name"),
            "attribute": r.get("attributeType"), "amount": r.get("amount")}


def _attributes(cat, star):
    stats = (cat or {}).get("stats") or {}
    return {resp: stats.get(src, 0) for resp, src in _STAT_MAP}


def _equip_dto(inst):
    cat = _EQCAT.get(str(inst.get("id"))) or {}
    runes = [_rune_entry(r["slot"], r["runeId"]) for r in inst.get("runes", []) or []]
    return {"uid": inst.get("uid"), "id": str(inst.get("id")), "name": cat.get("name"),
            "type": cat.get("type"), "level": int(inst.get("level") or 1),
            "exp": int(inst.get("exp") or 0), "star": str(inst.get("star") or cat.get("baseStar") or 2),
            "ownerUID": inst.get("ownerUID") or "", "attributes": _attributes(cat, inst.get("star")),
            "runes": runes, "unlockedRuneSlots": list(inst.get("unlockedRuneSlots", []) or [])}


def _char_state_min(ch):
    """CharacterStateResponse minimo (NAO medido). Campos documentados preenchidos;
    sub-objetos presentes p/ nao quebrar o cliente. Pra estado completo, o cliente
    re-busca characters/team/all."""
    if ch is None:
        return None
    return {"uid": ch.get("uid"), "id": str(ch.get("id")), "name": "",
            "level": int(ch.get("level") or 1), "totalExp": int(ch.get("exp") or 0),
            "expCurrentLevel": int(ch.get("exp") or 0), "expToNextLevel": 0,
            "maxLevelForStar": 0, "stars": None, "team": None, "flags": None,
            "attributes": None, "progression": None, "equipment": [], "pet": None}


def _fail(code, err):
    return {"success": False, "code": code, "error": err}


# ---------- GET equipamento ----------
@router.get("/users/me/equipments/{uid}")
def get_equipment(uid: str, request: Request):
    from main import load, find_user
    u = find_user(load(), request)
    if u is None:
        return {"success": False, "equipment": None, "error": "USER_NOT_FOUND"}
    inst = _find_equip(u, uid)
    if inst is None:
        return {"success": False, "equipment": None, "error": "EQUIPMENT_NOT_FOUND"}
    return {"success": True, "equipment": _equip_dto(inst)}


# ---------- equipar runa ----------
@router.post("/equipments/runes/equip")
async def equip_rune(request: Request):
    from main import load, save, find_user
    body = await request.json()
    db = load(); u = find_user(db, request)
    if u is None:
        return _fail("USER_NOT_FOUND", "usuario nao encontrado")
    euid = str(body.get("equipmentUid") or "")
    rune_id = str(body.get("runeId") or "")
    slot = int(body.get("slot") or 0)
    inst = _find_equip(u, euid)
    if inst is None:
        return _fail("EQUIPMENT_NOT_FOUND", "equipamento nao encontrado")
    if rune_id not in _RUNES:
        return _fail("INVALID_RUNE", "runa invalida")
    if slot not in (inst.get("unlockedRuneSlots") or []):
        return _fail("SLOT_LOCKED", "slot nao desbloqueado")
    if not _bag_take(u, rune_id, 1):
        return _fail("RUNE_NOT_OWNED", "runa nao esta na bolsa")
    runes = inst.setdefault("runes", [])
    old = next((r for r in runes if int(r["slot"]) == slot), None)
    if old is not None:                      # devolve a runa antiga do slot
        _bag_add(u, old["runeId"], 1)
        runes.remove(old)
    runes.append({"slot": slot, "runeId": rune_id})
    save(db)
    return {"success": True, "characterUid": body.get("characterUid"),
            "equipmentUid": euid, "runeId": rune_id, "slot": slot,
            "character": _char_state_min(_char_by_uid(u, body.get("characterUid")))}


# ---------- desequipar runa ----------
@router.post("/equipments/runes/unequip")
async def unequip_rune(request: Request):
    from main import load, save, find_user
    body = await request.json()
    db = load(); u = find_user(db, request)
    if u is None:
        return _fail("USER_NOT_FOUND", "usuario nao encontrado")
    euid = str(body.get("equipmentUid") or "")
    slot = int(body.get("slot") or 0)
    inst = _find_equip(u, euid)
    if inst is None:
        return _fail("EQUIPMENT_NOT_FOUND", "equipamento nao encontrado")
    runes = inst.setdefault("runes", [])
    r = next((x for x in runes if int(x["slot"]) == slot), None)
    if r is None:
        return _fail("SLOT_EMPTY", "slot vazio")
    runes.remove(r)
    _bag_add(u, r["runeId"], 1)               # runa volta pra bolsa
    save(db)
    return {"success": True, "characterUid": body.get("characterUid"),
            "equipmentUid": euid, "runeId": r["runeId"], "slot": slot,
            "character": _char_state_min(_char_by_uid(u, body.get("characterUid")))}


# ---------- desbloquear slot de runa ----------
@router.post("/equipments/runes/unlock-slot")
async def unlock_slot(request: Request):
    from main import load, save, find_user
    body = await request.json()
    db = load(); u = find_user(db, request)
    if u is None:
        return _fail("USER_NOT_FOUND", "usuario nao encontrado")
    euid = str(body.get("equipmentUid") or "")
    slot = int(body.get("slot") or 0)
    inst = _find_equip(u, euid)
    if inst is None:
        return _fail("EQUIPMENT_NOT_FOUND", "equipamento nao encontrado")
    unlocked = inst.setdefault("unlockedRuneSlots", [])
    if slot not in unlocked:
        unlocked.append(slot)
        unlocked.sort()
    save(db)
    return {"success": True, "characterUid": body.get("characterUid"),
            "equipmentUid": euid, "slot": slot,
            "unlockedRuneSlots": list(unlocked), "code": None, "error": None}


# ---------- auto-equip / unequip-all (BulkRuneResponse) ----------
def _bulk_response(u, euid, inst):
    runes = [{"slot": int(r["slot"]), "runeId": str(r["runeId"])} for r in inst.get("runes", []) or []]
    return runes


@router.post("/equipments/runes/auto-equip")
async def auto_equip(request: Request):
    from main import load, save, find_user
    body = await request.json()
    db = load(); u = find_user(db, request)
    if u is None:
        return {"success": False, "characterUid": None, "equipmentUid": None,
                "runes": None, "changes": None, "character": None,
                "code": "USER_NOT_FOUND", "error": "usuario nao encontrado"}
    euid = str(body.get("equipmentUid") or "")
    inst = _find_equip(u, euid)
    if inst is None:
        return {"success": False, "characterUid": body.get("characterUid"), "equipmentUid": euid,
                "runes": None, "changes": None, "character": None,
                "code": "EQUIPMENT_NOT_FOUND", "error": "equipamento nao encontrado"}
    # o CLIENTE manda a lista de runas (AutoEquipRunesRequest.runeIds); eu encaixo cada
    # uma no proximo slot desbloqueado livre e consumo da bolsa.
    rune_ids = [str(x) for x in (body.get("runeIds") or [])]
    runes = inst.setdefault("runes", [])
    unlocked = sorted(inst.get("unlockedRuneSlots", []) or [])
    occupied = {int(r["slot"]) for r in runes}
    changes = []
    for rid in rune_ids:
        if rid not in _RUNES:
            continue
        slot = next((s for s in unlocked if s not in occupied), None)
        if slot is None:
            break
        if not _bag_take(u, rid, 1):
            continue
        runes.append({"slot": slot, "runeId": rid})
        occupied.add(slot)
        changes.append({"runeId": rid, "delta": -1})
    save(db)
    return {"success": True, "characterUid": body.get("characterUid"), "equipmentUid": euid,
            "runes": _bulk_response(u, euid, inst), "changes": changes,
            "character": _char_state_min(_char_by_uid(u, body.get("characterUid"))),
            "code": None, "error": None}


@router.post("/equipments/runes/unequip-all")
async def unequip_all(request: Request):
    from main import load, save, find_user
    body = await request.json()
    db = load(); u = find_user(db, request)
    if u is None:
        return {"success": False, "characterUid": None, "equipmentUid": None,
                "runes": None, "changes": None, "character": None,
                "code": "USER_NOT_FOUND", "error": "usuario nao encontrado"}
    euid = str(body.get("equipmentUid") or "")
    inst = _find_equip(u, euid)   # UnequipAllRunesRequest = {characterUid, equipmentUid, txnId}
    if inst is None:
        return {"success": False, "characterUid": body.get("characterUid"), "equipmentUid": euid,
                "runes": None, "changes": None, "character": None,
                "code": "EQUIPMENT_NOT_FOUND", "error": "equipamento nao encontrado"}
    changes = []
    for r in inst.get("runes", []) or []:
        _bag_add(u, r["runeId"], 1)
        changes.append({"runeId": r["runeId"], "delta": 1})
    inst["runes"] = []
    save(db)
    return {"success": True, "characterUid": body.get("characterUid"), "equipmentUid": euid,
            "runes": [], "changes": changes,
            "character": _char_state_min(_char_by_uid(u, body.get("characterUid"))),
            "code": None, "error": None}


# ---------- xp do equipamento ----------
# Request MEDIDO (route_map): {amountExp:int, equipmentId}. Response AddEquipmentExpResponse
# {success, level, exp, silverConsumed, leveledUp, message, character}.
# NAO MEDIDO: a curva de nivel do equipamento e o custo de silver por exp -> nao cobro
# silver nem subo nivel por conta propria (precisa de captura do /xp real).
@router.post("/users/me/equipments/{uid}/xp")
async def equipment_xp(uid: str, request: Request):
    from main import load, save, find_user
    body = await request.json()
    db = load(); u = find_user(db, request)
    if u is None:
        return {"success": False, "level": 0, "exp": 0, "silverConsumed": 0,
                "leveledUp": False, "message": "USER_NOT_FOUND", "character": None}
    inst = _find_equip(u, uid)
    if inst is None:
        return {"success": False, "level": 0, "exp": 0, "silverConsumed": 0,
                "leveledUp": False, "message": "EQUIPMENT_NOT_FOUND", "character": None}
    amount = int(body.get("amountExp") or 0)
    inst["exp"] = int(inst.get("exp") or 0) + amount
    cuid = None
    for c in u.get("characters", []) or []:
        if str(inst.get("ownerUID")) == str(c.get("uid")):
            cuid = c.get("uid"); break
    save(db)
    return {"success": True, "level": int(inst.get("level") or 1), "exp": int(inst.get("exp") or 0),
            "silverConsumed": 0, "leveledUp": False, "message": None,
            "character": _char_state_min(_char_by_uid(u, cuid))}


# ---------- upgrade de estrela do equipamento ----------
def _tier_key(star):
    s = str(star)
    try:
        f = float(s)
        base = int(f)
        sub = round(f - base, 1)
        return f"{base}+1" if abs(sub - 0.1) < 0.01 else str(base)
    except Exception:
        return s


@router.post("/users/me/equipments/{uid}/upgrade-star")
async def upgrade_star(uid: str, request: Request):
    from main import load, save, find_user
    db = load(); u = find_user(db, request)
    if u is None:
        return _fail("USER_NOT_FOUND", "usuario nao encontrado")
    inst = _find_equip(u, uid)
    if inst is None:
        return _fail("EQUIPMENT_NOT_FOUND", "equipamento nao encontrado")
    cat = _EQCAT.get(str(inst.get("id"))) or {}
    cur = _tier_key(inst.get("star") or cat.get("baseStar") or 2)
    ups = cat.get("upgrades") or []
    # proximo tier = o upgrade cujo requisito ainda nao foi aplicado (star atual -> proximo)
    idx = next((i for i, up in enumerate(ups) if str(up.get("star")) == cur), None)
    if idx is None or idx + 1 >= len(ups):
        return _fail("MAX_STAR", "estrela maxima")
    nxt = ups[idx + 1]
    reqs = nxt.get("requires") or []
    for r in reqs:                            # valida itens
        if int(u.get("bag", {}).get(str(r.get("itemId")), 0)) < int(r.get("amount") or 0):
            return _fail("MISSING_ITEMS", "itens insuficientes")
    for r in reqs:
        _bag_take(u, str(r.get("itemId")), int(r.get("amount") or 0))
    inst["star"] = str(nxt.get("star"))
    save(db)
    return {"success": True, "equipment": _equip_dto(inst),
            "oldStar": cur, "newStar": str(nxt.get("star")), "error": None}
