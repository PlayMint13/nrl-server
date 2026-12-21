"""ProfileApi (3.3.2, shapes medidos no metadata; TODOS os DTOs usam auto-properties
-> JSON em PascalCase, ex.: <Success>k__BackingField -> "Success"):
  GET  /api/profile/code              -> PlayerCodeResponse {Success, Code, Error}
  GET  /api/profile/nick              -> MyNickResponse {Success, Nickname, NickColor, Error}
  GET  /api/profile/growth            -> GrowthResponse {Success, Error, Cards, ServerId, Nickname}
  GET  /api/profile/badges            -> BadgesResponse {Success, Error, Badges}
  GET  /api/profile/skins             -> SkinsStateResponse {Success, Error, Data{Equipped, Skins}}
  POST /api/profile/skins             body {characterId, skinId} -> EquipSkinResponse
  GET  /api/profile/customization     -> CustomizationPanelResponse
  POST /api/profile/customization     body {type, itemId} -> EquipCustomizationResponse
  POST /api/profile/title             body {title} -> SetProfileTitleResponse
  POST /api/profile/challenges        body {autoAccept} -> SetAutoAcceptChallengesResponse
  POST /api/profile/guild-war         body {available} -> SetGuildWarAvailabilityResponse
  GET  /api/profile/birthday          -> BirthdayResponse
  POST /api/profile/birthday          body {Birthday:{Month,Day}} (ou {month,day}) -> BirthdayResponse
  POST /api/profile/showcase          body {teamUids:[], petUid} -> SetProfileShowcaseResponse
  GET  /api/profile/home-pets         -> HomePetsResponse
  POST /api/profile/home-pets         body {petId, name} -> SetHomePetNameResponse
  POST /api/profile/home-pets/selected body {petId} -> SelectHomePetResponse

DADOS MEDIDOS: nick/nickColor, nivel, personagens/pets do usuario; DTOs do metadata.
NAO MEDIDO (sem inventar dados de jogo): catalogo de badges, skins, itens de customizacao,
  titulos, feed de growth, conquistas. Listas ficam vazias e equipar item inexistente
  retorna erro explicito.
"""
import hashlib
from fastapi import APIRouter, Request
from common import find_user_loose

router = APIRouter(prefix="/api/profile")
_CUST_TYPES = {"Frame", "Avatar", "Image", "Banner", "Aura", "VipBadge"}


def _player_code(u):
    """Codigo de jogador: formato oficial NAO MEDIDO; gerado deterministico por conta
    e persistido em user["playerCode"]."""
    u = u or {}
    code = u.get("playerCode")
    if not code:
        seed = str(u.get("userId") or u.get("accountUserId") or "anon")
        code = "NRL" + hashlib.sha1(seed.encode("utf-8")).hexdigest()[:7].upper()
        if u:
            u["playerCode"] = code
    return code


def _equipped(u):
    eq = (u or {}).get("customization") or {}
    return {"Frame": eq.get("Frame", ""), "Avatar": eq.get("Avatar", ""),
            "Image": eq.get("Image", ""), "Banner": eq.get("Banner", ""),
            "Aura": eq.get("Aura", ""), "VipBadge": bool(eq.get("VipBadge", False))}


def _showcase(u):
    state = (u or {}).get("showcase") or {}
    chars = {c["uid"]: c for c in (u or {}).get("characters", [])}
    pets = {p.get("petUID"): p for p in (u or {}).get("pets", [])}
    team = []
    for uid in state.get("teamUids") or []:
        c = chars.get(uid)
        if c is None:
            continue
        team.append({"Uid": c["uid"], "Id": c["id"],
                     "Star": str(c.get("star") if c.get("star") is not None else ""),
                     "Level": int(c.get("level") or 1)})
    pet = None
    p = pets.get(state.get("petUid"))
    if p is not None:
        pet = {"Uid": p["petUID"], "Id": p["petID"], "Nickname": p.get("nickname") or ""}
    return {"Team": team, "Pet": pet}


@router.get("/code")                       # GetMyPlayerCodeAsync
def profile_code(request: Request):
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"Success": False, "Code": None, "Error": "USER_NOT_FOUND"}
    code = _player_code(u)
    save(db)
    return {"Success": True, "Code": code, "Error": None}


@router.get("/nick")                       # GetMyNickAsync
def profile_nick(request: Request):
    from main import load
    u = find_user_loose(load(), request) or {}
    return {"Success": True, "Nickname": u.get("nickname") or "",
            "NickColor": u.get("nickColor") or "#FFFFFF", "Error": None}


@router.get("/growth")                     # GetGrowthAsync
def profile_growth(request: Request):
    from main import load, SERVER_ID
    u = find_user_loose(load(), request) or {}
    # feed de novidades do servidor nao tem config medida -> lista vazia
    return {"Success": True, "Error": None, "Cards": [], "ServerId": SERVER_ID,
            "Nickname": u.get("nickname") or ""}


@router.get("/badges")                     # GetBadgesAsync
def profile_badges():
    return {"Success": True, "Error": None, "Badges": []}


@router.get("/skins")                      # GetSkinsAsync
def profile_skins(request: Request):
    from main import load
    u = find_user_loose(load(), request) or {}
    return {"Success": True, "Error": None,
            "Data": {"Equipped": dict(u.get("skinsEquipped") or {}), "Skins": []}}


@router.post("/skins")                     # EquipSkinAsync(characterId, skinId)
async def profile_equip_skin(request: Request):
    from main import load
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    char_id = str(body.get("characterId") or body.get("CharacterId") or "")
    skin_id = str(body.get("skinId") or body.get("SkinId") or "")
    u = find_user_loose(load(), request) or {}
    equipped = dict(u.get("skinsEquipped") or {})
    if not skin_id:
        if char_id:
            equipped.pop(char_id, None)
            return {"Success": True, "Error": None, "Equipped": equipped}
        return {"Success": False, "Error": "VALIDATION_ERROR", "Equipped": equipped}
    # catalogo de skins nao medido: nenhuma skin e possuida
    return {"Success": False, "Error": "SKIN_NOT_OWNED", "Equipped": equipped}


def _customization_payload(u):
    return {"Success": True, "Error": None, "Equipped": _equipped(u),
            "Title": (u or {}).get("profileTitle") or "",
            "LikesCount": int((u or {}).get("likesCount") or 0),
            "Level": int((u or {}).get("nivel") or 1),
            "GuildName": (u or {}).get("guildName") or "",
            "GuildWarTitle": {"Role": "", "Tier": 0},
            "GuildWarRank": {"Rank": "", "Tier": 0},
            "PlayerCode": _player_code(u), "Items": [],
            "Showcase": _showcase(u)}


@router.get("/customization")              # GetCustomizationAsync
def profile_customization(request: Request):
    from main import load
    u = find_user_loose(load(), request) or {}
    return _customization_payload(u)


@router.post("/customization")             # EquipCustomizationAsync(type, itemId)
async def profile_equip_customization(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    ctype = str(body.get("type") or body.get("Type") or "")
    item_id = str(body.get("itemId") or body.get("ItemId") or "")
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"Success": False, "Error": "USER_NOT_FOUND", "Equipped": _equipped(None)}
    if ctype not in _CUST_TYPES:
        return {"Success": False, "Error": "INVALID_TYPE", "Equipped": _equipped(u)}
    if item_id:
        # catalogo de customizacao nao medido -> nenhum item possuido
        return {"Success": False, "Error": "CUSTOMIZATION_ITEM_NOT_OWNED",
                "Equipped": _equipped(u)}
    eq_state = u.setdefault("customization", {})
    eq_state[ctype] = False if ctype == "VipBadge" else ""
    save(db)
    return {"Success": True, "Error": None, "Equipped": _equipped(u)}


@router.post("/title")                     # SetTitleAsync(title)
async def profile_set_title(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    title = body.get("title", body.get("Title"))
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"Success": False, "Error": "USER_NOT_FOUND", "Title": None}
    u["profileTitle"] = "" if title is None else str(title)
    save(db)
    return {"Success": True, "Error": None, "Title": u["profileTitle"]}


@router.post("/challenges")                # SetAutoAcceptChallengesAsync(autoAccept)
async def profile_auto_accept(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    val = bool(body.get("autoAccept", body.get("AutoAccept", False)))
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"Success": False, "Error": "USER_NOT_FOUND", "AutoAccept": False}
    u["autoAcceptChallenges"] = val
    save(db)
    return {"Success": True, "Error": None, "AutoAccept": val}


@router.post("/guild-war")                 # SetGuildWarAvailabilityAsync(available)
async def profile_guild_war(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    val = bool(body.get("available", body.get("Available", False)))
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"Success": False, "Error": "USER_NOT_FOUND", "Available": False}
    u["guildWarAvailable"] = val
    save(db)
    return {"Success": True, "Error": None, "Available": val}


def _birthday(u):
    b = (u or {}).get("birthday") or {}
    return {"Month": int(b.get("month") or b.get("Month") or 0),
            "Day": int(b.get("day") or b.get("Day") or 0)}


@router.get("/birthday")                   # GetBirthdayAsync
def profile_get_birthday(request: Request):
    from main import load
    u = find_user_loose(load(), request) or {}
    return {"Success": True, "Error": None, "Birthday": _birthday(u)}


@router.post("/birthday")                  # SetBirthdayAsync(BirthdayDto)
async def profile_set_birthday(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    b = body.get("Birthday") if isinstance(body.get("Birthday"), dict) else \
        (body.get("birthday") if isinstance(body.get("birthday"), dict) else body)
    try:
        month = int(b.get("Month", b.get("month", 0)) or 0)
        day = int(b.get("Day", b.get("day", 0)) or 0)
    except Exception:
        month, day = 0, 0
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return {"Success": False, "Error": "INVALID_BIRTHDAY",
                "Birthday": {"Month": month, "Day": day}}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"Success": False, "Error": "USER_NOT_FOUND",
                "Birthday": {"Month": month, "Day": day}}
    u["birthday"] = {"month": month, "day": day}
    save(db)
    return {"Success": True, "Error": None, "Birthday": {"Month": month, "Day": day}}


@router.post("/showcase")                  # SetShowcaseAsync(teamUids, petUid)
async def profile_set_showcase(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    raw_team = body.get("teamUids", body.get("TeamUids"))
    team_uids = [str(x) for x in raw_team] if isinstance(raw_team, list) else []
    pet_uid = body.get("petUid", body.get("PetUid"))
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"Success": False, "Error": "USER_NOT_FOUND", "Showcase": _showcase(None)}
    owned_chars = {c["uid"] for c in u.get("characters", [])}
    owned_pets = {p.get("petUID") for p in u.get("pets", [])}
    if any(uid not in owned_chars for uid in team_uids):
        return {"Success": False, "Error": "CHARACTER_NOT_FOUND", "Showcase": _showcase(u)}
    if pet_uid not in (None, "") and str(pet_uid) not in owned_pets:
        return {"Success": False, "Error": "PET_NOT_FOUND", "Showcase": _showcase(u)}
    u["showcase"] = {"teamUids": team_uids,
                     "petUid": str(pet_uid) if pet_uid not in (None, "") else None}
    save(db)
    return {"Success": True, "Error": None, "Showcase": _showcase(u)}


def _home_pets(u):
    out = []
    for p in (u or {}).get("homePets") or []:
        out.append({"PetId": str(p.get("petId") or ""),
                    "Name": p.get("name") or "",
                    "AdoptedAtMs": p.get("adoptedAtMs")})
    return out


@router.get("/home-pets")                  # GetHomePetsAsync
def profile_home_pets(request: Request):
    from main import load
    u = find_user_loose(load(), request) or {}
    return {"Success": True, "Error": None, "Pets": _home_pets(u),
            "SelectedPetId": (u.get("homePetSelected") or None)}


@router.post("/home-pets")                 # SetHomePetNameAsync(petId, name)
async def profile_home_pet_name(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    pet_id = str(body.get("petId") or body.get("PetId") or "")
    name = body.get("name", body.get("Name"))
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"Success": False, "Error": "USER_NOT_FOUND", "Pet": None}
    pets = u.setdefault("homePets", [])
    pet = next((p for p in pets if str(p.get("petId")) == pet_id), None)
    if pet is None:
        return {"Success": False, "Error": "PET_NOT_FOUND", "Pet": None}
    pet["name"] = "" if name is None else str(name)
    save(db)
    return {"Success": True, "Error": None,
            "Pet": {"PetId": str(pet.get("petId")), "Name": pet.get("name") or "",
                    "AdoptedAtMs": pet.get("adoptedAtMs")}}


@router.post("/home-pets/selected")        # SelectHomePetAsync(petId)
async def profile_select_home_pet(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    pet_id = str(body.get("petId", body.get("PetId")) or "")
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"Success": False, "Error": "USER_NOT_FOUND", "SelectedPetId": None}
    if pet_id:
        if not any(str(p.get("petId")) == pet_id for p in (u.get("homePets") or [])):
            return {"Success": False, "Error": "PET_NOT_FOUND",
                    "SelectedPetId": u.get("homePetSelected")}
    u["homePetSelected"] = pet_id or None
    save(db)
    return {"Success": True, "Error": None, "SelectedPetId": u["homePetSelected"]}
