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

# ---- regras MEDIDAS do binario (nrl_r2 libil2cpp.so) + validadas por captura ----
_UNLOCK_SLOT_ITEM = "25"       # desbloquear slot de runa custa 1x item 25 (Picareta de Diamante)
_UNLOCK_SLOT_QTY = 1

# Curva de exp do equipamento: ExpSystem<>.GetExpForLevelUlong @0x4005314.
# ExpForLevel(k) = round( 300 * 1.028^(k-1) * M(k) ), round = floor(x+0.5)
#   M(k) = 1.0                      se k < 100
#        = 1.05 + (k-100)*(0.3/29)  se 100 <= k < 130
#        = 1.05 + (k-130)*(1/60)    se k >= 130
# TotalExp(nivel) = soma de ExpForLevel(1..nivel-1).  Validado: L20=7392, L30=13150, L40=20740.
_EXP_BASE, _EXP_MULT, _EXP_ADD = 1.028, 300.0, 1.05
_EXP_R100, _EXP_R130 = 0.3 / 29.0, 1.0 / 60.0

# StarUtils.itemStars (.cctor @0x268b180): silver do upgrade por tier ATUAL. Medido do binario;
# tiers "3"=7000 e "3+1"=10000 confirmados por captura ao vivo.
_UPGRADE_STAR_SILVER = {
    "2": 1000, "2+1": 3000, "3": 7000, "3+1": 10000,
    "4": 15000, "4+1": 17000, "4+2": 20000,
    "5": 25000, "5+1": 30000, "5+2": 35000, "5+3": 50000,
}
# nivel maximo do equipamento por tier (itemStars.maxLevel)
_EQUIP_MAXLEVEL = {
    "2": 10, "2+1": 20, "3": 30, "3+1": 40, "4": 60, "4+1": 70, "4+2": 80,
    "5": 100, "5+1": 110, "5+2": 120, "5+3": 130, "6": 160,
}
# StarUtils.characterStars (.cctor @0x268b180): powerBonus e silver p/ evolucao de PERSONAGEM.
# Validado: 5* Tobirama -> powerBonus 1.25, silverPriceForNextEvolution 15000.
_CHAR_STARS = {
    "2": (1.0, 1000), "2+1": (1.03, 2000), "3": (1.04, 3000), "3+1": (1.05, 4000),
    "4": (1.1, 5000), "4+1": (1.15, 7000), "4+2": (1.2, 10000),
    "5": (1.25, 15000), "5+1": (1.3, 20000), "5+2": (1.35, 25000), "5+3": (1.4, 30000),
    "6": (1.5, None),
}

_ATTR_KEYS = ["attack", "defense", "hp", "speed", "armor", "armorBreak",
              "criticalChance", "criticalMultiplier", "evasion", "precision", "durability", "cured"]


def _equip_exp_for_level(k):
    """Exp para avancar do nivel k ao k+1 (ExpForLevel do binario)."""
    if k < 100:
        m = 1.0
    elif k < 130:
        m = _EXP_ADD + (k - 100) * _EXP_R100
    else:
        m = _EXP_ADD + (k - 130) * _EXP_R130
    import math
    return int(math.floor(_EXP_MULT * (_EXP_BASE ** (k - 1)) * m + 0.5))


def _equip_total_exp_for_level(level):
    """Exp cumulativo necessario para ESTAR no nivel (= soma de ExpForLevel(1..level-1))."""
    return sum(_equip_exp_for_level(k) for k in range(1, level))


def _equipment_level_for_exp(total_exp, max_level=160):
    """Nivel a partir do exp cumulativo, com teto max_level. Formula exata do binario."""
    lvl, acc = 1, 0
    while lvl < max_level:
        nxt = _equip_exp_for_level(lvl)
        if acc + nxt > total_exp:
            break
        acc += nxt
        lvl += 1
    return lvl


def _char_state(user, ch):
    """CharacterStateResponse — estrutura MEDIDA (capturas equip). base vem de final_stats,
    equipment = soma dos equipamentos equipados. suit/affinity/progression: estrutura
    presente, valores do dado do personagem quando houver (nao inventados)."""
    if ch is None:
        return None
    import characters as cl
    e = cl.find_entry(ch["id"]) or {"name": str(ch.get("id"))}
    star = cl.char_star(ch, e)
    level = int(ch.get("level") or 1)
    base = cl.final_stats(e, star, level)
    eq_attr = {k: 0 for k in _ATTR_KEYS}
    for euid in (ch.get("equip") or {}).values():
        inst = _find_equip(user, euid)
        if inst:
            at = _attributes(_EQCAT.get(str(inst.get("id"))), inst.get("star"))
            for k in _ATTR_KEYS:
                eq_attr[k] = (eq_attr[k] or 0) + (at.get(k) or 0)
    try:
        star_val = int(float(star))
    except Exception:
        star_val = 0
    tier = _tier_key(star)                       # ex.: 5.0->"5", 3.1->"3+1"
    pb, next_silver = _CHAR_STARS.get(tier, (None, None))
    return {
        "uid": ch.get("uid"), "id": str(ch.get("id")), "name": e.get("name", str(ch.get("id"))),
        "level": level, "totalExp": int(ch.get("exp") or 0),
        "expCurrentLevel": int(ch.get("exp") or 0), "expToNextLevel": cl._char_exp_to_next(level),
        "maxLevelForStar": _EQUIP_MAXLEVEL.get(tier, 100),
        "stars": {"value": star_val, "visual": str(star_val), "powerBonus": pb,
                  "silverPriceForNextEvolution": next_silver},
        "team": {"equipedSlot": ch.get("slot") if ch.get("slot") is not None else -1},
        "flags": {"isLocked": bool(ch.get("locked")), "isReadyToEvolve": False},
        "skillLevels": ch.get("skillLevels") or {},
        "attributes": {"base": base, "equipment": eq_attr,
                       "suit": {"tier": 0, "lines": e.get("suitBonus", []) or [], "attack": 0, "defense": 0, "hp": 0},
                       "affinity": {"points": int(ch.get("affinityPoints") or 0), "tier": 0,
                                    "nextMilestone": 150, "lines": []}},
    }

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
            "character": _char_state(u, _char_by_uid(u, body.get("characterUid")))}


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
            "character": _char_state(u, _char_by_uid(u, body.get("characterUid")))}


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
        # MEDIDO: desbloquear um slot consome 1x item 25 (Picareta de Diamante).
        if int(u.get("bag", {}).get(_UNLOCK_SLOT_ITEM, 0)) < _UNLOCK_SLOT_QTY:
            return _fail("MISSING_ITEMS", "picareta de diamante insuficiente")
        _bag_take(u, _UNLOCK_SLOT_ITEM, _UNLOCK_SLOT_QTY)
        unlocked.append(slot)
        unlocked.sort()
    save(db)
    return {"success": True, "characterUid": body.get("characterUid"),
            "equipmentUid": euid, "slot": slot,
            "unlockedRuneSlots": list(unlocked),
            "character": _char_state(u, _char_by_uid(u, body.get("characterUid"))),
            "code": None, "error": None}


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
            "character": _char_state(u, _char_by_uid(u, body.get("characterUid"))),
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
            "character": _char_state(u, _char_by_uid(u, body.get("characterUid"))),
            "code": None, "error": None}


# ---------- xp do equipamento ----------
# Request MEDIDO (captura equip): campo = "amount" (nao "amountExp"). Custo MEDIDO: 1 silver
# por 1 exp (silverConsumed == amount). Response AddEquipmentExpResponse
# {success, level, exp, silverConsumed, leveledUp, ownerUID, character}; "exp" = progresso
# dentro do nivel (0 quando cai exatamente no limite). Curva de nivel: PARCIAL (_EQUIP_LEVEL_EXP).
@router.post("/users/me/equipments/{uid}/xp")
async def equipment_xp(uid: str, request: Request):
    from main import load, save, find_user
    body = await request.json()
    db = load(); u = find_user(db, request)
    if u is None:
        return {"success": False, "level": 0, "exp": 0, "silverConsumed": 0,
                "leveledUp": False, "ownerUID": None, "character": None}
    inst = _find_equip(u, uid)
    if inst is None:
        return {"success": False, "level": 0, "exp": 0, "silverConsumed": 0,
                "leveledUp": False, "ownerUID": None, "character": None}
    amount = int(body.get("amount") or body.get("amountExp") or 0)   # campo medido = "amount"
    if amount < 0:
        amount = 0
    if int(u.get("silver") or 0) < amount:                          # MEDIDO: 1 silver por exp
        return {"success": False, "level": int(inst.get("level") or 1),
                "exp": int(inst.get("exp") or 0), "silverConsumed": 0, "leveledUp": False,
                "ownerUID": inst.get("ownerUID"), "character": None}
    maxlvl = _EQUIP_MAXLEVEL.get(_tier_key(inst.get("star") or 2), 160)
    old_level = _equipment_level_for_exp(int(inst.get("exp") or 0), maxlvl)
    inst["exp"] = int(inst.get("exp") or 0) + amount
    u["silver"] = int(u.get("silver") or 0) - amount
    new_level = _equipment_level_for_exp(int(inst["exp"]), maxlvl)
    inst["level"] = new_level
    # progresso dentro do nivel = exp total - exp cumulativo ate o nivel (0 no limite exato)
    exp_in_level = int(inst["exp"]) - _equip_total_exp_for_level(new_level)
    if exp_in_level < 0:
        exp_in_level = 0
    cuid = None
    for c in u.get("characters", []) or []:
        if str(inst.get("ownerUID")) == str(c.get("uid")):
            cuid = c.get("uid"); break
    save(db)
    return {"success": True, "level": new_level, "exp": exp_in_level,
            "silverConsumed": amount, "leveledUp": new_level > old_level, "ownerUID": inst.get("ownerUID"),
            "character": _char_state(u, _char_by_uid(u, cuid))}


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
    # MEDIDO: o upgrade consome o `requires` do tier ATUAL e sobe para o proximo tier da lista.
    idx = next((i for i, up in enumerate(ups) if str(up.get("star")) == cur), None)
    if idx is None or idx + 1 >= len(ups):
        return _fail("MAX_STAR", "estrela maxima")
    reqs = (ups[idx].get("requires") or [])   # <- tier atual, nao o proximo
    new_star = str(ups[idx + 1].get("star"))
    for r in reqs:                            # valida itens
        if int(u.get("bag", {}).get(str(r.get("itemId")), 0)) < int(r.get("amount") or 0):
            return _fail("MISSING_ITEMS", "itens insuficientes")
    # silver: tabela itemStars medida do binario (tier ATUAL -> custo p/ evoluir).
    silver_cost = int(_UPGRADE_STAR_SILVER.get(cur, 0))
    if int(u.get("silver") or 0) < silver_cost:
        return _fail("INSUFFICIENT_SILVER", "silver insuficiente")
    consumed = []
    for r in reqs:
        _bag_take(u, str(r.get("itemId")), int(r.get("amount") or 0))
        consumed.append({"itemId": str(r.get("itemId")), "quantity": int(r.get("amount") or 0)})
    u["silver"] = int(u.get("silver") or 0) - silver_cost
    inst["star"] = new_star
    cuid = None
    for c in u.get("characters", []) or []:
        if str(inst.get("ownerUID")) == str(c.get("uid")):
            cuid = c.get("uid"); break
    save(db)
    return {"success": True, "newStar": new_star, "ownerUID": inst.get("ownerUID"),
            "message": "Equipment star upgraded successfully", "consumed": consumed,
            "silverSpent": silver_cost, "currentSilver": int(u.get("silver") or 0),
            "character": _char_state(u, _char_by_uid(u, cuid)),
            "equipment": _equip_dto(inst), "oldStar": cur, "error": None}
