"""Rotas characters/* (CharacterApi). Campos de resposta medidos em dump.cs.

DADOS: data/characters_catalog.json comeca VAZIO (nao ha dados de cartas no APK; vem
do servidor original). Formato de cada entrada = CharacterCatalogEntry:
  {"id": "...", "name": "...", "stats": {hp, attack, defense, speed, armor, armorBreak,
   criticalChance, criticalDamage, durabilityChance, evasionChance, precisionChance, cured},
   "values": {"silver": 0, "exp": 0}}
FORMULAS (nivel -> atributos, custo de exp, estrelas) sao DESCONHECIDAS: aqui os stats
finais = stats base do catalogo (placeholder), custos = 0. Marcado como nao calibrado.
Implementado e VALIDADO vs capturas: exp/add (curva ExpSystem base300 mult1.028, silver
100/nivel, cap por estrela), star/upgrade (tiers star_requirements, silver medido), decompose-batch
(item 50 por estrela; refund de investimento ainda aproximado). Pendente: skill/train.
"""
import json, uuid, random
from pathlib import Path
from fastapi import APIRouter, Request
import stats as statlib
import equipment as equipmod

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
    ch = {"uid": str(uuid.uuid4()), "id": str(char_id), "level": 1, "exp": 0, "expCum": True,
          "locked": False, "slot": None}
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
    # estrelas em formato VISUAL (2, 2+1, 4+2) — o cliente faz float.Parse/FromVisual
    # nesse campo (Personagem..ctor(dto) @0x28cf344 -> helper @0x28cf9ec).
    star_s = _tier_key(star) if star is not None else "2"
    eq = ch.get("equip") or {}
    by_uid = {x["uid"]: x for x in (user.get("equipments") or []) if x.get("ownerUID") == ch["uid"]}
    equipments = []
    for euid in (eq.get("weapon"), eq.get("armor"), eq.get("bandana")):
        x = by_uid.get(euid)
        if x is not None:
            equipments.append({"exp": int(x.get("exp") or 0), "id": str(x["id"]),
                               "star": _tier_key(x.get("star") or _equip_base_star(x["id"])),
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
    # Slots MEDIDOS do oficial (027 team/save): starter 0 + companheiros 1 e 4 -> deixa o
    # slot 2 (fila da FRENTE) LIVRE. A carta do sorteio entra ali (frente), e o DragHint do
    # tutorial pede pra arrasta-la pra fila de TRAS. Se os 3 ficassem em 0,1,2 (frente cheia),
    # a carta cairia atras e o drag guiado nao ativa.
    _COMP_SLOTS = [1, 4]
    for cid, slot in zip(_pick_varied(pool, 2), _COMP_SLOTS):
        comp = grant(user, cid)
        comp["slot"] = slot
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


def _user_character(ch, user=None):
    """UserCharacterResponse 3.3.2: {character:UserCharacterData, equipments:[UserEquipmentResponse],
    finalStats:CharacterStatsData, guildLab, progression:CharacterProgressionResponse, leaderSkill}.
    character.exp = exp TOTAL CUMULATIVO (SetExp); character.estrelas = formato visual."""
    e = find_entry(ch["id"]) or {"name": ch["id"], "values": {}, "stats": {}}
    star = char_star(ch, e)
    st = final_stats(e, star, ch["level"])
    # equipamentos concedidos no saque (pack4): ch["equip"] = {armor,weapon,bandana} UIDs
    eq = ch.get("equip") or {}
    equipment = ({"armorId": eq.get("armor"), "weaponId": eq.get("weapon"), "bandanaId": eq.get("bandana")}
                 if eq else e.get("equipment", {"armorId": None, "weaponId": None, "bandanaId": None}))
    eq_list = []
    if user is not None:
        by_uid = {str(x.get("uid")): x for x in (user.get("equipments") or [])}
        for key in ("weapon", "armor", "bandana"):
            inst = by_uid.get(str(eq.get(key)))
            if inst is not None:
                eq_list.append(equipmod._equip_dto(inst))
    try:
        base_star = int(float(e.get("baseStar") or 2))
    except Exception:
        base_star = 2
    return {
        "character": {"uid": ch["uid"], "id": ch["id"], "name": e.get("name", ch["id"]),
                      "elementType": e.get("elementType"),
                      "baseStar": base_star, "estrelas": _tier_key(star) if star is not None else "2",
                      "level": ch["level"], "exp": int(ch.get("exp") or 0), "stats": st,
                      "suitBonus": e.get("suitBonus", []), "affinityPoints": 0,
                      "equipment": equipment,
                      "values": e.get("values", {"silver": 0, "exp": 0}), "bloqueado": ch["locked"],
                      "equipedSlot": ch["slot"] if ch["slot"] is not None else -1, "petUid": None,
                      "skillLevels": {"MAIN": {"level": 1, "points": 0}, "SPECIAL": {"level": 1, "points": 0},
                                      "PASSIVE": {"level": 1, "points": 0}}},
        "equipments": eq_list, "finalStats": st, "guildLab": None,
        "progression": {"combatPower": 0, "sellValue": equipmod._sell_value(e, star, ch["level"]),
                        "weightByStar": 0},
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
    """Exp para subir do nivel `level` ao seguinte — MESMA curva do equipamento
    (CharacterExpSystem.GetLevelWithExp @0x2667b58 -> ExpSystem<>.GetExpForLevelUlong
    @0x4005314; ver equipment._equip_exp_for_level)."""
    return equipmod._equip_exp_for_level(int(level))


def _sacrifice_exp(entry, star, level):
    """Exp de sacrificio de personagem (Personagem.get_ExpConsumiveis @0x28ce338):
    int(values.exp * (1 + 0.1*(Nivel-1)) * starPowerBonus). values.exp do catalogo;
    starPowerBonus da tabela StarUtils.characterStars (_CHAR_STARS)."""
    values = (entry or {}).get("values") or {}
    base = float(values.get("exp") or 0)
    pb = (equipmod._CHAR_STARS.get(_tier_key(star)) or (0, 1.0, 0))[1]
    return int(base * (1.0 + 0.1 * (int(level) - 1)) * float(pb))


@router.post("/exp/add")              # AddCharacterExp -> AddCharacterExpResponse (tipo 4321)
async def exp_add(request: Request):
    """Enhance (passo [63] do tutorial). items:[{itemId,quantity,type}]:
      - FOOD: expValue do item na bag (catalogo oficial);
      - CHARACTER: itemId = UID de personagem sacrificado; exp = ExpConsumiveis
        (values.exp * (1+0.1*(nivel-1)) * powerBonus); o sacrificado e removido
        (_remove_sacrificed: equipamentos removidos, runas voltam, formacoes limpas).
    Curva de nivel = ExpSystem<>.GetExpForLevelUlong (a mesma do equipamento); ch['exp']
    e exp TOTAL CUMULATIVO (SetExp @0x4004ef4); custo 100 prata/nivel. Cliente le
    expAdded/character(CharacterStateResponse)/silverSpent/currentSilver/removedEquipmentIds/
    returnedRunes (<ExecutarEvolucao>d__63.MoveNext @0x299896c)."""
    body = await request.json()
    uid = body.get("characterUid") or body.get("characterUID") or body.get("uid")
    items = body.get("items") or []
    db = _db(); u = user_of(db, request)
    fail = {"success": False, "characterUid": uid, "expAdded": 0, "newLevel": 0, "newExp": 0,
            "silverSpent": 0, "currentSilver": 0, "removedEquipmentIds": [], "returnedRunes": [],
            "character": None}
    if u is None:
        return {**fail, "error": "USER_NOT_FOUND"}
    chars = u.get("characters", []) or []
    ch = next((c for c in chars if c["uid"] == uid), None)
    if ch is None:
        return {**fail, "error": "CHARACTER_NOT_FOUND"}
    bag = u.setdefault("bag", {})
    exp_gain = 0
    sac_uids = []
    food_uses = []
    for it in items:
        iid = str(it.get("itemId") or it.get("id") or "")
        typ = str(it.get("type") or "FOOD").upper()
        qty = int(it.get("quantity") or it.get("amount") or 0)
        if typ == "CHARACTER":
            if not iid or iid == uid or iid in sac_uids:
                return {**fail, "error": "INVALID_SACRIFICE"}
            sc = next((c for c in chars if c["uid"] == iid), None)
            if sc is None:
                return {**fail, "error": "CHARACTER_NOT_FOUND"}
            if sc.get("locked"):
                return {**fail, "error": "CHARACTER_LOCKED"}
            se = find_entry(sc["id"]) or {}
            exp_gain += _sacrifice_exp(se, char_star(sc, se), int(sc.get("level") or 1))
            sac_uids.append(iid)
            continue
        have = int(bag.get(iid, 0))
        use = min(have, qty) if have else qty   # consome da bag se houver
        exp_gain += _item_exp(iid) * use
        food_uses.append((iid, use, have))
    # so consome a bag depois de validar todos os itens (erro nao deixa estado parcial)
    for iid, use, have in food_uses:
        if have:
            bag[iid] = max(0, int(bag.get(iid, 0)) - use)

    removed_eq, returned_runes = [], []
    if sac_uids:
        sac_set = set(sac_uids)
        sac_chars = [c for c in chars if c["uid"] in sac_set]
        removed_eq, returned_runes = _remove_sacrificed(u, sac_chars)

    e = find_entry(ch["id"]) or {}
    star = char_star(ch, e)
    max_level = (equipmod._CHAR_STARS.get(_tier_key(star)) or (100, 1.0, 0))[0]
    old_level = int(ch.get("level") or 1)
    old_total = int(ch.get("exp") or 0)               # exp TOTAL CUMULATIVO
    cap_total = equipmod._equip_total_exp_for_level(max_level)
    new_total = old_total + exp_gain
    if new_total > cap_total:
        new_total = cap_total
    new_level = equipmod._equipment_level_for_exp(new_total, max_level)
    if new_level < old_level:
        new_level = old_level
    silver_spent = (new_level - old_level) * 100       # MEDIDO: 100 prata por nivel subido
    silver_have = int(u.get("silver") or 0)
    if silver_spent > silver_have:
        allowed = silver_have // 100
        new_level = old_level + allowed
        silver_spent = allowed * 100
        if new_level < max_level:
            lim = equipmod._equip_total_exp_for_level(new_level + 1) - 1
            if new_total > lim:
                new_total = lim
    u["silver"] = silver_have - silver_spent
    exp_added = new_total - old_total
    if exp_added < 0:
        exp_added = 0
    ch["level"] = new_level
    ch["exp"] = new_total
    ch["expCum"] = True
    _save(db)
    new_exp = int(new_total - equipmod._equip_total_exp_for_level(new_level))
    return {"success": True, "characterUid": uid, "expAdded": exp_added, "newLevel": new_level,
            "newExp": new_exp, "silverSpent": silver_spent,
            "currentSilver": int(u.get("silver") or 0),
            "removedEquipmentIds": removed_eq, "returnedRunes": returned_runes, "error": None,
            "character": equipmod._char_state(u, ch)}


def _star_tiers():
    import json
    from pathlib import Path
    p = Path(__file__).parent / "data" / "star_requirements.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("tiers", {})
    except Exception:
        return {}


def _tier_key(star):
    """float/str da estrela -> chave de tier: 2.0->'2', 2.1->'2+1', '4+2'->'4+2'."""
    s = str(star if star is not None else 2)
    if "+" in s:
        return s
    star = float(s)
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
    # character = CharacterStateResponse completo (3.3.2): o cliente aplica via
    # Personagem.AplicarConsolidatedState (attributes.final + progression.sellValue).
    return {"success": True, "characterUid": uid, "oldStar": float(cur_star), "newStar": new_star,
            "silverSpent": silver_cost, "currentSilver": u["silver"],
            "removedEquipmentIds": removed_eq, "returnedRunes": returned_runes, "error": None,
            "character": equipmod._char_state(u, ch)}


def _decompose_cfg():
    try:
        return json.loads((BASE / "data" / "official" / "character_decompose.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _clone_amount(star, by_star):
    """CloneRewardUtils.GetCloneReward MEDIDO: clone = base(estrela inteira) + sub-estrela.
    Medido parte5: 4.0->2, 4.1->3, 4.2->4 (+1 por sub-estrela); bases 2->0,3->1,4->2,5->15,6->160.
    Aceita "4", "4.2" e "4+2". Fora do medido -> clamp da base p/ vizinho + sub-estrela."""
    ss = str(star).replace("+", ".")
    try:
        full = int(float(ss))
        sub = int(round((float(ss) - full) * 10))
    except (TypeError, ValueError):
        return 0, False
    if full < 4:                 # MEDIDO parte6: 2.1 -> 0 (sub-estrela so conta de 4* pra cima)
        sub = 0
    if str(full) in by_star:
        return int(by_star[str(full)]) + sub, True
    known = sorted(int(k) for k in by_star)
    if not known:
        return 0, False
    lo = [k for k in known if k <= full]
    use = lo[-1] if lo else known[0]        # clamp da base p/ baixo + sub-estrela
    return int(by_star[str(use)]) + sub, False


@router.post("/decompose-batch")      # DecompositionApi.DecomposeCharactersAsync(ids) -> DecomposeBatchResponse
async def decompose_batch(request: Request):
    """Decomposicao de personagens. Recompensa = item 50 (clone), quantidade por estrela
    MEDIDA de capturas oficiais (2->0,3->1,4->2,5->15); 1 e 6+ clampados ao vizinho medido.
    Personagem equipado nao pode ser decomposto (ITEM_EQUIPPED, medido captura 033)."""
    from main import load, save
    from common import find_user_loose, bag_add, bag_count
    try:
        body = await request.json()
    except Exception:
        body = {}
    ids = (body or {}).get("ids") if isinstance(body, dict) else None
    ids = [str(x) for x in ids] if isinstance(ids, list) else []

    def _fail(err, msg=None):
        out = {"success": False, "removedCount": 0, "rewards": [], "updatedResources": {},
               "decomposedIds": [], "goneIds": [], "removedEquipmentIds": [], "partial": False,
               "error": err, "code": None, "details": [{"ids": ids}]}
        if msg:
            out["message"] = msg
        return out

    if not ids:
        return _fail("VALIDATION_ERROR")
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return _fail("USER_NOT_FOUND")

    chars_by_uid = {c["uid"]: c for c in u.get("characters", [])}
    targets = []
    for cid in ids:
        ch = chars_by_uid.get(cid)
        if ch is None:
            return _fail("CHARACTER_NOT_FOUND", f"Personagem nao encontrado: {cid}")
        if ch.get("slot") is not None:
            return _fail("ITEM_EQUIPPED", f"Personagem equipado nao pode ser decomposto: {cid}")
        targets.append(ch)

    cfg = _decompose_cfg()
    by_star = cfg.get("byStar") or {}
    reward_item = str(cfg.get("rewardItemId") or "50")

    total = 0
    for ch in targets:
        entry = find_entry(str(ch.get("id")))
        amt, _exact = _clone_amount(char_star(ch, entry), by_star)
        total += amt

    removed_eq, _returned = _remove_sacrificed(u, targets)
    if total > 0:
        bag_add(u, reward_item, total)
    save(db)

    new_total = bag_count(u, reward_item)
    return {"success": True, "removedCount": len(targets),
            "rewards": [{"type": "item", "id": reward_item, "amount": total}],
            "updatedResources": {f"mochilaItem{reward_item}": new_total},
            "decomposedIds": [c["uid"] for c in targets], "goneIds": [],
            "removedEquipmentIds": removed_eq, "partial": False, "error": None}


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
                e = find_entry(c["id"]) or {}
                star = char_star(c, e)
                return {"success": True, "id": c["id"],
                        "estrelas": _tier_key(star) if star is not None else "2",
                        "exp": int(c.get("exp") or 0), "error": None}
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
    removed_eq, returned = [], []
    if u is not None:
        ids = set(body.get("characterIds", []) or [])
        sold_chars = []
        for c in u.get("characters", []):
            if c["uid"] in ids and not c["locked"]:
                sold_chars.append(c)
                sold.append(c["uid"])
                silver += int(((find_entry(c["id"]) or {}).get("values") or {}).get("silver", 0) or 0)
        if sold_chars:
            removed_eq, returned = _remove_sacrificed(u, sold_chars)   # equipamentos/runas/leader
        u["silver"] = int(u.get("silver", 0)) + silver; _save(db)
    return {"success": True, "data": {"silverAdded": silver, "currentSilver": (u or {}).get("silver", 0),
            "soldCharacters": sold, "removedEquipmentIds": removed_eq, "returnedRunes": returned},
            "error": None, "code": None, "message": None}


# ---- characters/skill/train MEDIDO (parte4) ------------------------------------
import json as _sk_json
import random as _sk_random
from pathlib import Path as _sk_P
try:
    _SKILL_CFG = _sk_json.loads((_sk_P(__file__).parent / "data" / "official" / "skill_train.json").read_text(encoding="utf-8"))
except Exception:
    _SKILL_CFG = {}


def _skill_roll_multiplier():
    chances = (_SKILL_CFG.get("config") or {}).get("chances") or [{"multiplier": 1, "chance": 1.0}]
    r = _sk_random.random()
    acc = 0.0
    for c in chances:
        acc += float(c.get("chance") or 0)
        if r <= acc:
            return int(c.get("multiplier") or 1)
    return int(chances[-1].get("multiplier") or 1)


@router.post("/skill/train")      # TrainSkillAsync (MEDIDO: pointsPerLevel + chances)
async def skill_train(request: Request):
    """MEDIDO parte4: consome itemId x amount; cada item rola um multiplicador (1/2/5 por
    chance 0.6/0.3/0.1) e soma basePoints*mult; sobe nivel pela curva pointsPerLevel (maxLevel 12).
    basePoints por item medido: 3047->175 (1 amostra); outros itens usam 175 (flag)."""
    from main import load, save
    from common import find_user_loose, bag_count, bag_take
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    cuid = str(body.get("characterUid") or "")
    role = str(body.get("role") or "MAIN")
    item_id = str(body.get("itemId") or "")
    try:
        amount = int(body.get("amount") or 1)
    except (TypeError, ValueError):
        amount = 1
    cfg = _SKILL_CFG.get("config") or {}
    ppl = cfg.get("pointsPerLevel") or {}
    max_level = int(cfg.get("maxLevel") or 12)
    base = int((_SKILL_CFG.get("basePointsByItem") or {}).get(item_id) or 175)

    db = load(); u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    ch = next((c for c in u.get("characters", []) if c.get("uid") == cuid), None)
    if ch is None:
        return {"success": False, "error": "CHARACTER_NOT_FOUND"}
    if amount < 1 or not item_id:
        return {"success": False, "error": "VALIDATION_ERROR"}
    if bag_count(u, item_id) < amount:
        return {"success": False, "error": "INSUFFICIENT_ITEMS"}

    skills = ch.setdefault("skills", {})
    st = skills.setdefault(role, {"level": 1, "points": 0})
    prev_level = int(st.get("level") or 1)
    rolls = []
    added = 0
    for _ in range(amount):
        mult = _skill_roll_multiplier()
        pts = base * mult
        rolls.append({"multiplier": mult, "points": pts})
        added += pts
    bag_take(u, item_id, amount)
    st["points"] = int(st.get("points") or 0) + added
    leveled = False
    while st["level"] < max_level and st["points"] >= int(ppl.get(str(st["level"]), 10 ** 12)):
        st["points"] -= int(ppl[str(st["level"])])
        st["level"] += 1
        leveled = True
    req_now = int(ppl.get(str(st["level"]), 0))
    save(db)
    return {"success": True, "characterUid": cuid, "role": role, "itemId": item_id,
            "itemsConsumed": amount, "remainingQuantity": bag_count(u, item_id),
            "rolls": rolls, "pointsAdded": added, "previousLevel": prev_level,
            "level": st["level"], "points": st["points"], "pointsRequired": req_now,
            "leveled": leveled}
