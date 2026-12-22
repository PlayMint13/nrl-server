"""Rotas characters/* (CharacterApi). Campos de resposta medidos em dump.cs.

DADOS: data/characters_catalog.json comeca VAZIO (nao ha dados de cartas no APK; vem
do servidor original). Formato de cada entrada = CharacterCatalogEntry:
  {"id": "...", "name": "...", "stats": {hp, attack, defense, speed, armor, armorBreak,
   criticalChance, criticalDamage, durabilityChance, evasionChance, precisionChance, cured},
   "values": {"silver": 0, "exp": 0}}
FORMULAS (nivel -> atributos, custo de exp, estrelas) sao DESCONHECIDAS: aqui os stats
finais = stats base do catalogo (placeholder), custos = 0. Marcado como nao calibrado.
Nao implementado (formulas desconhecidas): exp/add, star/upgrade, skill/train, decompose-batch.
"""
import json, uuid, random
from pathlib import Path
from fastapi import APIRouter, Request
import stats as statlib

BASE = Path(__file__).parent
router = APIRouter(prefix="/api/characters")
CATALOG_FILE = BASE / "data" / "characters_catalog.json"


def catalog():
    return json.loads(CATALOG_FILE.read_text()) if CATALOG_FILE.exists() else []


def find_entry(cid):
    return next((c for c in catalog() if c["id"] == cid), None)


_EQUIP_CAT_FILE = BASE / "data" / "equipments_catalog.json"
_EQUIP_CAT = None


def _equip_cat():
    global _EQUIP_CAT
    if _EQUIP_CAT is None:
        raw = json.loads(_EQUIP_CAT_FILE.read_text()) if _EQUIP_CAT_FILE.exists() else []
        _EQUIP_CAT = {str(e["id"]): e for e in raw}
    return _EQUIP_CAT


def _equip_base_star(eid):
    """baseStar do equipamento (string), MEDIDO do equipments_catalog. Default '2'."""
    return str((_equip_cat().get(str(eid)) or {}).get("baseStar") or 2)


def _char_default_equip(char_id):
    """Equipamento default do personagem, MEDIDO do catalogo (campo 'equipment').
    Ordem OFICIAL dos UIDs: UID0=weapon, UID1=armor, UID2=bandana (medido no summon
    oficial 6035=[4,2,14] e no claim 060). Devolve [(eid, star), ...] nessa ordem,
    pulando slots ausentes. star vem do baseStar do equipamento no catalogo."""
    e = find_entry(str(char_id)) or {}
    eq = e.get("equipment") or {}
    out = []
    for field in ("weaponId", "armorId", "bandanaId"):
        eid = eq.get(field)
        if eid is not None:
            out.append((str(eid), _equip_base_star(eid)))
    return out


def _db():
    from main import load
    return load()


def _save(db):
    from main import save
    save(db)


def user_of(db, request: Request):
    uid = request.headers.get("x-user-id") or ""
    return db["users"].get(uid) or next((u for u in db["users"].values() if u["accountUserId"] == uid), None)


def grant(user, char_id, with_equipment=True):
    """Cria uma instancia de personagem para o usuario. Usado por user/create (starter),
    saque do pack4 e recompensas (claim).

    with_equipment=True (padrao): anexa os 3 equipamentos default do personagem, como o
    servidor oficial faz em TODA concessao (medido no summon 015 e no claim 060 — o
    personagem vem SEMPRE com 3 instancias de equipamento). As instancias vao em
    user["equipments"] e ch["equip"]={weapon,armor,bandana} guarda os UIDs. Sem isso o
    cliente nao consegue registrar a carta ganha (claim falha; drag do tutorial e pulado)."""
    ch = {"uid": str(uuid.uuid4()), "id": str(char_id), "level": 1, "exp": 0, "locked": False, "slot": None}
    if with_equipment:
        uids = []
        for eid, star in _char_default_equip(char_id):
            euid = str(uuid.uuid4())
            user.setdefault("equipments", []).append(
                {"uid": euid, "id": eid, "star": star, "exp": 0, "ownerUID": ch["uid"]})
            uids.append(euid)
        # uids na ordem [weapon, armor, bandana] -> UID0/1/2
        ch["equip"] = {"weapon": uids[0] if len(uids) > 0 else None,
                       "armor": uids[1] if len(uids) > 1 else None,
                       "bandana": uids[2] if len(uids) > 2 else None}
    user.setdefault("characters", []).append(ch)
    return ch


def official_char_entry(user, ch):
    """Entrada {character, equipments} no shape OFICIAL MEDIDO (summon 015 / claim 060):
    character com exatamente 9 campos minusculos; equipments com as 3 instancias do
    personagem. UID0=weapon, UID1=armor, UID2=bandana. Usado por claim (rewards.py) e,
    unificando, pelo summon (shop.py). O shape achatado de _user_character NAO desserializa
    nessas respostas."""
    e = find_entry(ch["id"]) or {}
    star = char_star(ch, e)
    try:
        star_s = str(int(float(star)))
    except Exception:
        star_s = str(star)
    eq = ch.get("equip") or {}
    by_uid = {x["uid"]: x for x in (user.get("equipments") or []) if x.get("ownerUID") == ch["uid"]}
    equipments = []
    for euid in (eq.get("weapon"), eq.get("armor"), eq.get("bandana")):
        x = by_uid.get(euid)
        if x is not None:
            equipments.append({"exp": int(x.get("exp") or 0), "id": str(x["id"]),
                               "star": str(x.get("star") or _equip_base_star(x["id"])),
                               "ownerUID": ch["uid"], "uid": x["uid"]})
    return {
        "character": {
            "bloqueado": bool(ch.get("locked")),
            "equipedSlot": ch.get("slot") if ch.get("slot") is not None else -1,
            "equipmentUID0": eq.get("weapon"),
            "equipmentUID1": eq.get("armor"),
            "equipmentUID2": eq.get("bandana"),
            "estrelas": star_s,
            "exp": int(ch.get("exp") or 0),
            "id": str(ch["id"]),
            "petUid": "",
            "uid": ch["uid"],
        },
        "equipments": equipments,
    }


# Starters mostrados na tela de escolha: Shikamaru, Choji, Hinata.
STARTERS = ["6012", "6018", "6020"]

# Companheiros do time inicial do tutorial (time Konohamaru). A primeira batalha
# sorteia 2 deste trio (por isso "veio diferente" entre contas); Naruto (6013) entra
# separado como friendHelper no cliente.
TUTORIAL_COMPANIONS = ["6116", "6119", "6126"]  # Udon, Moegi, Konohamaru


def ensure_team(user):
    """Garante o time inicial SEM inventar: se ja escolheu um starter, concede so
    ele (1). Se ainda nao escolheu (sem starterId), NAO concede nada - time fica
    vazio ate a escolha. Idempotente: so age se nao houver time."""
    if not user.get("characters"):
        sid = user.get("starterId")
        if sid:
            set_starter(user, sid)
    return user


def set_starter(user, chosen_id):
    """Aplica a escolha do starter: o escolhido vira lider (slot 0) e, junto, o time
    inicial do tutorial recebe 2 ninjas ALEATORIOS (slots 1 e 2). No original a
    primeira batalha tem starter + Naruto (friendHelper, client-side) + 2 companheiros
    aleatorios; como o cliente monta o playerTeam a partir do roster, os 2 precisam
    estar no time. Sorteio exclui os 3 starters (voce so leva o que escolheu entre
    eles) e o 6013 (Naruto ja e o friendHelper). Reseta o time (so roda no onboarding)."""
    chosen_id = str(chosen_id)
    user["characters"] = []
    ch = grant(user, chosen_id)
    ch["slot"] = 0
    user["leaderUID"] = ch["uid"]
    user["starterId"] = chosen_id
    # 2 companheiros do trio Konohamaru (Udon/Moegi/Konohamaru) GARANTINDO variedade
    # de tipo: sorteia round-robin por elementType, pegando 1 de cada tipo primeiro,
    # entao a formacao nunca sai toda de um tipo so (ex.: sempre entra o Cure).
    pool = [c for c in TUTORIAL_COMPANIONS if c != chosen_id]
    for i, cid in enumerate(_pick_varied(pool, 2), start=1):
        comp = grant(user, cid)
        comp["slot"] = i
    return user


def _elem_of(cid):
    return (find_entry(str(cid)) or {}).get("elementType") or "?"


def _pick_varied(ids, n):
    """Escolhe n ids maximizando variedade de elementType: agrupa por tipo, embaralha
    dentro e entre tipos, e pega round-robin (1 de cada tipo antes de repetir)."""
    import collections
    by_type = collections.defaultdict(list)
    for cid in ids:
        by_type[_elem_of(cid)].append(cid)
    for lst in by_type.values():
        random.shuffle(lst)
    types = list(by_type.keys())
    random.shuffle(types)
    picked = []
    while len(picked) < n and any(by_type.values()):
        for t in types:
            if by_type[t]:
                picked.append(by_type[t].pop())
                if len(picked) >= n:
                    break
    return picked


def _base_stats(entry):
    """Stats base crus do catalogo (CharacterStats shape), sem crescimento."""
    return statlib.as_character_stats((entry or {}).get("stats", {}))


def char_star(ch, entry):
    """Estrela atual do personagem: usa a salva na instancia, senao a baseStar do catalogo."""
    return ch.get("star") if ch.get("star") is not None else (entry or {}).get("baseStar")


def final_stats(entry, star, level):
    """Atributos finais no (estrela, nivel) pela regra REAL do servidor (stats.py).
    Base vem do stat_rules por id; p/ cartas novas sem base la, usa o stat do catalogo
    como fallback (marcado nao-exato). Ainda sem equip/pet/suit/leader (TODO)."""
    cid = (entry or {}).get("id")
    out, _exato = statlib.compute_final(cid, star, level, fallback_base=(entry or {}).get("stats", {}))
    return statlib.as_character_stats(out)


_EQUIP_ATTR_KEYS = ["attack", "hp", "defense", "precision", "criticalChance", "durability",
                    "evasion", "armorBreak", "armor", "speed", "criticalMultiplier", "cured"]
# baseStats(bonus) -> attributes: SO os aditivos inteiros (MEDIDO no 002, 6 equipamentos:
# os decimais critical/precision/evasion/durability NAO entram em attributes, ficam so em baseStats).
_BONUS_TO_ATTR = {"attackBonus": "attack", "hpBonus": "hp", "defenseBonus": "defense",
                  "armorBonus": "armor", "armorBreakBonus": "armorBreak",
                  "speedBonus": "speed", "curedBonus": "cured"}


def _equip_attributes(base_stats):
    at = {k: 0 for k in _EQUIP_ATTR_KEYS}
    for bk, ak in _BONUS_TO_ATTR.items():
        v = (base_stats or {}).get(bk)
        if v:
            at[ak] = v
    return at


def _full_equipment_dto(inst):
    """UserEquipmentResponse COMPLETO (shape MEDIDO em team/all 002): o cliente monta a
    formacao/roster a partir disso. Dados vem do equipments_catalog (name/type/baseStar/
    stats/upgrades). Sem isso (equipmentUID apontando p/ equipamento incompleto) o cliente
    quebra ao montar o personagem -> formacao nao carrega -> drag pulado."""
    ecat = _equip_cat().get(str(inst["id"])) or {}
    base_stats = ecat.get("stats") or {}
    return {
        "uid": inst["uid"], "id": str(inst["id"]),
        "name": ecat.get("name"), "type": ecat.get("type"),
        "level": int(inst.get("level") or 1), "exp": int(inst.get("exp") or 0),
        "star": str(inst.get("star") or ecat.get("baseStar") or 2),
        "ownerUID": inst.get("ownerUID"),
        "attributes": _equip_attributes(base_stats),
        "runes": [], "unlockedRuneSlots": [],
        "baseStar": int(ecat.get("baseStar") or 2),
        "baseStats": base_stats,
        "upgrades": ecat.get("upgrades") or [],
    }


def _equipments_of(user, ch):
    """Lista UserEquipmentResponse COMPLETA das instancias do personagem, na ordem
    weapon, armor, bandana (team/all 002). Vazio se user None."""
    if user is None:
        return []
    eq = ch.get("equip") or {}
    by_uid = {x["uid"]: x for x in (user.get("equipments") or []) if x.get("ownerUID") == ch["uid"]}
    out = []
    for euid in (eq.get("weapon"), eq.get("armor"), eq.get("bandana")):
        x = by_uid.get(euid)
        if x is not None:
            out.append(_full_equipment_dto(x))
    return out


def _user_character(ch, user=None):
    e = find_entry(ch["id"]) or {"name": ch["id"], "values": {}, "stats": {}}
    star = char_star(ch, e)
    st = final_stats(e, star, ch["level"])
    # equipamentos concedidos: ch["equip"] = {weapon,armor,bandana} UIDs
    eq = ch.get("equip") or {}
    equipment = ({"armorId": eq.get("armor"), "weaponId": eq.get("weapon"), "bandanaId": eq.get("bandana")}
                 if eq else e.get("equipment", {"armorId": None, "weaponId": None, "bandanaId": None}))
    equipments_list = _equipments_of(user, ch)
    return {
        "character": {"uid": ch["uid"], "id": ch["id"], "name": e.get("name", ch["id"]),
                      "elementType": e.get("elementType"),
                      "baseStar": e.get("baseStar"), "estrelas": star, "level": ch["level"], "exp": ch["exp"], "stats": st,
                      "equipmentUID0": eq.get("weapon"), "equipmentUID1": eq.get("armor"), "equipmentUID2": eq.get("bandana"),
                      "suitBonus": e.get("suitBonus", []), "affinityPoints": 0,
                      "equipment": equipment,
                      "values": e.get("values", {"silver": 0, "exp": 0}), "bloqueado": ch["locked"],
                      "equipedSlot": ch["slot"] if ch["slot"] is not None else -1, "petUid": "",
                      "skillLevels": {"MAIN": {"level": 1, "points": 0}, "SPECIAL": {"level": 1, "points": 0},
                                      "PASSIVE": {"level": 1, "points": 0}}},
        "equipments": equipments_list, "finalStats": st, "guildLab": None,
        "progression": {"combatPower": 0, "sellValue": 0, "weightByStar": 0},
        "leaderSkill": None}


@router.get("")                       # List<CharacterCatalogEntry>
def get_catalog():
    return catalog()


@router.get("/team/all")              # GetAllUserCharactersResponse
def team_all(request: Request):
    db = _db(); u = user_of(db, request)
    if u is not None and not u.get("characters"):
        ensure_team(u); _save(db)          # conta sem time -> concede os starters
    chars = (u or {}).get("characters", [])
    return {"success": True, "total": len(chars), "leaderUID": (u or {}).get("leaderUID"),
            "data": [_user_character(c, u) for c in chars]}


@router.post("/team/save")            # SaveTeamFormationResponse
async def team_save(request: Request):
    body = await request.json(); db = _db(); u = user_of(db, request)
    entries = body if isinstance(body, list) else body.get("formation", [])
    if u is not None:
        for c in u.get("characters", []): c["slot"] = None
        for e in entries:
            for c in u.get("characters", []):
                if c["uid"] == e.get("characterUid"): c["slot"] = e.get("slot")
        _save(db)
    return {"success": True, "error": None, "formation": entries, "used": len(entries), "cap": 5, "level": 1}


@router.get("/exp/cost")              # CharacterExpCostResponse
def exp_cost():
    # MEDIDO (conta1_characters_exp_cost): 100 de prata por nivel subido.
    return {"success": True, "silverPerLevelUp": 100, "error": None}


_ITEM_EXP = None


def _item_exp(iid):
    """expValue do item (catalogo oficial). Usado p/ somar exp em exp/add."""
    global _ITEM_EXP
    if _ITEM_EXP is None:
        import json
        from pathlib import Path
        _ITEM_EXP = {}
        try:
            d = json.loads((Path(__file__).parent / "data" / "official" / "bag_items_catalog.json").read_text(encoding="utf-8"))
            for it in (d.get("items") or d):
                _ITEM_EXP[str(it.get("id"))] = int(it.get("expValue") or 0)
        except Exception:
            pass
    return _ITEM_EXP.get(str(iid), 0)


def _char_exp_to_next(level):
    """APROXIMADO (nao medido): exp p/ subir UM nivel de carta. A curva real de EXP de
    carta nao esta na captura (so silverPerLevelUp=100). Marcar e refinar quando capturada."""
    return 100 * int(level)


@router.post("/exp/add")              # AddCharacterExp -> AddCharacterExpResponse
async def exp_add(request: Request):
    """Enhance (passo [63] do tutorial): soma expValue dos itens na carta, sobe nivel
    cobrando 100 de prata/nivel. Curva de exp-por-nivel APROXIMADA (nao medida)."""
    body = await request.json()
    uid = body.get("characterUid") or body.get("characterUID") or body.get("uid")
    items = body.get("items") or []
    db = _db(); u = user_of(db, request)
    fail = {"success": False, "characterUid": uid, "expAdded": 0, "newLevel": 0, "newExp": 0,
            "silverSpent": 0, "currentSilver": 0, "removedEquipmentIds": [], "returnedRunes": [],
            "character": None}
    if u is None:
        return {**fail, "error": "USER_NOT_FOUND"}
    ch = next((c for c in u.get("characters", []) if c["uid"] == uid), None)
    if ch is None:
        return {**fail, "error": "CHARACTER_NOT_FOUND"}
    bag = u.setdefault("bag", {})
    exp_total = 0
    for it in items:
        iid = str(it.get("itemId") or it.get("id") or "")
        qty = int(it.get("quantity") or it.get("amount") or 0)
        have = int(bag.get(iid, 0))
        use = min(have, qty) if have else qty   # consome da bag se houver
        exp_total += _item_exp(iid) * use
        if have:
            bag[iid] = have - use
    level = int(ch.get("level", 1)); exp = int(ch.get("exp", 0)) + exp_total
    silver_spent = 0
    while exp >= _char_exp_to_next(level) and int(u.get("silver", 0)) >= 100:
        exp -= _char_exp_to_next(level); level += 1; silver_spent += 100
        u["silver"] = int(u.get("silver", 0)) - 100
    ch["level"] = level; ch["exp"] = exp
    _save(db)
    # O campo 'character' e do tipo CharacterStateResponse (shape aninhado: stars{}/team{}/
    # flags{}/attributes{}). _user_character devolve o shape ANTIGO achatado (estrelas/stats),
    # que o cliente nao consegue desserializar -> "Erro ao evoluir personagem". Ate termos o
    # CharacterStateResponse completo medido, devolvemos null (o level-up ja persistiu acima;
    # o cliente re-busca via characters/team/all). Isso reproduz o comportamento que funcionava.
    return {"success": True, "characterUid": uid, "expAdded": exp_total, "newLevel": level,
            "newExp": exp, "silverSpent": silver_spent, "currentSilver": int(u.get("silver", 0)),
            "removedEquipmentIds": [], "returnedRunes": [], "error": None,
            "character": None}


def _star_tiers():
    import json
    from pathlib import Path
    p = Path(__file__).parent / "data" / "star_requirements.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("tiers", {})
    except Exception:
        return {}


def _tier_key(star):
    """float da estrela -> chave de tier: 2.0->'2', 2.1->'2+1', 4.2->'4+2'."""
    star = float(star if star is not None else 2)
    whole = int(star); frac = int(round((star - whole) * 10))
    return f"{whole}+{frac}" if frac else str(whole)


def _tier_float(tier):
    """chave de tier -> float: '2+1'->2.1, '3'->3.0."""
    if "+" in str(tier):
        w, f = str(tier).split("+"); return round(float(w) + float(f) / 10.0, 1)
    return float(int(tier))


@router.get("/star/requirements")     # StarUpgradeRequirementsResponse — tiers OFICIAIS (silver+itens por estrela)
def star_requirements():
    import json
    from pathlib import Path
    p = Path(__file__).parent / "data" / "star_requirements.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {"success": True, "tiers": {}, "error": None}


def _star_fail(uid, err, old=0.0):
    return {"success": False, "characterUid": uid, "oldStar": float(old or 0), "newStar": float(old or 0),
            "silverSpent": None, "currentSilver": None, "removedEquipmentIds": [], "returnedRunes": [],
            "error": err, "character": None}


def _sacrifice_uids(raw):
    """3.3.2: UpgradeCharacterStarWithSacrifices(characterUid, List<string> sacrifices).
    Aceita tambem lista de objetos {uid/characterUid} por tolerancia."""
    out = []
    for s in raw or []:
        if isinstance(s, str):
            out.append(s)
        elif isinstance(s, dict):
            for k in ("uid", "characterUid", "characterUID"):
                if s.get(k):
                    out.append(str(s[k]))
                    break
    return out


def _remove_sacrificed(u, chars):
    """Remove os personagens sacrificados. Equipamentos vinculados saem de user["equipments"]
    (runas voltam para a bag), pets sao desequipados, lider/formacoes sao limpos."""
    uids = {c["uid"] for c in chars}
    equip_uids = set()
    for c in chars:
        eq = c.get("equip") or {}
        for v in eq.values():
            if v:
                equip_uids.add(str(v))
    removed_eq, returned = [], {}
    keep_eq = []
    for inst in u.get("equipments") or []:
        if str(inst.get("uid")) in equip_uids or inst.get("ownerUID") in uids:
            removed_eq.append(inst.get("uid"))
            for r in inst.get("runes") or []:
                rid = str(r.get("runeId"))
                returned[rid] = returned.get(rid, 0) + 1
                bag = u.setdefault("bag", {})
                bag[rid] = int(bag.get(rid, 0)) + 1
        else:
            keep_eq.append(inst)
    if "equipments" in u:
        u["equipments"] = keep_eq
    if u.get("leaderUID") in uids:
        u["leaderUID"] = None

    def _clean_team(team):
        if isinstance(team, dict):
            slots = [x for x in (team.get("slots") or []) if x not in uids]
            team["slots"] = slots
            if team.get("leaderUid") in uids:
                team["leaderUid"] = slots[0] if slots else None
        elif isinstance(team, list):
            team[:] = [x for x in team if x not in uids]

    fr = u.get("formations")
    if isinstance(fr, dict):
        for team in fr.values():
            _clean_team(team)
    for single in ("arenaDefense", "ninjaWarFormation"):
        if isinstance(u.get(single), dict):
            _clean_team(u[single])
    # referencias de slot/pet nos personagens restantes
    for c in u.get("characters", []):
        if c.get("petUid") in uids:
            c["petUid"] = None
    u["characters"] = [c for c in u.get("characters", []) if c["uid"] not in uids]
    return removed_eq, [{"itemId": k, "quantity": v} for k, v in returned.items()]


@router.post("/star/upgrade")         # UpgradeCharacterStarWithItems / WithSacrifices -> UpgradeCharacterStarResponse
async def star_upgrade(request: Request):
    """Evolucao de estrela pelos tiers OFICIAIS (data/star_requirements.json):
      - mode 'items': consome silver + itens da bag;
      - mode 'sacrifice': body {characterUid, sacrifices:[characterUid...]} (List<string>, 3.3.2).
        O tier define o requisito (sacrifice.star + qty, ou sacrifice.characterId + qty) e
        eventual item extra (ex.: 4+2 -> 5 pede sacrifice {characterId:6121,qty:1} + item 51).
        Valida: qtd exata, personagem do requisito, nao ser o proprio alvo, nao bloqueado."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    uid = body.get("characterUid") or body.get("characterUID") or body.get("uid")
    db = _db(); u = user_of(db, request)
    if u is None:
        return _star_fail(uid, "USER_NOT_FOUND")
    ch = next((c for c in u.get("characters", []) if c["uid"] == uid), None)
    if ch is None:
        return _star_fail(uid, "CHARACTER_NOT_FOUND")
    entry = find_entry(ch["id"]) or {}
    cur_star = char_star(ch, entry) or 2
    cur_tier = _tier_key(cur_star)
    req = _star_tiers().get(cur_tier)
    if not req or not req.get("next"):
        return _star_fail(uid, "MAX_STAR", old=cur_star)
    mode = req.get("mode")
    silver_cost = int(req.get("silver") or 0)
    need_items = {str(i["id"]): int(i["qty"]) for i in req.get("items", []) or []}
    if mode not in ("items", "sacrifice"):
        return _star_fail(uid, "REQUIRES_SACRIFICE" if "sacrifice" in req else "INVALID_TIER",
                          old=cur_star)
    if mode == "sacrifice":
        sac_req = req.get("sacrifice") or {}
        need_qty = int(sac_req.get("qty") or 0)
        need_star = sac_req.get("star")
        need_cid = sac_req.get("characterId")
        sac_uids = _sacrifice_uids(body.get("sacrifices"))
        if need_qty <= 0 or len(sac_uids) != need_qty or len(set(sac_uids)) != len(sac_uids):
            return _star_fail(uid, "INVALID_SACRIFICE", old=cur_star)
        if uid in sac_uids:
            return _star_fail(uid, "INVALID_SACRIFICE", old=cur_star)
        by_uid = {c["uid"]: c for c in u.get("characters", [])}
        sac_chars = []
        for sid in sac_uids:
            sc = by_uid.get(sid)
            if sc is None:
                return _star_fail(uid, "CHARACTER_NOT_FOUND", old=cur_star)
            if sc.get("locked"):
                return _star_fail(uid, "CHARACTER_LOCKED", old=cur_star)
            se = find_entry(sc["id"]) or {}
            if need_cid is not None:
                if str(sc["id"]) != str(need_cid):
                    return _star_fail(uid, "INVALID_SACRIFICE", old=cur_star)
            elif need_star is not None:
                if _tier_key(char_star(sc, se) or 2) != str(need_star):
                    return _star_fail(uid, "INVALID_SACRIFICE", old=cur_star)
            sac_chars.append(sc)
    if int(u.get("silver") or 0) < silver_cost:
        return _star_fail(uid, "INSUFFICIENT_SILVER", old=cur_star)
    bag = u.setdefault("bag", {})
    for iid, qty in need_items.items():
        if int(bag.get(iid, 0)) < qty:
            return _star_fail(uid, "INSUFFICIENT_ITEMS", old=cur_star)
    # consome silver + itens (+ sacrificios) e sobe o tier
    u["silver"] = int(u.get("silver") or 0) - silver_cost
    for iid, qty in need_items.items():
        bag[iid] = int(bag.get(iid, 0)) - qty
    removed_eq, returned_runes = [], []
    if mode == "sacrifice":
        removed_eq, returned_runes = _remove_sacrificed(u, sac_chars)
    new_star = _tier_float(req["next"])
    ch["star"] = new_star
    _save(db)
    # character e CharacterStateResponse (aninhado); _user_character devolve o shape achatado
    # que o cliente nao desserializa. Devolvemos null ate ter o CharacterStateResponse medido
    # (o upgrade ja persistiu; o cliente re-busca via team/all).
    return {"success": True, "characterUid": uid, "oldStar": float(cur_star), "newStar": new_star,
            "silverSpent": silver_cost, "currentSilver": u["silver"],
            "removedEquipmentIds": removed_eq, "returnedRunes": returned_runes, "error": None,
            "character": None}


@router.post("/decompose-batch")      # DecompositionApi.DecomposeCharactersAsync(ids) -> DecomposeBatchResponse
async def decompose_batch(request: Request):
    """Decomposicao de personagens: quantidade por estrela e item de recompensa NAO
    MEDIDOS (DecomporCharacterRewardCalculator le tabela em runtime; nenhuma captura
    oficial do endpoint). Erro explicito, sem consumir personagem nem inventar reward."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    ids = (body or {}).get("ids") if isinstance(body, dict) else None
    ids = [str(x) for x in ids] if isinstance(ids, list) else []
    return {"success": False, "removedCount": 0, "rewards": [], "updatedResources": {},
            "decomposedIds": [], "goneIds": [], "removedEquipmentIds": [], "partial": False,
            "error": "CHARACTER_DECOMPOSE_REWARD_NOT_MEASURED", "code": None,
            "details": [{"ids": ids}]}


@router.get("/paths")                 # CharacterPathsResponse (caminhos de asset por id; vazio = cliente usa os locais)
def paths():
    return {"success": True, "paths": {}, "error": None}


@router.get("/stat-rules")            # CharacterStatRulesResponse — REGRAS REAIS do servidor original
def stat_rules():
    import json
    from pathlib import Path
    p = Path(__file__).parent / "data" / "stat_rules.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {"stars": [], "growth": [], "characters": []}


@router.get("/likes/counts")
def likes_counts():
    return {"success": True, "data": {}}


@router.get("/likes/my")
def likes_my():
    return {"success": True, "data": []}


@router.get("/base-info/{user_id}/{uid}")   # CharacterBaseInfoResponse
def base_info(user_id: str, uid: str):
    db = _db()
    for u in db["users"].values():
        for c in u.get("characters", []):
            if c["uid"] == uid:
                return {"success": True, "id": c["id"], "estrelas": None, "exp": c["exp"], "error": None}
    return {"success": False, "id": None, "estrelas": None, "exp": 0, "error": "NOT_FOUND"}


@router.post("/{uid}/lock")           # CharacterLockResponse
async def lock(uid: str, request: Request):
    body = await request.json(); db = _db(); u = user_of(db, request)
    for c in (u or {}).get("characters", []):
        if c["uid"] == uid:
            c["locked"] = bool(body.get("locked")); _save(db)
            return {"success": True, "isLocked": c["locked"], "error": None}
    return {"success": False, "isLocked": False, "error": "NOT_FOUND"}


@router.post("/sell/preview")         # CharacterSellPreviewResponse (silver = values.silver do catalogo)
async def sell_preview(request: Request):
    body = await request.json(); db = _db(); u = user_of(db, request); chars = []
    for cid in body.get("characterIds", []):
        c = next((x for x in (u or {}).get("characters", []) if x["uid"] == cid), None)
        v = ((find_entry(c["id"]) or {}).get("values") or {}).get("silver", 0) if c else 0
        chars.append({"characterId": cid, "silverValue": v})
    return {"success": True, "data": {"silverPreview": sum(x["silverValue"] for x in chars), "characters": chars,
            "maxBatchSize": 50}, "error": None, "code": None, "message": None}


@router.post("/sell")                 # CharacterSellResponse
async def sell(request: Request):
    body = await request.json(); db = _db(); u = user_of(db, request); sold = []; silver = 0
    if u is not None:
        keep = []
        for c in u.get("characters", []):
            if c["uid"] in body.get("characterIds", []) and not c["locked"]:
                sold.append(c["uid"]); silver += ((find_entry(c["id"]) or {}).get("values") or {}).get("silver", 0)
            else:
                keep.append(c)
        u["characters"] = keep; u["silver"] = u.get("silver", 0) + silver; _save(db)
    return {"success": True, "data": {"silverAdded": silver, "currentSilver": (u or {}).get("silver", 0),
            "soldCharacters": sold, "removedEquipmentIds": [], "returnedRunes": []}, "error": None, "code": None, "message": None}
