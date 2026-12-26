"""PetApi (3.3.2, shapes medidos no metadata):
  GET  /api/pets                         -> List<PetCatalogEntry> (static_official: pets_catalogo_completo)
  GET  /api/pets/user                    -> GetUserPetsResponse {success, pets:[UserPetResponse], error}
  POST /api/pets/user                    body {petID} -> SavePetResponse (cria a instancia do pet)
  POST /api/pets/user/equip              body {petUID, characterId} -> EquipPetResponse
  POST /api/pets/user/unequip            body {petUID} -> UnequipPetResponse
  GET  /api/pets/user/characters/{cid}   -> GetEquippedPetResponse {success, petUID, error}
  POST /api/pets/user/lock               body {petUID, locked} -> PetLockResponse
  POST /api/pets/user/nickname           body {petUID, nickname} -> SetPetNicknameResponse
  POST /api/pets/user/enchant            body {petUID, quantidade} -> EnchantPetResponse
  POST /api/pets/user/inherit            body {donorPetUID, receiverPetUID} -> InheritPetResponse
  POST /api/pets/speed-upgrade           body {petId, itemId, quantidade} -> UpgradePetSpeedResponse
  POST /api/pets/promote                 body {petUID} -> PromotePetResponse
  POST /api/pets/decompose-batch         body {ids} -> DecomposeBatchResponse
  POST /api/pets/consume-boss-token      -> ConsumeBossTokenResponse
  GET  /api/pets/promote/config          -> home.py (MountPromoteConfigResponse vazio)
  GET  /api/pets/promote/config          -> MountPromoteConfigResponse

DADOS MEDIDOS: catalogo de pets (baseStar, stats.initialSpeedBonus/minSpeed/maxSpeed).
NAO MEDIDO (nao inventado): curvas de enchant/inherit/speed-upgrade/promote/decompose
  (DecomporPetRewardCalculator) e custos -> respostas com erro explicito *_NOT_MEASURED.
"""
import json
import uuid
from pathlib import Path
from fastapi import APIRouter, Request
from common import find_user_loose, bag_count, bag_take

router = APIRouter()
DATA = Path(__file__).parent / "data" / "official"
TOKEN_PET_ITEM = "11"        # bag_items_catalog: Token Besta (type TokenPet)


def _catalogo():
    try:
        return json.loads((DATA / "pets_catalogo_completo.json").read_text(encoding="utf-8"))
    except Exception:
        return []


def _cat_by_id():
    return {str(p["id"]): p for p in _catalogo()}


def _user_pets(u):
    return u.setdefault("pets", [])


def _find_pet(u, pet_uid):
    return next((p for p in _user_pets(u) if p.get("petUID") == pet_uid), None)


def _attrs(pet):
    cat = _cat_by_id().get(str(pet.get("petID"))) or {}
    st = cat.get("stats") or {}
    bonus = float(pet.get("speedBonusEncantamento") or 0)
    return {"speedPet": float(pet.get("speedBase") or 0) + bonus, "redDamage": 0.0,
            "precisePet": 0.0, "pointsPet": 0,
            "minSpeed": float(st.get("minSpeed") or 0), "maxSpeed": float(st.get("maxSpeed") or 0)}


def _pet_dto(pet):
    return {"petID": pet["petID"], "petUID": pet["petUID"], "nivel": int(pet.get("nivel") or 1),
            "speedBase": float(pet.get("speedBase") or 0),
            "speedBonusEncantamento": float(pet.get("speedBonusEncantamento") or 0),
            "bkthLevel": int(pet.get("bkthLevel") or 0), "owner": pet.get("owner"),
            "isLocked": bool(pet.get("isLocked")), "nickname": pet.get("nickname") or "",
            "attributes": _attrs(pet)}


@router.get("/api/pets/user")
def pets_user(request: Request):
    from main import load
    u = find_user_loose(load(), request)
    if u is None:
        return {"success": False, "pets": [], "error": "USER_NOT_FOUND"}
    return {"success": True, "pets": [_pet_dto(p) for p in _user_pets(u)], "error": None}


@router.post("/api/pets/user")             # SavePetAsync(petID) -> SavePetResponse
async def pets_save(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    pet_id = str(body.get("petID") or body.get("petId") or "")
    cat = _cat_by_id().get(pet_id)
    if cat is None:
        return {"success": False, "petUID": None, "speedBase": 0.0,
                "speedBonusEncantamento": 0.0, "error": "PET_NOT_FOUND"}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "petUID": None, "speedBase": 0.0,
                "speedBonusEncantamento": 0.0, "error": "USER_NOT_FOUND"}
    speed = float((cat.get("stats") or {}).get("initialSpeedBonus") or 0)
    pet = {"petID": pet_id, "petUID": str(uuid.uuid4()), "nivel": 1, "speedBase": speed,
           "speedBonusEncantamento": 0.0, "bkthLevel": 0, "owner": u.get("userId"),
           "isLocked": False, "nickname": ""}
    _user_pets(u).append(pet)
    save(db)
    return {"success": True, "petUID": pet["petUID"], "speedBase": speed,
            "speedBonusEncantamento": 0.0, "error": None}


@router.post("/api/pets/user/equip")       # EquipPetAsync(petUID, characterId)
async def pets_equip(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    pet = _find_pet(u, body.get("petUID"))
    ch = next((c for c in u.get("characters", []) if c["uid"] == body.get("characterId")), None)
    if pet is None or ch is None:
        return {"success": False, "error": "VALIDATION_ERROR"}
    # 1 pet por personagem (desvincula de qualquer outro)
    for c in u.get("characters", []):
        if c.get("petUid") == pet["petUID"]:
            c["petUid"] = None
    ch["petUid"] = pet["petUID"]
    save(db)
    return {"success": True, "error": None}


@router.post("/api/pets/user/unequip")     # UnequipPetAsync(petUID)
async def pets_unequip(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    pet_uid = body.get("petUID")
    found = any(c.get("petUid") == pet_uid for c in u.get("characters", []))
    for c in u.get("characters", []):
        if c.get("petUid") == pet_uid:
            c["petUid"] = None
    save(db)
    return {"success": True, "error": None} if found else {"success": False, "error": "PET_NOT_EQUIPPED"}


@router.get("/api/pets/user/characters/{character_id}")   # GetEquippedPetResponse
def pets_equipped(character_id: str, request: Request):
    from main import load
    u = find_user_loose(load(), request)
    ch = next((c for c in (u or {}).get("characters", []) if c["uid"] == character_id), None)
    if ch is None:
        return {"success": False, "petUID": None, "error": "CHARACTER_NOT_FOUND"}
    return {"success": True, "petUID": ch.get("petUid"), "error": None}


@router.post("/api/pets/user/lock")        # SetPetLockAsync
async def pets_lock(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    pet = _find_pet(u, body.get("petUID")) if u else None
    if pet is None:
        return {"success": False, "isLocked": False, "error": "PET_NOT_FOUND"}
    pet["isLocked"] = bool(body.get("locked"))
    save(db)
    return {"success": True, "isLocked": pet["isLocked"], "error": None}


@router.post("/api/pets/user/nickname")    # SetPetNicknameAsync
async def pets_nickname(request: Request):
    """NAO MEDIDO: custo do nickname (newGoldBalance devolvido). Aqui: sem cobranca."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    pet = _find_pet(u, body.get("petUID")) if u else None
    if pet is None:
        return {"success": False, "newGoldBalance": (u or {}).get("gold", 0),
                "nickname": None, "error": "PET_NOT_FOUND"}
    pet["nickname"] = str(body.get("nickname") or "")
    save(db)
    return {"success": True, "newGoldBalance": int(u.get("gold") or 0),
            "nickname": pet["nickname"], "error": None}


def _fail_enchant(pet):
    return {"success": False, "newBonus": float(pet.get("speedBonusEncantamento") or 0),
            "previousBonus": float(pet.get("speedBonusEncantamento") or 0), "delta": 0.0,
            "attributes": _attrs(pet), "error": "ENCHANT_TABLE_NOT_MEASURED"}


INHERIT_SILVER_COST = 500000           # MEDIDO (captura parte4 inherit: cost 500000)

_ES_CFG = None
def _es_cfg():
    """Config MEDIDO das escadas de enchant/speed (parte5)."""
    global _ES_CFG
    if _ES_CFG is None:
        import json, os
        p = os.path.join(os.path.dirname(__file__), "data", "official", "pets_enchant_speed.json")
        try:
            _ES_CFG = json.load(open(p))
        except Exception:
            _ES_CFG = {"enchant": {"base": 4.8, "step": 5.2}, "speed": {"base": 3.2, "step": 7.9},
                       "weights": {"up": 0.6, "same": 0.3, "down": 0.1}}
    return _ES_CFG

def _ladder_walk(cur, base, step, weights):
    """Random walk MEDIDO: +/-1 degrau na escada base+step*k (parte5).
    Degrau +/- conforme pesos; clamp em k>=0. Retorna novo valor arredondado a 0.1."""
    import random as _r
    try:
        k = max(0, int(round((float(cur) - base) / step)))
    except (TypeError, ValueError, ZeroDivisionError):
        k = 0
    roll = _r.random()
    up, same = float(weights.get("up", 0.6)), float(weights.get("same", 0.3))
    if roll < up:
        k += 1
    elif roll < up + same:
        pass
    else:
        k = max(0, k - 1)
    return round(base + step * k, 1)


@router.post("/api/pets/user/enchant")     # EnchantPetAsync(petUID, quantidade) (MEDIDO mecanica)
async def pets_enchant(request: Request):
    """MEDIDO (parte5): re-rolla +/-1 degrau na escada {4.8 + 5.2k}. Pode cair.
    delta = novo - antigo. Distribuicao (sobe/mantem/cai) aproximada (20 amostras)."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    pet = _find_pet(u, body.get("petUID")) if u else None
    if pet is None:
        return {"success": False, "newBonus": 0.0, "previousBonus": 0.0, "delta": 0.0,
                "attributes": None, "error": "PET_NOT_FOUND"}
    prev = float(pet.get("speedBonusEncantamento") or 0)
    cfg = _es_cfg(); e = cfg["enchant"]
    new = _ladder_walk(prev, e["base"], e["step"], cfg.get("weights", {}))
    pet["speedBonusEncantamento"] = new
    save(db)
    return {"success": True, "newBonus": new, "previousBonus": prev,
            "delta": round(new - prev, 1), "attributes": _attrs(pet)}


@router.post("/api/pets/user/inherit")     # InheritPetAsync (MEDIDO: custo 500000, transfere bonus)
async def pets_inherit(request: Request):
    """MEDIDO: receiver recebe o bonus do donor; custo 500000 silver; donor e consumido."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    donor = _find_pet(u, body.get("donorPetUID"))
    recv = _find_pet(u, body.get("receiverPetUID"))
    if donor is None or recv is None:
        return {"success": False, "error": "PET_NOT_FOUND"}
    silver = int(u.get("silver") or 0)
    if silver < INHERIT_SILVER_COST:
        return {"success": False, "error": "INSUFFICIENT_SILVER", "cost": INHERIT_SILVER_COST}
    prev = float(recv.get("speedBonusEncantamento") or 0)
    donor_bonus = float(donor.get("speedBonusEncantamento") or 0)
    recv["speedBonusEncantamento"] = donor_bonus
    u["silver"] = silver - INHERIT_SILVER_COST
    u["pets"] = [p for p in _user_pets(u) if p.get("petUID") != donor.get("petUID")]
    save(db)
    return {"success": True, "previousBonus": prev, "newBonus": donor_bonus,
            "inheritedBonus": round(donor_bonus - prev, 1),
            "previousLevel": int(recv.get("nivel") or 0), "newLevel": int(recv.get("nivel") or 0),
            "inheritedLevel": 0, "cost": INHERIT_SILVER_COST,
            "newSilverBalance": int(u["silver"]), "attributes": _attrs(recv)}


@router.post("/api/pets/speed-upgrade")    # UpgradeSpeedAsync (MEDIDO mecanica)
async def pets_speed_upgrade(request: Request):
    """MEDIDO (shape): consome itemId x quantidade; sobe o nivel de velocidade (incremento
    ALEATORIO, faixa nao medida -> flag). remainingQuantity = o que sobrou na mochila."""
    import random as _r
    from main import load, save
    from common import bag_count, bag_take
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    pet = _find_pet(u, body.get("petId")) if u else None
    if pet is None:
        return {"success": False, "error": "PET_NOT_FOUND"}
    item_id = str(body.get("itemId") or "10")
    try:
        qty = int(body.get("quantidade") or 1)
    except (TypeError, ValueError):
        qty = 1
    if bag_count(u, item_id) < qty:
        return {"success": False, "error": "INSUFFICIENT_ITEMS"}
    old = float(pet.get("speedLevel") or 0)
    cfg = _es_cfg(); s = cfg["speed"]
    new = old
    for _ in range(max(1, qty)):                     # cada unidade = 1 random walk MEDIDO (parte5)
        new = _ladder_walk(new, s["base"], s["step"], cfg.get("weights", {}))
    bag_take(u, item_id, qty)
    pet["speedLevel"] = new
    save(db)
    return {"success": True, "petId": pet.get("petUID"), "oldSpeedLevel": old, "newSpeedLevel": new,
            "cost": {"itemId": item_id, "amount": qty},
            "attributes": {"speedBonusEncantamento": float(pet.get("speedBonusEncantamento") or 0)},
            "remainingQuantity": bag_count(u, item_id), "itemId": item_id}


_PROMOTE_CFG = None
def _promote_cfg():
    """MountPromoteConfig MEDIDO (pets_promote_config.json): requiredStar, promoteQuality,
    starSpeed3/4/5, 12 niveis (requiredSpeed, cost item998, damageReduction/precision/durability)."""
    global _PROMOTE_CFG
    if _PROMOTE_CFG is None:
        import json as _j, os
        p = os.path.join(os.path.dirname(__file__), "data", "official", "pets_promote_config.json")
        try:
            _PROMOTE_CFG = _j.load(open(p)).get("config", {})
        except Exception:
            _PROMOTE_CFG = {"promoteQuality": 10, "requiredStar": 5, "promotionStoneItemId": "998",
                            "starSpeed3": 120, "starSpeed4": 220, "starSpeed5": 320, "levels": [], "maxLevel": 12}
    return _PROMOTE_CFG


def _pet_speed(pet, cfg):
    """Velocidade total do pet p/ o gate de promote: base por estrela (starSpeedN) + speedLevel.
    Mapeamento derivado do config (nenhum promote com sucesso capturado p/ confirmar)."""
    try:
        star = int(float(str(pet.get("estrelas") or pet.get("estrela") or 5).replace("+", ".")))
    except (TypeError, ValueError):
        star = 5
    base = float(cfg.get(f"starSpeed{min(max(star,3),5)}") or cfg.get("starSpeed5") or 320)
    return base + float(pet.get("speedLevel") or 0), star


@router.post("/api/pets/promote")          # PromoteAsync(petUID) — MEDIDO via MountPromoteConfig
async def pets_promote(request: Request):
    """Promove o pet 1 nivel usando a config MEDIDA (pets_promote_config). Gates MEDIDOS:
    estrela >= requiredStar(5), talento(speedBonusEncantamento) >= promoteQuality(10) -> TALENT_TOO_LOW.
    Cada nivel exige velocidade >= requiredSpeed e consome cost x item 998; concede
    damageReduction/precision/durability. (Nenhum promote com sucesso capturado; reward vem do config.)"""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load(); u = find_user_loose(db, request)
    pet = _find_pet(u, body.get("petUID")) if u else None
    cfg = _promote_cfg()
    quality = int(cfg.get("promoteQuality") or 10)
    req_star = int(cfg.get("requiredStar") or 5)
    stone = str(cfg.get("promotionStoneItemId") or "998")
    levels = cfg.get("levels") or []
    max_lvl = int(cfg.get("maxLevel") or len(levels))
    if pet is None:
        return {"success": False, "error": "PET_NOT_FOUND", "atual": None, "minimo": quality}
    speed, star = _pet_speed(pet, cfg)
    if star < req_star:
        return {"success": False, "error": "STAR_TOO_LOW", "atual": star, "minimo": req_star}
    talent = float(pet.get("speedBonusEncantamento") or 0)
    if talent < quality:
        return {"success": False, "error": "TALENT_TOO_LOW", "atual": round(talent, 1), "minimo": quality}
    cur = int(pet.get("promoteLevel") or 0)
    if cur >= max_lvl:
        return {"success": False, "error": "MAX_LEVEL", "newLevel": cur, "maxLevel": max_lvl}
    lvl = next((x for x in levels if int(x["level"]) == cur + 1), None)
    if not lvl:
        return {"success": False, "error": "MAX_LEVEL", "newLevel": cur, "maxLevel": max_lvl}
    req_speed = float(lvl.get("requiredSpeed") or 0)
    if speed < req_speed:
        return {"success": False, "error": "SPEED_TOO_LOW",
                "velocidade": round(speed, 1), "requiredSpeed": req_speed}
    cost = int(lvl.get("cost") or 0)
    if bag_count(u, stone) < cost:
        return {"success": False, "error": "INSUFFICIENT_ITEMS",
                "estoque": bag_count(u, stone), "custo": cost, "itemId": stone}
    bag_take(u, stone, cost)
    pet["promoteLevel"] = cur + 1
    buff = pet.setdefault("promoteBuff", {"damageReduction": 0.0, "precision": 0.0, "durability": 0.0})
    for k in ("damageReduction", "precision", "durability"):
        buff[k] = round(float(buff.get(k, 0)) + float(lvl.get(k, 0)), 4)
    save(db)
    return {"success": True, "petUID": pet.get("petUID"), "previousLevel": cur, "newLevel": cur + 1,
            "maxLevel": max_lvl, "star": star, "speed": round(speed, 1),
            "cost": {"itemId": stone, "amount": cost}, "buff": buff,
            "velocidade": round(speed, 1), "estoque": bag_count(u, stone), "custo": cost,
            "_note": "reward derivado do MountPromoteConfig medido (sem promote de sucesso capturado p/ confirmar mapeamento de velocidade)"}


@router.post("/api/pets/decompose-batch")  # DecomposePetsAsync(ids)
async def pets_decompose_batch(request: Request):
    """Decompose de pets. Quantidade MEDIDA (DecomporPetRewardCalculator.CalcularQuantidade
    @0x26DCC9C: floor(Nivel / 1.7) + 3, nivel1->3 confere com captura). Item de recompensa = 10
    (MEDIDO captura A5 parte2). Pet nao encontrado = ITEM_NOT_FOUND."""
    import math
    from main import load, save
    from common import bag_add, bag_count
    try:
        body = await request.json()
    except Exception:
        body = {}
    ids = (body or {}).get("ids") if isinstance(body, dict) else None
    ids = [str(x) for x in ids] if isinstance(ids, list) else []

    def _fail(err, msg=None):
        out = {"success": False, "removedCount": 0, "rewards": [], "updatedResources": {},
               "decomposedIds": [], "goneIds": [], "removedEquipmentIds": [], "partial": False,
               "error": err, "code": None, "details": []}
        if msg:
            out["message"] = msg
        return out

    if not ids:
        return _fail("VALIDATION_ERROR")
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return _fail("USER_NOT_FOUND")

    targets = []
    for pid in ids:
        pet = _find_pet(u, pid)
        if pet is None:
            return _fail("ITEM_NOT_FOUND", f"Pet não encontrado: {pid}")
        targets.append(pet)

    reward_item = "10"              # MEDIDO (captura A5 parte2: decompose nivel1 -> item 10 x3)
    total = 0
    for pet in targets:
        nivel = int(pet.get("nivel") or 1)
        total += math.floor(nivel / 1.7) + 3      # CalcularQuantidade medido (nivel1->3 confere)

    uids = {p.get("petUID") for p in targets}
    # desequipa pets dos personagens e remove da lista
    for c in u.get("characters", []):
        if c.get("petUid") in uids:
            c["petUid"] = None
    u["pets"] = [p for p in _user_pets(u) if p.get("petUID") not in uids]
    if total > 0:
        bag_add(u, reward_item, total)
    save(db)

    return {"success": True, "removedCount": len(targets),
            "rewards": [{"type": "item", "id": reward_item, "amount": total}],
            "updatedResources": {f"mochilaItem{reward_item}": bag_count(u, reward_item)},
            "decomposedIds": [p.get("petUID") for p in targets], "goneIds": [],
            "removedEquipmentIds": [], "partial": False, "error": None}


@router.post("/api/pets/consume-boss-token")   # PetBossTokenApi.ConsumeAsync
async def pets_consume_boss_token(request: Request):
    """Consome 1 Token Besta (item 11, medido no bag_items_catalog: tipo TokenPet)."""
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "itemId": TOKEN_PET_ITEM, "remainingQuantity": 0,
                "charged": False, "error": "USER_NOT_FOUND", "message": None}
    have = bag_count(u, TOKEN_PET_ITEM)
    if have < 1:
        return {"success": False, "itemId": TOKEN_PET_ITEM, "remainingQuantity": have,
                "charged": False, "error": "INSUFFICIENT_ITEM", "message": None}
    bag_take(u, TOKEN_PET_ITEM, 1)
    save(db)
    return {"success": True, "itemId": TOKEN_PET_ITEM, "remainingQuantity": have - 1,
            "charged": True, "error": None, "message": None}


# ---- pets/fronteira (Fronteira das Bestas) MEDIDO (capturas A5 parte2) ----------
# state medido: {success, currentStage, pendingStage, difficulty, entryItemId:"11",
#   entryOpen, auto:{lockedMessage, runsToday, dailyLimit}}. start exige item 11
#   (FRONTEIRA_NO_ENTRY); complete sem start -> FRONTEIRA_NOT_STARTED. Rewards de start/
#   complete NAO capturados (player sem entrada) -> avanco de stage sem reward medido (flag).
FRONTEIRA_ENTRY_ITEM = "11"
_FRONTEIRA_AUTO_MSG = "A Batalha Automática da Fronteira é exclusiva para VIP 6 ativo."


def _fronteira(u):
    return u.setdefault("petsFronteira", {"currentStage": 0, "pendingStage": None, "difficulty": None})


def _fronteira_state_resp(u):
    fr = _fronteira(u)
    return {"success": True, "currentStage": int(fr.get("currentStage") or 0),
            "pendingStage": fr.get("pendingStage"), "difficulty": fr.get("difficulty"),
            "entryItemId": FRONTEIRA_ENTRY_ITEM,
            "entryOpen": bag_count(u, FRONTEIRA_ENTRY_ITEM) > 0,
            "auto": {"lockedMessage": _FRONTEIRA_AUTO_MSG, "runsToday": 0, "dailyLimit": 40}}


@router.get("/api/pets/fronteira/state")
def pets_fronteira_state(request: Request):
    from main import load
    u = find_user_loose(load(), request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    return _fronteira_state_resp(u)


@router.post("/api/pets/fronteira/reset")   # ResetFronteiraAsync (MEDIDO parte5)
async def pets_fronteira_reset(request: Request):
    """Reseta a Fronteira das Bestas para o estagio 0. MEDIDO parte5:
    {success, currentStage:0, difficulty:null}."""
    from main import load, save
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    fr = _fronteira(u)
    fr["currentStage"] = 0
    fr["difficulty"] = None
    fr["active"] = False
    fr.pop("enemyLevelBonus", None)
    save(db)
    return {"success": True, "currentStage": 0, "difficulty": None}


@router.post("/api/pets/fronteira/start")
async def pets_fronteira_start(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    if bag_count(u, FRONTEIRA_ENTRY_ITEM) <= 0:
        return {"success": False, "error": "FRONTEIRA_NO_ENTRY"}
    import random as _r
    fr = _fronteira(u)
    bag_take(u, FRONTEIRA_ENTRY_ITEM, 1)
    stage = int(fr.get("currentStage") or 0) + 1
    difficulty = body.get("difficulty") or "facil"
    fr["pendingStage"] = stage
    fr["difficulty"] = difficulty
    save(db)
    cfg = _FRONTEIRA_CFG
    lvl_per = (cfg.get("levelPerStage") or {}).get(difficulty, 5)
    checkpoints = set(int(k) for k in (cfg.get("dropCapsByCheckpoint") or {}))
    return {"success": True, "stage": stage, "difficulty": difficulty,
            "enemyLevelBonus": int(lvl_per) * stage,            # MEDIDO: levelPerStage*stage
            "skippedBattle": _r.random() < float(cfg.get("chanceSkipBattle") or 0.1),
            "isCheckpointStage": stage in checkpoints, "error": None}


@router.post("/api/pets/fronteira/complete")
async def pets_fronteira_complete(request: Request):
    """MEDIDO: avanca o stage; em checkpoint (5/10/15/20/25) concede pet(s) + item 10 ate o
    cap (dropCapsByCheckpoint). Pet dropado 8001 (medido, 1 amostra)."""
    import random as _r
    from main import load, save
    import uuid as _uuid
    try:
        await request.json()
    except Exception:
        pass
    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    fr = _fronteira(u)
    if fr.get("pendingStage") is None:
        return {"success": False, "error": "FRONTEIRA_NOT_STARTED"}
    stage = int(fr["pendingStage"])
    fr["currentStage"] = stage
    fr["pendingStage"] = None
    fr["difficulty"] = None

    cfg = _FRONTEIRA_CFG
    caps = (cfg.get("dropCapsByCheckpoint") or {}).get(str(stage))
    rewards = []
    is_checkpoint = caps is not None
    if is_checkpoint:
        pets_total = int(caps.get("petsTotal") or 0)
        for _ in range(pets_total):
            entry = _new_entry("8001")           # pet dropado medido (1 amostra)
            _user_pets(u).append(entry)
            rewards.append({"type": "pet", "petId": "8001", "amount": 1,
                            "petUids": [entry.get("petUID") or entry.get("uid")],
                            "speedBases": [entry.get("speedBase", 6.9)]})
        for iid, cap in (caps.get("items") or {}).items():
            amt = _r.randint(1, int(cap))        # item ate o cap (aleatorio)
            bag_add(u, str(iid), amt)
            rewards.append({"type": "item", "itemId": str(iid), "amount": amt})
    save(db)
    return {"success": True, "stage": stage - 1, "currentStage": stage,
            "isCheckpoint": is_checkpoint, "completed": False, "attempts": 1,
            "rewards": rewards, "exp": 0, "error": None}


# ---- pets/fronteira/config MEDIDO (captura) ------------------------------------
import json as _fj
from pathlib import Path as _fp
try:
    _FRONTEIRA_CFG = _fj.loads((_fp(__file__).parent / "data" / "official" / "pets_fronteira_config.json").read_text(encoding="utf-8")).get("config", {})
except Exception:
    _FRONTEIRA_CFG = {}


@router.get("/api/pets/fronteira/config")
def pets_fronteira_config():
    return {"success": True, **_FRONTEIRA_CFG, "error": None}
