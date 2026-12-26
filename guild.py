"""GuildApi (Aldeia/Guilda) MEDIDO das capturas parte5 (bloco guilda, 90 capturas).

Config MEDIDO verbatim em data/official/guild_config.json (levels/emblems/facilities/
contributionLevels/labBuffs/altars). Custos MEDIDOS:
  - criar guilda: silver 1.000.000 ou gold 1.000
  - elevar guilda: elevateCost (fortuna) por nivel (config.levels)
  - doar: silver/100 -> fortuna (MEDIDO: 1000 silver -> 10 fortuna). gold NAO medido.
  - elevar facility: config.facilities[f].levels[].elevateCost (fortuna)
  - sair: cooldown 24h

Guilda e multiplayer. Num servidor privado solo implementamos o ciclo completo
(criar/entrar/sair/doar/elevar/facilities/emblems/lab/eventos/ranking/membros/requests).
Os ALTARES (raid de Bijuu coletiva) e a GUERRA DE GUILDA sao coletivos/server-side:
servimos as shapes e os estados MEDIDOS, mas o combate coletivo de altar nao e
reproduzivel solo (summon/attack/deposit retornam estado honesto).
"""
import json as _json
import secrets
from datetime import datetime, timezone, timedelta
from pathlib import Path as _P
from fastapi import APIRouter, Request

from common import find_user_loose

router = APIRouter(prefix="/api/guilds")
_DATA = _P(__file__).parent / "data" / "official"

try:
    _CFG = _json.loads((_DATA / "guild_config.json").read_text(encoding="utf-8")).get("config", {})
except Exception:
    _CFG = {}

_LEVELS = {int(l["level"]): l for l in _CFG.get("levels", [])}
_EMBLEMS = _CFG.get("emblems", [])
_FACILITIES = {f["facility"]: f for f in _CFG.get("facilities", [])}
_CONTRIB = _CFG.get("contributionLevels", [])
_LABBUFFS = _CFG.get("labBuffs", [])
_ALTARS = {a["altarId"]: a for a in _CFG.get("altars", [])}

try:
    _WAR = _json.loads((_DATA / "guild_war.json").read_text(encoding="utf-8"))
except Exception:
    _WAR = {"config": {}, "rewards": {}}

CREATE_COST_SILVER = 1_000_000
CREATE_COST_GOLD = 1_000
DONATE_SILVER_PER_FORTUNA = 100          # MEDIDO: 1000 silver -> 10 fortuna
LEAVE_COOLDOWN_HOURS = 24


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _gid():
    return secrets.token_urlsafe(15)[:20]


def _guilds(db):
    return db.setdefault("guilds", {})


def _uid(u):
    return str(u.get("uid") or u.get("accountUserId") or "")


def _find_guild(db, gid):
    return _guilds(db).get(str(gid))


def _user_guild(db, u):
    gid = u.get("guildId")
    return _find_guild(db, gid) if gid else None


def _max_members(g):
    base = int(_LEVELS.get(int(g.get("level") or 1), {}).get("maxMembers") or 10)
    bonus = 0
    emb = g.get("activeEmblem")
    if emb:
        e = next((x for x in _EMBLEMS if x["id"] == emb), None)
        if e and e.get("buff", {}).get("type") == "max_members":
            bonus = int(e["buff"].get("value") or 0)
    return base + bonus


def _contrib_level(total):
    total = int(total or 0)
    lvl = 1
    for c in _CONTRIB:
        if total >= int(c.get("minContribution") or 0):
            lvl = int(c["level"])
    cur = next((c for c in _CONTRIB if int(c["level"]) == lvl), {"minContribution": 0})
    nxt = next((c for c in _CONTRIB if int(c["level"]) == lvl + 1), None)
    max_lvl = max((int(c["level"]) for c in _CONTRIB), default=12)
    return {
        "total": total, "level": lvl, "maxLevel": max_lvl, "isMaxLevel": lvl >= max_lvl,
        "levelAt": int(cur.get("minContribution") or 0),
        "nextLevel": (lvl + 1) if nxt else None,
        "nextLevelAt": int(nxt["minContribution"]) if nxt else 0,
        "contributionToNextLevel": (int(nxt["minContribution"]) - total) if nxt else 0,
    }


def _event(g, etype, message, actor=None, actor_name=None, target=None, target_name=None):
    now = _now()
    ev = {"id": _gid(), "type": etype, "message": message,
          "actorId": actor, "actorName": actor_name, "targetId": target, "targetName": target_name,
          "data": None, "createdAt": _iso(now),
          "createdAtFormatted": now.strftime("%d/%m/%Y %H:%M:%S")}
    g.setdefault("events", []).insert(0, ev)
    g["events"] = g["events"][:100]
    return ev


def _summary(g):
    return {
        "id": g["id"], "name": g["name"], "description": g.get("description", ""),
        "iconUrl": None, "activeEmblem": g.get("activeEmblem"),
        "level": int(g.get("level") or 1), "fortuna": int(g.get("fortuna") or 0),
        "memberCount": len(g.get("members", [])), "maxMembers": _max_members(g),
        "leaderName": g.get("leaderName", ""), "leaderId": g.get("leaderId", ""),
        "leaderNickColor": "",
    }


# ---------------------------------------------------------------- GETs de catalogo/estado
@router.get("/config")                     # GetConfigAsync (MEDIDO verbatim)
def guild_config():
    return {"success": True, "config": _CFG}


@router.get("/me")                         # GetMyGuildAsync (MEDIDO)
async def guild_me(request: Request):
    from main import load
    db = load()
    u = find_user_loose(db, request)
    g = _user_guild(db, u) if u else None
    cd = (u or {}).get("guildLeaveCooldown")
    active = bool(cd and cd > _iso(_now()))
    return {"success": True, "guild": _summary(g) if g else None,
            "cooldown": {"active": active, "until": cd if active else None, "remainingMs": 0}}


@router.get("")                            # ListGuildsAsync (MEDIDO)
@router.get("/")
async def guild_list(request: Request):
    from main import load
    db = load()
    gs = sorted(_guilds(db).values(), key=lambda g: int(g.get("fortuna") or 0), reverse=True)
    return {"success": True, "guilds": [_summary(g) for g in gs]}


@router.get("/ranking")                    # GetRankingAsync (MEDIDO)
async def guild_ranking(request: Request):
    from main import load
    db = load()
    gs = sorted(_guilds(db).values(), key=lambda g: int(g.get("fortuna") or 0), reverse=True)
    out = []
    for i, g in enumerate(gs, 1):
        out.append({"rank": i, "name": g["name"], "description": g.get("description", ""),
                    "level": int(g.get("level") or 1), "leaderName": g.get("leaderName", ""),
                    "leaderNickColor": "", "memberCount": len(g.get("members", [])),
                    "maxMembers": _max_members(g), "activeEmblem": g.get("activeEmblem"),
                    "guildWarRank": {"rank": "rookie", "tier": 0}})
    return {"success": True, "ranking": out}


@router.get("/{gid}/members")              # GetMembersAsync (MEDIDO)
async def guild_members(gid: str, request: Request):
    from main import load
    db = load()
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    return {"success": True, "members": g.get("members", [])}


@router.get("/{gid}/requests")             # GetRequestsAsync (MEDIDO)
async def guild_requests(gid: str, request: Request):
    from main import load
    db = load()
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    return {"success": True, "requests": g.get("requests", [])}


@router.get("/{gid}/events")               # GetEventsAsync (MEDIDO)
async def guild_events(gid: str, request: Request):
    from main import load
    db = load()
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    return {"success": True, "events": g.get("events", [])}


@router.get("/{gid}/facilities")           # GetFacilitiesAsync (MEDIDO)
async def guild_facilities(gid: str, request: Request):
    from main import load
    db = load()
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    centro = int(g.get("level") or 1)
    facs = []
    for name, fcfg in _FACILITIES.items():
        lv = int(g.get("facilities", {}).get(name, 1))
        levels = fcfg.get("levels", [])
        abs_max = max((int(x["level"]) for x in levels), default=12)
        nxt = next((x for x in levels if int(x["level"]) == lv + 1), None)
        facs.append({
            "facility": name, "level": lv, "centroLevel": centro,
            "maxLevel": min(centro, abs_max), "isMaxLevel": lv >= min(centro, abs_max),
            "absoluteMaxLevel": abs_max, "isAbsoluteMaxLevel": lv >= abs_max,
            "fortuna": int(g.get("fortuna") or 0),
            "elevateCost": int(nxt["elevateCost"]) if nxt else 0,
            "canElevate": bool(nxt) and lv < centro and int(g.get("fortuna") or 0) >= int(nxt["elevateCost"]),
            "cappedByCentro": lv >= centro, "nextLevel": (lv + 1) if nxt else None,
            "playerLevel": lv, "cappedByContribution": False, "unlocksNext": [], "stats": [],
        })
    return {"success": True, "centroLevel": centro, "fortuna": int(g.get("fortuna") or 0),
            "contribution": _contrib_level(g.get("contribution", 0)),
            "weeklyContribution": int(g.get("weeklyContribution") or 0),
            "contributionBalance": int(g.get("contributionBalance") or 0), "facilities": facs}


@router.get("/{gid}/emblems")              # GetEmblemsAsync (MEDIDO)
async def guild_emblems(gid: str, request: Request):
    from main import load
    db = load()
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    lv = int(g.get("level") or 1)
    out = []
    for e in _EMBLEMS:
        out.append({**e, "unlocked": lv >= int(e.get("unlockLevel") or 1),
                    "active": g.get("activeEmblem") == e["id"]})
    return {"success": True, "emblems": out}


@router.get("/{gid}/lab")                  # GetLabAsync (MEDIDO)
async def guild_lab(gid: str, request: Request):
    from main import load
    db = load()
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    lab_lv = int(g.get("facilities", {}).get("laboratorio", 1))
    buffs = []
    owned = g.get("labBuffLevels", {})
    for b in _LABBUFFS:
        cur = int(owned.get(b["id"], 0))
        levels = b.get("levels", [])
        nxt = next((x for x in levels if int(x["level"]) == cur + 1), None)
        max_lvl = max((int(x["level"]) for x in levels), default=15)
        buffs.append({
            "id": b["id"], "name": f"{b['name']} Nv.{cur}", "displayName": f"{b['name']} Nv.{cur}",
            "description": b.get("description", ""), "iconId": b.get("iconId"), "type": b.get("type"),
            "level": cur, "activeLevel": cur, "maxLevel": max_lvl,
            "value": int(next((x["value"] for x in levels if int(x["level"]) == cur), 0)) if cur else 0,
            "bonuses": [], "nextLevel": nxt,
            "canPurchase": bool(nxt) and lab_lv >= int(nxt.get("requiresLabLevel") or 1),
            "locked": bool(nxt) and lab_lv < int(nxt.get("requiresLabLevel") or 1),
        })
    return {"success": True, "labGuildLevel": lab_lv, "labPlayerLevel": lab_lv,
            "contribution": _contrib_level(g.get("contribution", 0)),
            "contributionBalance": int(g.get("contributionBalance") or 0),
            "renownBalance": int(g.get("renownBalance") or 0), "buffs": buffs}


@router.get("/{gid}/lab/buffs")            # GetLabBuffsAsync
async def guild_lab_buffs(gid: str, request: Request):
    return await guild_lab(gid, request)


def _altar_rules():
    return {"attackCooldownSeconds": 300, "attackSkipsPerDay": 0, "maxDamagePerAttackPercent": 25,
            "contributionPerAttack": 10, "renownPerDeposit": 1000, "renownPerHitMin": 6,
            "renownPerHitMax": 10, "requiredPerPart": 1, "summonDurationMinutes": 120}


def _selection_block(g):
    date_key = _now().strftime("%Y-%m-%d")
    sel = g.get("altarSelection", {})
    if sel.get("dateKey") != date_key:
        sel = {"dateKey": date_key, "chosen": False, "complete": False, "altarIds": [None, None, None]}
    slots = [{"slot": i + 1, "altarId": sel["altarIds"][i], "lockedByProgress": False, "canChange": True}
             for i in range(3)]
    return sel, date_key, slots


@router.get("/{gid}/altars")               # GetAltarsAsync (MEDIDO shape)
async def guild_altars(gid: str, request: Request):
    from main import load
    db = load()
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    u = find_user_loose(db, request)
    role = "leader" if u and _uid(u) == g.get("leaderId") else "member"
    sel, date_key, slots = _selection_block(g)
    san = int(g.get("facilities", {}).get("santuario", 1))
    return {"success": True, "santuarioLevel": san, "myRole": role,
            "attackCooldown": {"altarId": None, "nextAttackAt": None, "remainingMs": 0,
                               "ready": True, "skipGoldCost": 20, "skipsToday": 0, "skipsMax": 0},
            "rules": _altar_rules(),
            "selection": {"dateKey": date_key, "slots": 3, "chosen": sel.get("chosen", False),
                          "complete": sel.get("complete", False),
                          "altarIds": sel.get("altarIds", [None, None, None]), "slotStates": slots}}


@router.get("/{gid}/altars/options")       # GetAltarOptionsAsync (MEDIDO shape)
async def guild_altar_options(gid: str, request: Request):
    from main import load
    db = load()
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    sel, date_key, slots = _selection_block(g)
    san = int(g.get("facilities", {}).get("santuario", 1))
    opts = []
    for a in _CFG.get("altars", []):
        opts.append({"altarId": a["altarId"], "spiritId": a.get("spiritId"),
                     "catalogId": a.get("spiritId"), "spriteKey": None,
                     "spiritName": a.get("spiritName"), "star": None,
                     "requiresSantuarioLevel": int(a.get("requiresSantuarioLevel") or 1),
                     "selected": a["altarId"] in (sel.get("altarIds") or []), "slot": None,
                     "locked": san < int(a.get("requiresSantuarioLevel") or 1),
                     "status": "assembling", "hasProgress": False,
                     "essenceItemId": None})
    return {"success": True, "dateKey": date_key, "slots": 3, "chosen": sel.get("chosen", False),
            "complete": sel.get("complete", False), "canChoose": True, "canChange": True,
            "selectedIds": sel.get("altarIds", [None, None, None]), "slotStates": slots, "options": opts}


@router.get("/{gid}/altars/{aid}")         # GetAltarAsync (MEDIDO shape)
async def guild_altar_detail(gid: str, aid: str, request: Request):
    from main import load
    db = load()
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    a = _ALTARS.get(str(aid))
    if not a:
        return {"success": False, "error": "ALTAR_NOT_FOUND"}
    return {"success": True, "altar": a, "rules": _altar_rules(),
            "state": {"summoned": False, "currentHp": int(a.get("baseHp") or 0),
                      "maxHp": int(a.get("baseHp") or 0), "level": 1,
                      "ranking": [], "deposits": {}},
            "_note": "raid de altar e coletiva/server-side; estado base servido (nao reproduzivel solo)"}


# ---------------------------------------------------------------- acoes
@router.post("")                           # CreateGuildAsync (MEDIDO)
@router.post("/")
async def guild_create(request: Request):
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
    name = body.get("name")
    currency = body.get("currency")
    details = []
    if not isinstance(name, str) or not name.strip():
        details.append({"code": "invalid_type", "expected": "string", "received": "undefined",
                        "path": ["name"], "message": "Required"})
    if currency not in ("gold", "silver"):
        details.append({"expected": "'gold' | 'silver'", "received": "undefined",
                        "code": "invalid_type", "path": ["currency"], "message": "Required"})
    if details:
        return {"success": False, "error": "VALIDATION_ERROR", "details": details}
    if u.get("guildId"):
        return {"success": False, "error": "ALREADY_IN_GUILD"}
    if currency == "silver":
        if int(u.get("silver") or 0) < CREATE_COST_SILVER:
            return {"success": False, "error": "INSUFFICIENT_SILVER",
                    "message": f"Prata insuficiente para criar guilda. Custo: {CREATE_COST_SILVER}."}
        u["silver"] = int(u.get("silver") or 0) - CREATE_COST_SILVER
    else:
        if int(u.get("gold") or 0) < CREATE_COST_GOLD:
            return {"success": False, "error": "INSUFFICIENT_GOLD",
                    "message": f"Gold insuficiente para criar guilda. Custo: {CREATE_COST_GOLD}."}
        u["gold"] = int(u.get("gold") or 0) - CREATE_COST_GOLD
    now = _now()
    gid = _gid()
    leader = _member_card(u, role="leader", joined=now)
    g = {"id": gid, "name": name.strip(), "description": (body.get("description") or "").strip(),
         "activeEmblem": None, "level": 1, "fortuna": 0, "contribution": 0,
         "weeklyContribution": 0, "contributionBalance": 0, "renownBalance": 0,
         "leaderName": u.get("nickname") or "", "leaderId": _uid(u),
         "iconId": body.get("iconId") or "guild_icon1", "serverId": "S5",
         "createdAt": _iso(now), "members": [leader], "requests": [], "events": [],
         "facilities": {k: 1 for k in _FACILITIES}, "labBuffLevels": {}, "altarSelection": {}}
    _event(g, "guild_created", f"{u.get('nickname','')} criou uma aldeia nova de Ninjas.",
           actor=_uid(u), actor_name=u.get("nickname"))
    _guilds(db)[gid] = g
    u["guildId"] = gid
    save(db)
    return {"success": True, "guild": {**_summary(g), "serverId": "S5", "createdAt": _iso(now),
                                       "facilities": {k: 1 for k in _FACILITIES}}}


def _member_card(u, role="member", joined=None):
    joined = joined or _now()
    return {"userId": _uid(u), "role": role, "displayName": u.get("nickname") or "",
            "nivel": int(u.get("nivel") or 1), "contribution": 0, "weeklyContribution": 0,
            "contributionBalance": 0, "collectiveReputation": 0, "joinedAt": _iso(joined),
            "vip": int(u.get("vipLevel") or 0), "vipLevel": int(u.get("vipLevel") or 0),
            "vipHidden": False, "vipAura": None, "power": 0, "powerMax": 0,
            "leaderCharacterId": None, "leaderCharacterLevel": 0, "leaderCharacterStar": None,
            "isLegendWin": False, "isAdm": False, "nickColor": "",
            "equippedFrameId": "frame_default_01", "equippedAvatarId": "avatar_default_01",
            "lastPlayedAt": _iso(_now()), "online": True, "minutesInactive": 0,
            "guildWarAvailable": True}


@router.post("/{gid}/join")                # JoinGuildAsync (MEDIDO: status requested)
async def guild_join(gid: str, request: Request):
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    if u.get("guildId"):
        return {"success": False, "error": "ALREADY_IN_GUILD"}
    uid = _uid(u)
    if not any(r.get("userId") == uid for r in g.get("requests", [])):
        g.setdefault("requests", []).append({
            "userId": uid, "displayName": u.get("nickname") or "", "nivel": int(u.get("nivel") or 1),
            "requestedAt": _iso(_now()), "power": 0, "leaderCharacterId": None,
            "leaderCharacterLevel": 0, "leaderCharacterStar": None, "isLegendWin": False,
            "isAdm": False, "nickColor": ""})
    save(db)
    return {"success": True, "status": "requested", "guildId": gid}


@router.post("/{gid}/requests/{uid}/approve")   # ApproveRequestAsync (MEDIDO)
async def guild_approve(gid: str, uid: str, request: Request):
    from main import load, save
    db = load()
    actor = find_user_loose(db, request)
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    if not actor or _uid(actor) != g.get("leaderId"):
        return {"success": False, "error": "NOT_LEADER"}
    req = next((r for r in g.get("requests", []) if r.get("userId") == str(uid)), None)
    if not req:
        return {"success": False, "error": "REQUEST_NOT_FOUND"}
    if len(g.get("members", [])) >= _max_members(g):
        return {"success": False, "error": "GUILD_FULL"}
    g["requests"] = [r for r in g["requests"] if r.get("userId") != str(uid)]
    joined = {"userId": str(uid), "role": "member", "displayName": req.get("displayName", ""),
              "nivel": req.get("nivel", 1), "contribution": 0, "weeklyContribution": 0,
              "contributionBalance": 0, "collectiveReputation": 0, "joinedAt": _iso(_now()),
              "vip": 0, "vipLevel": 0, "vipHidden": False, "vipAura": None, "power": 0, "powerMax": 0,
              "leaderCharacterId": None, "leaderCharacterLevel": 0, "leaderCharacterStar": None,
              "isLegendWin": False, "isAdm": False, "nickColor": "",
              "equippedFrameId": "frame_default_01", "equippedAvatarId": "avatar_default_01",
              "lastPlayedAt": _iso(_now()), "online": False, "minutesInactive": 0,
              "guildWarAvailable": True}
    g.setdefault("members", []).append(joined)
    _event(g, "member_joined", f"{req.get('displayName','')} entrou na aldeia.",
           actor=g.get("leaderId"), actor_name=g.get("leaderName"),
           target=str(uid), target_name=req.get("displayName"))
    # vincula no usuario alvo se existir
    target_u = db["users"].get(str(uid)) or next(
        (x for x in db["users"].values() if _uid(x) == str(uid)), None)
    if target_u is not None:
        target_u["guildId"] = gid
    save(db)
    return {"success": True}


@router.post("/{gid}/leave")               # LeaveGuildAsync (MEDIDO: cooldown 24h)
async def guild_leave(gid: str, request: Request):
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "error": "USER_NOT_FOUND"}
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    uid = _uid(u)
    g["members"] = [m for m in g.get("members", []) if m.get("userId") != uid]
    disbanded = False
    if g.get("leaderId") == uid:
        if g["members"]:
            g["members"][0]["role"] = "leader"
            g["leaderId"] = g["members"][0]["userId"]
            g["leaderName"] = g["members"][0]["displayName"]
        else:
            _guilds(db).pop(gid, None)
            disbanded = True
    cd = _iso(_now() + timedelta(hours=LEAVE_COOLDOWN_HOURS))
    u["guildId"] = None
    u["guildLeaveCooldown"] = cd
    if not disbanded:
        _event(g, "member_left", f"{u.get('nickname','')} saiu da aldeia.",
               actor=uid, actor_name=u.get("nickname"))
    save(db)
    return {"success": True, "disbanded": disbanded, "cooldownUntil": cd}


@router.post("/{gid}/donate")              # DonateAsync (MEDIDO: silver/100 -> fortuna)
async def guild_donate(gid: str, request: Request):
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
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    currency = body.get("currency", "silver")
    try:
        amount = int(body.get("amount") or 0)
    except (TypeError, ValueError):
        amount = 0
    if amount <= 0:
        return {"success": False, "error": "INVALID_AMOUNT"}
    if currency == "silver":
        if int(u.get("silver") or 0) < amount:
            return {"success": False, "error": "INSUFFICIENT_SILVER"}
        u["silver"] = int(u.get("silver") or 0) - amount
        fortuna_gained = amount // DONATE_SILVER_PER_FORTUNA   # MEDIDO 100:1
    else:
        if int(u.get("gold") or 0) < amount:
            return {"success": False, "error": "INSUFFICIENT_GOLD"}
        u["gold"] = int(u.get("gold") or 0) - amount
        fortuna_gained = amount                                 # MEDIDO parte12: gold 1:1 (3000 gold -> 3000 fortuna)
    g["fortuna"] = int(g.get("fortuna") or 0) + fortuna_gained
    g["contribution"] = int(g.get("contribution") or 0) + fortuna_gained
    g["weeklyContribution"] = int(g.get("weeklyContribution") or 0) + fortuna_gained
    uid = _uid(u)
    for m in g.get("members", []):
        if m.get("userId") == uid:
            m["contribution"] = int(m.get("contribution") or 0) + fortuna_gained
            m["weeklyContribution"] = int(m.get("weeklyContribution") or 0) + fortuna_gained
            m["contributionBalance"] = int(m.get("contributionBalance") or 0) + fortuna_gained
    save(db)
    return {"success": True, "currency": currency, "amountSpent": amount,
            "fortunaGained": fortuna_gained, "guildFortuna": int(g["fortuna"])}


@router.post("/{gid}/elevate")             # ElevateGuildAsync (MEDIDO: fortuna, config.levels)
async def guild_elevate(gid: str, request: Request):
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    if not u or _uid(u) != g.get("leaderId"):
        return {"success": False, "error": "NOT_LEADER"}
    lv = int(g.get("level") or 1)
    cur = _LEVELS.get(lv, {})
    cost = int(cur.get("elevateCost") or 0)
    max_lvl = max(_LEVELS) if _LEVELS else 15
    if lv >= max_lvl or cost == 0:
        return {"success": False, "error": "MAX_LEVEL"}
    if int(g.get("fortuna") or 0) < cost:
        return {"success": False, "error": "INSUFFICIENT_FORTUNA",
                "message": f"Fortuna insuficiente. Custo: {cost}."}
    g["fortuna"] = int(g["fortuna"]) - cost
    g["level"] = lv + 1
    _event(g, "guild_elevated", f"A aldeia evoluiu para o nivel {lv + 1}.",
           actor=g.get("leaderId"), actor_name=g.get("leaderName"))
    nxt = _LEVELS.get(lv + 1, {})
    nxt2 = _LEVELS.get(lv + 2, {})
    save(db)
    return {"success": True, "level": lv + 1, "maxLevel": max_lvl, "isMaxLevel": (lv + 1) >= max_lvl,
            "fortuna": int(g["fortuna"]), "elevateCost": int(nxt.get("elevateCost") or 0),
            "canElevate": int(g["fortuna"]) >= int(nxt.get("elevateCost") or 0),
            "nextLevel": (lv + 2) if nxt2 else None, "maxMembers": _max_members(g),
            "nextMaxMembers": int(nxt.get("maxMembers") or _max_members(g))}


@router.post("/{gid}/facilities/{fac}/elevate")   # ElevateFacilityAsync (MEDIDO: fortuna)
async def guild_facility_elevate(gid: str, fac: str, request: Request):
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    if not u or _uid(u) != g.get("leaderId"):
        return {"success": False, "error": "NOT_LEADER"}
    fcfg = _FACILITIES.get(fac)
    if not fcfg:
        return {"success": False, "error": "FACILITY_NOT_FOUND"}
    lv = int(g.get("facilities", {}).get(fac, 1))
    centro = int(g.get("level") or 1)
    if lv >= centro:
        return {"success": False, "error": "CAPPED_BY_CENTRO"}
    nxt = next((x for x in fcfg.get("levels", []) if int(x["level"]) == lv + 1), None)
    if not nxt:
        return {"success": False, "error": "MAX_LEVEL"}
    cost = int(nxt.get("elevateCost") or 0)
    if int(g.get("fortuna") or 0) < cost:
        return {"success": False, "error": "INSUFFICIENT_FORTUNA", "message": f"Fortuna insuficiente. Custo: {cost}."}
    g["fortuna"] = int(g["fortuna"]) - cost
    g.setdefault("facilities", {})[fac] = lv + 1
    save(db)
    return {"success": True, "facility": fac, "level": lv + 1, "fortuna": int(g["fortuna"])}


@router.get("/{gid}/emblems/active")       # GetActiveEmblem (MEDIDO: {success:true})
async def guild_emblem_active(gid: str, request: Request):
    return {"success": True}


@router.post("/{gid}/emblems/{emb}/equip")   # EquipEmblemAsync (MEDIDO)
async def guild_emblem_equip(gid: str, emb: str, request: Request):
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    if not u or _uid(u) != g.get("leaderId"):
        return {"success": False, "error": "NOT_LEADER"}
    e = next((x for x in _EMBLEMS if x["id"] == emb), None)
    if not e:
        return {"success": False, "error": "EMBLEM_NOT_FOUND"}
    if int(g.get("level") or 1) < int(e.get("unlockLevel") or 1):
        return {"success": False, "error": "EMBLEM_LOCKED"}
    g["activeEmblem"] = emb
    save(db)
    return {"success": True, "activeEmblem": emb}


@router.post("/{gid}/altars/selection")    # SetAltarSelectionAsync (MEDIDO shape)
async def guild_altar_selection(gid: str, request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    ids = body.get("altarIds") or body.get("selectedIds") or [None, None, None]
    date_key = _now().strftime("%Y-%m-%d")
    g["altarSelection"] = {"dateKey": date_key, "chosen": any(ids),
                           "complete": all(ids), "altarIds": (list(ids) + [None, None, None])[:3]}
    save(db)
    sel, dk, slots = _selection_block(g)
    return {"success": True, "dateKey": dk, "slots": 3, "chosen": sel.get("chosen"),
            "complete": sel.get("complete"), "altarIds": sel.get("altarIds"), "slotStates": slots}


# ---- raid de altar: fluxo MEDIDO (parte5/6, conta membro) deposit->summon->attack ----
# Erros MEDIDOS: ALTAR_PART_INVALID (parte nao pertence), ALTAR_INCOMPLETE (faltam partes),
# BIJUU_NOT_SUMMONED (atacar sem invocar). As partes/hp/reward por altar vem do guild_config.
# O DANO por ataque nao foi capturado com sucesso -> usa poder do time (SINALIZADO nao-oficial).
# Bijuu invocado — stats MEDIDOS parte12 (Chomei nv1; padrao dos altares nv1)
_BIJUU_STATS = {"star": 5, "hp": 1000000, "maxHp": 1000000, "speed": 35, "energy": 50,
                "attack": 1000, "defense": 1000, "armor": 3000, "armorBreak": 20000,
                "criticalChance": 0, "criticalMultiplier": 1.5, "evasion": 0, "precision": 0,
                "durability": 0}
# rewardTiers do altar por posicao no ranking de dano — MEDIDO parte12
_ALTAR_REWARD_TIERS = [
    {"minPos": 1, "maxPos": 1, "collectiveReputation": 500, "rewards": [{"itemId": "3051", "amount": 10}]},
    {"minPos": 2, "maxPos": 3, "collectiveReputation": 350, "rewards": [{"itemId": "3051", "amount": 7}]},
    {"minPos": 4, "maxPos": 5, "collectiveReputation": 250, "rewards": [{"itemId": "3051", "amount": 5}]},
    {"minPos": 6, "maxPos": 10, "collectiveReputation": 150, "rewards": [{"itemId": "3051", "amount": 3}]},
    {"minPos": 11, "maxPos": 20, "collectiveReputation": 80, "rewards": [{"itemId": "3051", "amount": 2}]},
    {"minPos": 21, "maxPos": None, "collectiveReputation": 40, "rewards": [{"itemId": "3051", "amount": 1}]},
]
ALTAR_ATTACK_COOLDOWN_S = 300             # MEDIDO parte12: ~291717ms restante = 300s


def _altar_state(g, aid):
    return g.setdefault("altarStates", {}).setdefault(str(aid), {
        "depositedParts": [], "summoned": False, "hp": 0, "maxHp": 0,
        "level": 1, "damageByUser": {}})


@router.post("/{gid}/altars/{aid}/deposit")   # DepositPartAsync {itemId, txnId} (MEDIDO)
async def guild_altar_deposit(gid: str, aid: str, request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load(); u = find_user_loose(db, request)
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    if not u or not any(m.get("userId") == _uid(u) for m in g.get("members", [])):
        return {"success": False, "error": "NOT_MEMBER"}
    altar = _ALTARS.get(str(aid))
    if not altar:
        return {"success": False, "error": "ALTAR_NOT_FOUND"}
    item_id = str(body.get("itemId") or "")
    if item_id not in [str(p) for p in altar.get("parts", [])]:
        return {"success": False, "error": "ALTAR_PART_INVALID",
                "message": f"Esta parte não pertence ao altar de {altar.get('spiritName')}."}
    stt = _altar_state(g, aid)
    if item_id not in stt["depositedParts"]:
        stt["depositedParts"].append(item_id)
    need = [str(p) for p in altar.get("parts", [])]
    total_slots = len(need)
    filled = len(set(stt["depositedParts"]) & set(need))
    is_complete = filled >= total_slots
    renown_gain = int(_altar_rules().get("renownPerDeposit", 1000))     # MEDIDO parte9: 1000/parte
    g["renownBalance"] = int(g.get("renownBalance") or 0) + renown_gain
    save(db)
    return {"success": True, "altarId": str(aid), "cycle": int(stt.get("cycle") or 1),
            "itemId": item_id, "deposited": 1, "filledSlots": filled, "totalSlots": total_slots,
            "isComplete": is_complete, "status": "summonable" if is_complete else "assembling",
            "renownGained": renown_gain, "partRemaining": 0,
            "renownBalance": int(g["renownBalance"])}


@router.get("/{gid}/altars/{aid}/damage-ranking")   # GetAltarDamageRankingAsync (MEDIDO parte9)
async def guild_altar_damage_ranking(gid: str, aid: str, request: Request):
    from main import load
    db = load()
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    if str(aid) not in _ALTARS:
        return {"success": False, "error": "ALTAR_NOT_FOUND", "message": "Altar não encontrado."}
    stt = g.get("altarStates", {}).get(str(aid), {})
    dmg = stt.get("damageByUser", {})
    members = {m.get("userId"): m for m in g.get("members", [])}
    rows = sorted(dmg.items(), key=lambda kv: kv[1], reverse=True)
    ranking = [{"rank": i + 1, "userId": uid,
                "displayName": (members.get(uid) or {}).get("displayName", ""),
                "damage": int(d)} for i, (uid, d) in enumerate(rows)] or None
    st = g.get("altarStates", {}).get(str(aid), {})
    return {"success": True, "altarId": str(aid), "hp": int(st.get("hp") or 0),
            "maxHp": int(st.get("maxHp") or 0), "rewardTiers": _ALTAR_REWARD_TIERS,
            "ranking": ranking}


@router.post("/{gid}/altars/{aid}/summon")    # SummonBijuuAsync {} (MEDIDO)
async def guild_altar_summon(gid: str, aid: str, request: Request):
    from main import load, save
    db = load(); u = find_user_loose(db, request)
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    if not u or not any(m.get("userId") == _uid(u) for m in g.get("members", [])):
        return {"success": False, "error": "NOT_MEMBER"}
    altar = _ALTARS.get(str(aid))
    if not altar:
        return {"success": False, "error": "ALTAR_NOT_FOUND"}
    stt = _altar_state(g, aid)
    need = [str(p) for p in altar.get("parts", [])]
    if set(stt["depositedParts"]) < set(need):
        return {"success": False, "error": "ALTAR_INCOMPLETE",
                "message": "O altar ainda não tem todas as partes."}
    lvl = int(stt.get("level") or 1)
    hp = int(_BIJUU_STATS["hp"])              # MEDIDO parte12: Bijuu nv1 = 1.000.000 HP
    now = _now()
    stt.update({"summoned": True, "hp": hp, "maxHp": hp, "depositedParts": [],
                "damageByUser": {}, "summonedAt": _iso(now),
                "expiresAt": _iso(now + timedelta(hours=2))})
    spirit = dict(_BIJUU_STATS)
    spirit["catalogId"] = str(altar.get("spiritId") or "")
    save(db)
    return {"success": True, "altarId": str(aid), "cycle": int(stt.get("cycle") or 1),
            "hp": hp, "maxHp": hp, "spiritId": altar.get("spiritId"),
            "spiritName": altar.get("spiritName"), "level": lvl, "status": "summoned",
            "summonedAt": stt["summonedAt"], "expiresAt": stt["expiresAt"], "remainingMs": 7200000,
            "spirit": spirit}


@router.post("/{gid}/altars/{aid}/attack")    # AttackAltarAsync (MEDIDO gate; dano SINALIZADO)
async def guild_altar_attack(gid: str, aid: str, request: Request):
    from main import load, save
    db = load(); u = find_user_loose(db, request)
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    if not u or not any(m.get("userId") == _uid(u) for m in g.get("members", [])):
        return {"success": False, "error": "NOT_MEMBER"}
    altar = _ALTARS.get(str(aid))
    if not altar:
        return {"success": False, "error": "ALTAR_NOT_FOUND"}
    stt = _altar_state(g, aid)
    if not stt.get("summoned"):
        return {"success": False, "error": "BIJUU_NOT_SUMMONED",
                "message": "Não há bijuu invocada neste altar."}
    import random as _r
    import uuid as _uuid
    rules = _altar_rules()
    # cooldown MEDIDO parte12 (300s); skipCooldown gasta gold (skipGoldCost 20)
    now = _now()
    ready_at = stt.get("nextAttackAt")
    try:
        body = await request.json()
    except Exception:
        body = {}
    skip = bool(isinstance(body, dict) and body.get("skipCooldown"))
    if ready_at and _iso(now) < ready_at and not skip:
        return {"success": False, "error": "ATTACK_COOLDOWN",
                "message": "Aguarde o tempo de recarga do ataque.", "nextAttackAt": ready_at}
    hp_before = int(stt.get("hp") or 0)
    max_hp = int(stt.get("maxHp") or 1)
    # dano MEDIDO parte12: o ataque inicia uma batalha (battleToken) e o dano do time e aplicado
    # server-side. Computo via motor de combate (time vs Bijuu armor 3000) -> valor medido-aproximado.
    import combat
    bijuu = dict(_BIJUU_STATS)
    chars = u.get("characters", []) if isinstance(u.get("characters"), list) else []
    rng = _r.Random()
    dmg = 0
    for c in chars[:5]:
        card = {"attack": int(c.get("attack") or c.get("combatPower") or 0) or 1500,
                "armorBreak": int(c.get("armorBreak") or 0),
                "criticalChance": float(c.get("criticalChance") or 0),
                "criticalMultiplier": float(c.get("criticalMultiplier") or 1.5),
                "basicSkillId": c.get("basicSkillId")}
        d, _crit, _miss = combat.hit_damage(card, bijuu, card.get("basicSkillId"), False, rng)
        dmg += d
    dmg = dmg or 668
    hp_after = max(0, hp_before - dmg)
    stt["hp"] = hp_after
    uid = _uid(u)
    stt["damageByUser"][uid] = int(stt["damageByUser"].get(uid, 0)) + (hp_before - hp_after)
    stt["nextAttackAt"] = _iso(now + timedelta(seconds=ALTAR_ATTACK_COOLDOWN_S))
    renown_hit = _r.randint(int(rules.get("renownPerHitMin", 6)), int(rules.get("renownPerHitMax", 10)))  # MEDIDO 6-10
    g["renownBalance"] = int(g.get("renownBalance") or 0) + renown_hit
    for m in g.get("members", []):
        if m.get("userId") == uid:
            m["contribution"] = int(m.get("contribution") or 0) + int(rules.get("contributionPerAttack", 10))
    defeated = hp_after <= 0
    if defeated:
        stt["summoned"] = False
    spirit = dict(_BIJUU_STATS); spirit["catalogId"] = str(altar.get("spiritId") or "")
    spirit["hp"] = hp_after; spirit["maxHp"] = max_hp
    save(db)
    return {"success": True, "battleToken": str(_uuid.uuid4()), "altarId": str(aid),
            "cycle": int(stt.get("cycle") or 1), "spiritId": altar.get("spiritId"),
            "spiritName": altar.get("spiritName"), "level": int(stt.get("level") or 1),
            "hp": hp_after, "maxHp": max_hp, "spirit": spirit,
            "damage": hp_before - hp_after, "defeated": defeated,
            "contributionGained": int(rules.get("contributionPerAttack", 10)),
            "renownGained": renown_hit, "renownBalance": int(g["renownBalance"]),
            "nextAttackAt": stt["nextAttackAt"],
            "_note": "cooldown 300s, renown 6-10, HP Bijuu 1M e rewardTiers MEDIDOS (parte12); dano por ataque computado pelo motor de combate (servidor calcula o exato)"}


# ---------------------------------------------------------------- GUERRA DE GUILDA (parte9)
guild_war_router = APIRouter(prefix="/api/guild-war")


@router.get("/{gid}/war")                  # GetWarAsync (MEDIDO: null quando sem guerra ativa)
async def guild_war_state(gid: str, request: Request):
    from main import load
    db = load()
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    return {"success": True, "war": g.get("activeWar"), "myRewards": None}


@router.get("/{gid}/war/registration")     # GetRegistrationAsync (MEDIDO)
async def guild_war_registration_get(gid: str, request: Request):
    from main import load
    db = load()
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    reg = g.get("warRegistration") or {}
    return {"success": True, "registered": bool(reg.get("participantIds")),
            "participantIds": reg.get("participantIds", []), "config": _WAR.get("config", {})}


@router.post("/{gid}/war/registration")    # RegisterAsync {participantIds, txnId} (MEDIDO)
async def guild_war_registration_post(gid: str, request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    if not u or _uid(u) != g.get("leaderId"):
        return {"success": False, "error": "NOT_LEADER"}
    cfg = _WAR.get("config", {})
    ids = body.get("participantIds") or []
    lo, hi = int(cfg.get("minTeamSize") or 10), int(cfg.get("maxTeamSize") or 15)
    if not (lo <= len(ids) <= hi):
        return {"success": False, "error": "GUILD_WAR_INVALID_TEAM_SIZE",
                "message": f"Escale de {lo} a {hi} ninjas para a Guerra."}
    if int(g.get("level") or 1) < int(cfg.get("minGuildLevel") or 5):
        return {"success": False, "error": "GUILD_WAR_GUILD_LEVEL_TOO_LOW",
                "message": f"A guilda precisa ser nível {cfg.get('minGuildLevel')}."}
    g["warRegistration"] = {"participantIds": list(ids), "roundId": cfg.get("roundId")}
    save(db)
    return {"success": True, "registered": True, "participantIds": list(ids)}


@router.get("/{gid}/war/registration/members")   # GetEligibleMembersAsync (MEDIDO)
async def guild_war_members(gid: str, request: Request):
    from main import load
    db = load()
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    cfg = _WAR.get("config", {})
    min_lvl = int(cfg.get("minPlayerLevel") or 1)
    elig = []
    for m in g.get("members", []):
        lvl = int(m.get("nivel") or 1)
        ok = lvl >= min_lvl
        elig.append({"userId": m.get("userId"), "displayName": m.get("displayName", ""),
                     "nivel": lvl, "power": int(m.get("power") or 0),
                     "leaderCharacterId": m.get("leaderCharacterId"),
                     "leaderCharacterLevel": int(m.get("leaderCharacterLevel") or 0),
                     "leaderCharacterStar": m.get("leaderCharacterStar"),
                     "eligible": ok, "blockedReason": None if ok else "LEVEL_TOO_LOW",
                     "nickColor": "", "equippedFrameId": m.get("equippedFrameId", "frame_default_01"),
                     "equippedAvatarId": m.get("equippedAvatarId", "avatar_default_01")})
    return {"success": True, "eligibleMembers": elig}


def _war_not_matched():
    return {"success": False, "error": "GUILD_WAR_NOT_MATCHED",
            "message": "Esta guilda ainda não foi pareada nesta rodada.",
            "_note": "pareamento oficial e cross-server; use /war/registration e espere a rodada"}


def _ensure_war_match(g):
    """Cria/retorna o pareamento da guerra. O pareamento oficial e cross-server e nao foi
    capturado (sempre NOT_MATCHED); aqui geramos um oponente (bot) pra tornar a guerra jogavel
    no servidor privado. Rewards/regras/estrelas sao MEDIDOS (guild_war.json); a SHAPE do map e
    best-effort (a oficial nao foi capturada)."""
    import random as _r
    reg = g.get("warRegistration") or {}
    if not reg.get("participantIds"):
        return None
    wm = g.get("warMatch")
    cfg = _WAR.get("config", {})
    if wm and wm.get("roundId") == cfg.get("roundId"):
        return wm
    team_size = int(cfg.get("teamSize") or 5)
    n_def = len(reg["participantIds"])
    defenders = []
    for i in range(n_def):
        pw = _r.randint(80000, 160000)
        defenders.append({"defenderId": f"war_def_{i}", "displayName": f"Defensor {i+1}",
                          "nivel": 60, "power": pw, "teamSize": team_size,
                          "maxStars": 3, "bestStars": 0,
                          "attacksUsed": 0, "defeated": False,
                          "leaderCharacterId": None})
    wm = {"roundId": cfg.get("roundId"), "seasonId": cfg.get("seasonId"),
          "status": "active", "bot": True,
          "opponentGuild": {"guildId": "war_bot_guild", "guildName": "Aldeia Rival",
                            "serverId": "S-bot", "level": 5, "stars": 0},
          "defenders": defenders, "attacks": [], "myStars": 0,
          "startsAt": _iso(_now()), "endsAt": _iso(_now() + timedelta(hours=24))}
    g["warMatch"] = wm
    return wm


@router.get("/{gid}/war/map")              # GetWarMapAsync (pareamento gerado; shape best-effort)
async def guild_war_map(gid: str, request: Request):
    from main import load, save
    db = load()
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    wm = _ensure_war_match(g)
    if not wm:
        return _war_not_matched()
    save(db)
    return {"success": True, "war": {"roundId": wm["roundId"], "seasonId": wm["seasonId"],
            "status": wm["status"], "startsAt": wm["startsAt"], "endsAt": wm["endsAt"],
            "myGuild": {"guildId": g["id"], "guildName": g["name"], "stars": wm["myStars"]},
            "opponentGuild": wm["opponentGuild"]},
            "targets": wm["defenders"],
            "rules": {"attacksPerMember": _WAR["config"].get("attacksPerMember", 1),
                      "maxAttacksPerDefender": _WAR["config"].get("maxAttacksPerDefender", 3),
                      "starRules": _WAR["config"].get("starRules", {})},
            "_note": "pareamento gerado no servidor (bot); rewards/estrelas MEDIDOS, shape do mapa best-effort (oficial nao capturada)"}


@router.get("/{gid}/war/attacks")          # GetWarAttacksAsync (historico de ataques)
async def guild_war_attacks(gid: str, request: Request):
    from main import load, save
    db = load()
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    wm = _ensure_war_match(g)
    if not wm:
        return _war_not_matched()
    save(db)
    return {"success": True, "attacks": wm.get("attacks", []), "myStars": wm.get("myStars", 0)}


@router.post("/{gid}/war/attack")          # AttackWarTargetAsync {defenderId} (gerado; combate+estrelas)
async def guild_war_attack(gid: str, request: Request):
    import random as _r
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    if not u or not any(m.get("userId") == _uid(u) for m in g.get("members", [])):
        return {"success": False, "error": "NOT_MEMBER"}
    wm = _ensure_war_match(g)
    if not wm:
        return _war_not_matched()
    cfg = _WAR.get("config", {})
    rew = _WAR.get("rewards", {})
    did = str(body.get("defenderId") or "")
    tgt = next((d for d in wm["defenders"] if d["defenderId"] == did), None)
    if not tgt:
        return {"success": False, "error": "DEFENDER_NOT_FOUND"}
    uid = _uid(u)
    done = sum(1 for a in wm["attacks"] if a.get("attackerId") == uid)
    if done >= int(cfg.get("attacksPerMember", 1)):
        return {"success": False, "error": "NO_ATTACKS_LEFT",
                "message": "Você já usou seus ataques nesta guerra."}
    if int(tgt.get("attacksUsed", 0)) >= int(cfg.get("maxAttacksPerDefender", 3)):
        return {"success": False, "error": "DEFENDER_MAX_ATTACKS"}
    # combate: poder do time vs defensor (heuristica sinalizada; stars MEDIDAS por regra)
    my_power = sum(int(c.get("combatPower") or 0) for c in (u.get("characters") or [])[:5]) or 100000
    ratio = my_power / max(1, int(tgt["power"]))
    roll = ratio * _r.uniform(0.85, 1.15)
    stars = 3 if roll >= 1.15 else (2 if roll >= 0.95 else (1 if roll >= 0.75 else 0))
    win = stars >= 2
    gained = max(0, stars - int(tgt.get("bestStars", 0)))        # so conta estrela nova
    tgt["bestStars"] = max(int(tgt.get("bestStars", 0)), stars)
    tgt["attacksUsed"] = int(tgt.get("attacksUsed", 0)) + 1
    tgt["defeated"] = tgt["bestStars"] >= 3
    wm["myStars"] = int(wm.get("myStars", 0)) + gained
    # recompensa individual MEDIDA
    out = []
    base = rew.get("individual", {}).get("win" if win else "loss", [])
    per_star = rew.get("individual", {}).get("perStar", [])
    bag = u.setdefault("bag", {})
    for r in base:
        bag[str(r["itemId"])] = int(bag.get(str(r["itemId"]), 0)) + int(r["amount"]); out.append(dict(r))
    for r in per_star:
        amt = int(r["amount"]) * stars
        if amt:
            bag[str(r["itemId"])] = int(bag.get(str(r["itemId"]), 0)) + amt
            out.append({"itemId": r["itemId"], "amount": amt})
    wm["attacks"].append({"attackerId": uid, "attackerName": u.get("nickname", ""),
                          "defenderId": did, "stars": stars, "win": win,
                          "createdAt": _iso(_now())})
    save(db)
    return {"success": True, "defenderId": did, "stars": stars, "win": win,
            "result": "PLAYER_WIN" if win else "ENEMY_WIN",
            "starsGained": gained, "myGuildStars": wm["myStars"], "rewards": out,
            "attacksRemaining": int(cfg.get("attacksPerMember", 1)) - done - 1,
            "_note": "pareamento/combate gerados no servidor (bot, heuristica por poder); estrelas e recompensas MEDIDAS (guild_war.json)"}


@guild_war_router.get("/ranking")          # GetWarRankingAsync (MEDIDO shape; solo -> vazio)
async def guild_war_ranking(request: Request):
    from main import load
    db = load()
    gs = sorted(_guilds(db).values(), key=lambda g: int((g.get("warRecord") or {}).get("points") or 0), reverse=True)
    entries = []
    for i, g in enumerate(gs, 1):
        rec = g.get("warRecord") or {}
        entries.append({"rank": i, "guildId": g["id"], "guildName": g["name"], "serverId": "S5",
                        "iconUrl": None, "activeEmblem": g.get("activeEmblem"),
                        "points": int(rec.get("points") or 0), "wars": int(rec.get("wars") or 0),
                        "wins": int(rec.get("wins") or 0), "draws": int(rec.get("draws") or 0),
                        "losses": int(rec.get("losses") or 0), "byes": int(rec.get("byes") or 0),
                        "starsFor": 0, "starsAgainst": 0, "starBalance": 0,
                        "rating": int(rec.get("rating") or 1000), "streak": int(rec.get("streak") or 0),
                        "guildRank": {"rank": "rookie", "tier": 0}})
    return {"success": True, "seasonId": _WAR.get("config", {}).get("seasonId"),
            "serverId": None, "entries": entries}


@guild_war_router.get("/rewards")          # GetWarRewardsAsync (MEDIDO)
async def guild_war_rewards(request: Request):
    r = _WAR.get("rewards", {})
    return {"success": True, "individual": r.get("individual", {}),
            "guild": r.get("guild", {}), "season": r.get("season", [])}


@router.post("/{gid}/lab/buffs/{bid}/purchase")   # PurchaseLabBuffAsync (gated por renown)
async def guild_lab_purchase(gid: str, bid: str, request: Request):
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    g = _find_guild(db, gid)
    if not g:
        return {"success": False, "error": "GUILD_NOT_FOUND"}
    if not u or _uid(u) != g.get("leaderId"):
        return {"success": False, "error": "NOT_LEADER"}
    b = next((x for x in _LABBUFFS if x["id"] == bid), None)
    if not b:
        return {"success": False, "error": "BUFF_NOT_FOUND"}
    cur = int(g.get("labBuffLevels", {}).get(bid, 0))
    nxt = next((x for x in b.get("levels", []) if int(x["level"]) == cur + 1), None)
    if not nxt:
        return {"success": False, "error": "MAX_LEVEL"}
    lab_lv = int(g.get("facilities", {}).get("laboratorio", 1))
    if lab_lv < int(nxt.get("requiresLabLevel") or 1):
        return {"success": False, "error": "LAB_LEVEL_TOO_LOW",
                "message": f"Requer Laboratorio Nv.{nxt.get('requiresLabLevel')}."}
    renown_cost = int(nxt.get("renownCost") or 0)
    contrib_cost = int(nxt.get("cost") or 0)
    if int(g.get("renownBalance") or 0) < renown_cost:
        return {"success": False, "error": "INSUFFICIENT_RENOWN", "message": f"Renome insuficiente. Custo: {renown_cost}."}
    if int(g.get("contributionBalance") or 0) < contrib_cost:
        return {"success": False, "error": "INSUFFICIENT_CONTRIBUTION", "message": f"Contribuicao insuficiente. Custo: {contrib_cost}."}
    g["renownBalance"] = int(g["renownBalance"]) - renown_cost
    g["contributionBalance"] = int(g["contributionBalance"]) - contrib_cost
    g.setdefault("labBuffLevels", {})[bid] = cur + 1
    save(db)
    return {"success": True, "buffId": bid, "level": cur + 1, "value": int(nxt.get("value") or 0),
            "renownBalance": int(g["renownBalance"]), "contributionBalance": int(g["contributionBalance"])}
