# home.py — endpoints da carga da tela inicial (home/formacao) com shapes MEDIDOS do 3.3.2.
# Motivo: o autostub (route_map 3.2.5) mapeava varios desses pro DTO errado
# (ex.: /pets/user -> SavePetResponse em vez de GetUserPetsResponse) -> o cliente
# desserializa estrutura errada -> NRE -> "Falha ao carregar dados".
#
# Shapes (Il2CppDumper no binario 3.3.2):
#  TeamApi.GetTeamAsync(userId)   GET  team/{userId}        -> TeamResponse
#  TeamApi.GetPresetsAsync()      GET  team/presets         -> TeamPresetsResponse
#  TeamApi.SaveLeaderAsync        POST team/leader          -> SaveLeaderResponse {success}
#  TeamApi.SaveSlotsAsync         POST team/slots           -> SaveSlotsResponse
#  TeamApi.ActivatePresetAsync    POST team/presets/activate-> ActivateTeamPresetResponse
#  PetApi.GetUserPetsAsync()      GET  pets/user            -> GetUserPetsResponse {success,pets:[],error}
#  PetApi.GetPromoteConfigAsync() GET  pets/promote/config  -> MountPromoteConfigResponse {success,config,error}
#  BagApi.GetBagAsync()           GET  bag                  -> GetBagResponse {success,items:[],slotsBag,maxSlots}
#  PartnersApi                    GET  partners/config      -> PartnersConfigResponse {success,config,error}
#  EnergyApi                      POST energy/recover       -> EnergyRecoverResponse
#  ClientVersion.FetchAsync()     GET  client-version       -> ClientVersionCheck
#
# TeamResponse { success, leaderUID, characters:[TeamCharacterEntry], pets:[TeamPetEntry], spirit:TeamSpiritEntry }
# TeamCharacterEntry { uid, id, nivel, exp, estrelas(STRING), equipedSlot, petUID, equipments:[], leaderSkill }
import characters
from fastapi import APIRouter, Request

router = APIRouter()


def _team_char_entry(ch, user=None):
    """Mapeia o char guardado (uid,id,level,exp,slot,star) p/ TeamCharacterEntry 3.3.2.
    exp = TOTAL CUMULATIVO (CriarPersonagemFromApi(TeamCharacterEntry) @0x2b93340 chama
    SetExp(entry.exp)); estrelas = formato VISUAL (StarVisualConverter.FromVisual
    @0x26ecbe4: "2", "2+1", "4+2"...); equipments = TeamEquipmentEntry do ch['equip']."""
    entry = characters.find_entry(ch["id"]) or {}
    star = characters.char_star(ch, entry)
    equipments = []
    eq = ch.get("equip") or {}
    if user is not None and eq:
        by_uid = {str(x.get("uid")): x for x in (user.get("equipments") or [])}
        for key in ("weapon", "armor", "bandana"):
            inst = by_uid.get(str(eq.get(key)))
            if inst is None:
                continue
            runes = [{"slot": int(r.get("slot") or 0), "runeId": str(r.get("runeId"))}
                     for r in (inst.get("runes") or [])]
            equipments.append({
                "uid": inst.get("uid"), "id": str(inst.get("id")),
                "exp": int(inst.get("exp") or 0),
                "star": characters._tier_key(inst.get("star") or characters._equip_base_star(inst.get("id"))),
                "ownerUID": ch["uid"], "runes": runes,
            })
    return {
        "uid": ch["uid"],
        "id": ch["id"],
        "nivel": ch.get("level", 1),
        "exp": int(ch.get("exp") or 0),
        "estrelas": characters._tier_key(star) if star is not None else "2",
        "equipedSlot": ch["slot"] if ch.get("slot") is not None else -1,
        "petUID": ch.get("petUid"),
        "equipments": equipments,
        "leaderSkill": None,
    }


# ---- TEAM ---------------------------------------------------------------------
# rotas especificas ANTES de /team/{user_id} (ordem de match do FastAPI)

@router.get("/api/team/presets")           # TeamPresetsResponse
def team_presets():
    return {"success": True, "active": 0, "teams": {}, "error": None}


@router.post("/api/team/presets/activate")  # ActivateTeamPresetResponse
def team_presets_activate():
    return {"success": True, "active": 0, "slots": [], "leaderUid": None,
            "removed": [], "error": None, "used": 0, "cap": 0, "level": 0}


@router.post("/api/team/leader")           # SaveLeaderResponse
async def team_leader(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    db = load()
    u = _find_user_path(db, request, None)
    if u and body.get("leaderUID"):
        u["leaderUID"] = body["leaderUID"]
        save(db)
    return {"success": True}


@router.post("/api/team/slots")            # SaveSlotsResponse (SaveSlotsAsync)
async def team_slots(request: Request):
    """body {slots:[{uid, equipedSlot}]}: persiste o slot de cada personagem (limpa os
    demais) e devolve SaveSlotsResponse {success,error,used,cap,level}."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    db = load()
    u = _find_user_path(db, request, None)
    slots = (body or {}).get("slots") if isinstance(body, dict) else None
    slots = slots if isinstance(slots, list) else []
    if u is not None:
        chars = u.get("characters", []) or []
        for c in chars:
            c["slot"] = None
        by_uid = {c["uid"]: c for c in chars}
        for s in slots:
            if not isinstance(s, dict):
                continue
            c = by_uid.get(str(s.get("uid")))
            if c is None:
                continue
            try:
                c["slot"] = int(s.get("equipedSlot"))
            except (TypeError, ValueError):
                c["slot"] = None
        save(db)
    return {"success": True, "error": None, "used": len(slots), "cap": 5, "level": 1}


@router.get("/api/team/{user_id}")         # TeamResponse (time real do DB)
def team_get(user_id: str, request: Request):
    from main import load, save
    db = load()
    u = _find_user_path(db, request, user_id)
    if not u:
        # sem usuario: time vazio valido (nao quebra desserializacao)
        return {"success": True, "leaderUID": None, "characters": [],
                "pets": [], "spirit": None}
    # garante time inicial (idempotente)
    if not u.get("characters"):
        characters.ensure_team(u)
        save(db)
    chars = [c for c in u.get("characters", []) if c.get("slot") is not None]
    if not chars:
        chars = u.get("characters", [])
    return {
        "success": True,
        "leaderUID": u.get("leaderUID"),
        "characters": [_team_char_entry(c, u) for c in chars],
        "pets": [],
        "spirit": None,   # 3.3.2 TeamResponse.spirit e TeamSpiritEntry; null quando nao ha spirit
    }


# ---- SYSTEM UNLOCKS (3.3.2) ----------------------------------------------------
# SystemUnlocksApi.FetchAsync @0x2afe1fc -> GET /api/unlocks (16x no live test);
# SystemUnlocksResponse {success, error, systems: Dictionary<string, SystemUnlockDto>}.
# Config MEDIDA (conta1_unlocks.json: 11 sistemas com requirement/lockedMessage). `unlocked`
# e computado por conta: requisito de nivel (nivel do user) ou de missao; a flag de debug
# debugUnlockAll (setada por /_debug/grant) libera TODOS (conta de teste).
import json as _json
from pathlib import Path as _P
try:
    _UNLOCKS_CFG = _json.loads((_P(__file__).parent / "data" / "official" / "system_unlocks.json").read_text(encoding="utf-8")).get("systems", {})
except Exception:
    _UNLOCKS_CFG = {}


@router.get("/api/unlocks")
def system_unlocks(request: Request):
    from main import load, find_user
    u = find_user(load(), request)
    debug_all = bool(u and u.get("debugUnlockAll"))
    nivel = int((u or {}).get("nivel") or (u or {}).get("level") or 1)
    out = {}
    for key, cfg in _UNLOCKS_CFG.items():
        req = cfg.get("requirement") or {}
        if debug_all:
            unlocked = True
        elif req.get("kind") == "level":
            unlocked = nivel >= int(req.get("level") or 0)
        else:
            # requisito de missao: sem progresso confiavel no servidor, mantem o default medido
            unlocked = bool(cfg.get("unlocked"))
        out[key] = {**cfg, "unlocked": unlocked}
    return {"success": True, "error": None, "systems": out}


# ---- RANKING POWER (3.3.2) -----------------------------------------------------
# RankingApi.UpdatePowerAsync -> POST /api/ranking/power body {power} -> UpdatePowerResponse
# {success, error, power}. O servidor nao calcula combatPower (sem formula medida): ecoa o
# valor enviado pelo cliente.
@router.post("/api/ranking/power")
async def ranking_power(request: Request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    try:
        power = int((body or {}).get("power") or 0)
    except (TypeError, ValueError):
        power = 0
    return {"success": True, "error": None, "power": power}


def _find_user_path(db, request, user_id):
    """Acha o usuario por userId do path, senao pelos headers/unico usuario."""
    if user_id and "-" in user_id:  # uuid
        u = db["users"].get(user_id)
        if u:
            return u
    uid = request.headers.get("x-user-id") or ""
    u = db["users"].get(uid)
    if u:
        return u
    u = next((x for x in db["users"].values() if x.get("accountUserId") == uid), None)
    if u:
        return u
    users = list(db["users"].values())
    return users[-1] if len(users) == 1 else None


# ---- PETS ---------------------------------------------------------------------

@router.get("/api/pets/user")              # GetUserPetsResponse
def pets_user():
    return {"success": True, "pets": [], "error": None}


@router.get("/api/pets/promote/config")    # MountPromoteConfigResponse
def pets_promote_config():
    # MEDIDO da captura oficial 452 (data/official/pets_promote_config.json).
    import json as _json
    from pathlib import Path as _P
    try:
        cfg = _json.loads((_P(__file__).parent / "data" / "official" / "pets_promote_config.json").read_text(encoding="utf-8")).get("config", {})
    except Exception:
        cfg = {}
    if not cfg:
        cfg = {"promoteQuality": 0.0, "requiredStar": 0,
               "starSpeed3": 0.0, "starSpeed4": 0.0, "starSpeed5": 0.0,
               "standardTalent": [], "precisionScale": 0.0, "durabilityScale": 0.0,
               "maxDamageReduction": 0.0, "maxBuff": 0.0, "maxLevel": 0, "levels": []}
    return {"success": True, "error": None, "config": cfg}


# ---- BAG ----------------------------------------------------------------------

@router.get("/api/bag")                    # GetBagResponse
def bag_get(request: Request):
    """Bag REAL do usuario: itens creditados nas batalhas (user['bag'] = {id: qtd}).
    Shape oficial: items:[{id, Quantidade}], maxSlots=98 (medido em conta1_bag)."""
    from main import load, find_user
    db = load()
    u = find_user(db, request) or _find_user_path(db, request, None)  # token Firebase, senao header/unico
    bag = (u or {}).get("bag", {})
    items = [{"id": str(k), "Quantidade": int(v)} for k, v in bag.items() if int(v) > 0]
    return {"success": True, "items": items, "slotsBag": 0, "maxSlots": 98}


# ---- PARTNERS -----------------------------------------------------------------

@router.get("/api/partners/config")        # PartnersConfigResponse
def partners_config():
    return {"success": True, "error": None,
            "config": {"partners": [], "maxMembers": 0, "bonusTypes": {}}}


# ---- ENERGY -------------------------------------------------------------------

@router.post("/api/energy/recover")        # EnergyRecoverResponse
def energy_recover():
    return {"success": True, "energy": 100, "added": 0, "full": True,
            "lastEnergyRegen": None, "maxEnergy": 100, "regenIntervalSeconds": 300}


# ---- CLIENT VERSION -----------------------------------------------------------

@router.get("/api/client-version")         # ClientVersionCheck
def client_version():
    return {
        "UpdateRequired": False, "UpdateAvailable": False, "UpdateUrl": None,
        "Message": None, "GlobalMaintenance": False, "MaintenanceMessage": None,
        "KnowsContentRelease": False, "ContentCatalogUrl": None,
    }


# ---- NICKNAME (ultimo passo do tutorial) --------------------------------------
# NicknameApi.GetCostAsync()  GET  nickname/cost   -> NicknameCostResponse {success,cost,regularCost,error}
# NicknameApi.ChangeAsync(nk) POST nickname/change -> ChangeNicknameResponse {success,nickname,newGoldBalance,error,message}
# O passo final do onboarding abre o NicknameChangePopup; sem estes o tutorial trava.
# Primeira definicao = gratis (cost 0).

@router.get("/api/nickname/cost")
def nickname_cost():
    return {"success": True, "cost": 0, "regularCost": 0, "error": None}


@router.post("/api/nickname/change")
async def nickname_change(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    nk = (body or {}).get("nickname") or ""
    db = load()
    u = _find_user_path(db, request, None)
    if u is None and db["users"]:
        u = max(db["users"].values(), key=lambda x: x.get("createdMs", 0))
    if not nk.strip():
        return {"success": False, "nickname": (u or {}).get("nickname"),
                "newGoldBalance": (u or {}).get("gold", 0),
                "error": "NICKNAMEINVALID", "message": None}
    if u is not None:
        u["nickname"] = nk
        save(db)
    return {"success": True, "nickname": nk,
            "newGoldBalance": (u or {}).get("gold", 0) if u else 0,
            "error": None, "message": None}


# ---- leader-skill/learn MEDIDO (captura A9) ------------------------------------
# {characterUid} -> {success, characterUid, current:{skillId,name,level,levelLabel,
#   attribute,amount,description}}. Sorteia 1 skill do catalogo (7) + 1 nivel. Sem custo
#   na resposta. Distribuicao exata nao medida (1 amostra) -> uniforme (flag).
import random as _ls_random
try:
    _LS_CAT = _json.loads((_P(__file__).parent / "data" / "official" / "leader_skill_catalog.json").read_text(encoding="utf-8"))
    _LS_SKILLS = _LS_CAT.get("skills") if isinstance(_LS_CAT, dict) else _LS_CAT
except Exception:
    _LS_SKILLS = []


@router.post("/api/leader-skill/learn")
async def leader_skill_learn(request: Request):
    from main import load, save, find_user as _fu
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    from common import find_user_loose as _ful
    cuid = str(body.get("characterUid") or "")
    db = load()
    u = _ful(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    ch = next((c for c in u.get("characters", []) if c.get("uid") == cuid), None)
    if ch is None:
        return {"success": False, "error": "CHARACTER_NOT_FOUND"}
    if not _LS_SKILLS:
        return {"success": False, "error": "LEADER_SKILL_CATALOG_EMPTY"}
    skill = _ls_random.choice(_LS_SKILLS)
    lvl = _ls_random.choice(skill.get("levels") or [{}])
    current = {"skillId": skill.get("id"), "name": skill.get("name"),
               "level": lvl.get("level"), "levelLabel": lvl.get("label"),
               "attribute": skill.get("attribute"), "amount": lvl.get("amount"),
               "description": lvl.get("description")}
    ch["leaderSkill"] = current
    save(db)
    return {"success": True, "characterUid": cuid, "current": current}


# ---- fragments/synthesize MEDIDO (capturas A3: validacao + erros) ---------------
# {fragmentUid, timesForSynthesis, useClone} -> sintetiza personagem de fragmentos.
# Sem captura de SUCESSO (player sem fragmentos) -> validacao + erro medido
# (Payload invalido / FRAGMENT_NOT_FOUND). Logica de sintese nao medida.
_FRAG_ITEMS = None
_CHAR_BY_NAME = None


def _frag_item(fid):
    global _FRAG_ITEMS
    if _FRAG_ITEMS is None:
        _FRAG_ITEMS = {}
        try:
            d = _json.loads((_P(__file__).parent / "data" / "official" / "bag_items_catalog.json").read_text(encoding="utf-8"))
            for it in d.get("items", []):
                if "Frag" in (it.get("tags") or []):
                    _FRAG_ITEMS[str(it.get("id"))] = it
        except Exception:
            pass
    return _FRAG_ITEMS.get(str(fid))


def _char_id_by_name(name):
    global _CHAR_BY_NAME
    if _CHAR_BY_NAME is None:
        _CHAR_BY_NAME = {}
        try:
            for c in characters.catalog():
                _CHAR_BY_NAME[str(c.get("name"))] = str(c.get("id"))
        except Exception:
            pass
    return _CHAR_BY_NAME.get(name)


@router.post("/api/fragments/synthesize")
async def fragments_synthesize(request: Request):
    """MEDIDO (captura A3 parte3): {fragmentUid, timesForSynthesis, useClone}. Fragmento (item
    tag 'Frag') tem synthesisAmount e synthesisSilver no catalogo; nome "<Nome> N★" diz o
    personagem e a estrela. Consome synthesisAmount x times do fragmento + synthesisSilver x
    times de prata -> concede times personagens na estrela, bloqueados. useClone substitui
    fragmentos por clones (item 50) — regra exata nao medida, tratado como fragmento."""
    import re as _re
    from main import load, save
    from common import bag_count, bag_take
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    errs = {}
    for field in ("fragmentUid", "timesForSynthesis", "useClone"):
        if field not in body:
            errs[field] = {"_errors": ["Required"]}
    if errs:
        return {"success": False, "error": "Payload inválido", "details": {"_errors": [], **errs}}

    fid = str(body.get("fragmentUid"))
    try:
        times = int(body.get("timesForSynthesis") or 1)
    except (TypeError, ValueError):
        times = 1
    times = max(1, times)
    item = _frag_item(fid)
    if not item:
        return {"success": False, "code": "FRAGMENT_NOT_FOUND", "error": "Fragmento não encontrado no catálogo"}

    m = _re.match(r"^(.*?)\s*(\d+)\s*★", str(item.get("name") or ""))
    char_name = m.group(1).strip() if m else None
    star = int(m.group(2)) if m else None
    char_id = _char_id_by_name(char_name) if char_name else None
    if char_id is None or star is None:
        return {"success": False, "code": "FRAGMENT_NO_CHARACTER", "error": "Fragmento sem personagem mapeado"}

    per = int(item.get("synthesisAmount") or 0)
    silver_per = int(item.get("synthesisSilver") or 0)
    need_frag = per * times
    need_silver = silver_per * times

    db = load()
    u = characters_find_user(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    if bag_count(u, fid) < need_frag:
        return {"success": False, "code": "INSUFFICIENT_FRAGMENTS", "error": "Fragmentos insuficientes"}
    if int(u.get("silver") or 0) < need_silver:
        return {"success": False, "code": "INSUFFICIENT_SILVER", "error": "Prata insuficiente"}

    bag_take(u, fid, need_frag)
    u["silver"] = int(u.get("silver") or 0) - need_silver
    out = []
    for _ in range(times):
        ch = characters.grant(u, char_id, with_equipment=True)
        ch["star"] = float(star)
        ch["locked"] = True
        out.append({"character": characters.official_char_entry(u, ch)})
    save(db)
    return {"success": True, "fragmentUid": fid, "timesSynthesized": times,
            "fragmentsConsumed": need_frag, "silverSpent": need_silver,
            "currentSilver": int(u["silver"]), "characters": out}


def characters_find_user(db, request):
    from common import find_user_loose
    return find_user_loose(db, request)
