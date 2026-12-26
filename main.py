"""Servidor privado Ninja Return Legends 3.3.2 (fluxo de conta/sessao + sistemas).

Campos de resposta: DTOs medidos no metadata 3.3.2 (auto-property -> PascalCase;
campo publico -> nome declarado/camelCase; ver HANDOFF.md). Rotas: route_map +
literais 3.3.2. Corpo das requisicoes lido de forma tolerante; token sem validacao
de assinatura. Rotas sem handler dedicado respondem NOT_IMPLEMENTED (autostub,
incluido por ULTIMO) e sao registradas em unimplemented.log.
"""
import json, os, time, uuid, base64
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

BASE = Path(__file__).parent
DB_FILE = BASE / "db.json"
SERVER_ID = "local-1"

# ---- Persistencia -------------------------------------------------------------
# Ordem de preferencia: Cloudflare R2 (S3) -> Postgres (Neon) -> arquivo local.
# O db inteiro ({users, sessions, ...}) e um unico blob JSON.
# Cache em memoria: carrega 1x da origem e serve da RAM; save() grava (write-through).
# Render free e instancia unica, entao o cache fica consistente; ao reiniciar,
# recarrega da origem (por isso os dados sobrevivem a deploy/hibernacao).
_DEFAULT_DB = {"users": {}, "sessions": {}}
_DB_CACHE = None

# R2 (Cloudflare): defina estas envs no Render (nao no codigo):
#   R2_ENDPOINT        https://<accountid>.r2.cloudflarestorage.com
#   R2_ACCESS_KEY_ID   (token S3 do R2)
#   R2_SECRET_ACCESS_KEY
#   R2_BUCKET          nome do bucket
#   R2_DB_KEY          opcional, default "db.json"
R2_ENDPOINT = os.environ.get("R2_ENDPOINT")
R2_ACCESS_KEY_ID = os.environ.get("R2_ACCESS_KEY_ID")
R2_SECRET_ACCESS_KEY = os.environ.get("R2_SECRET_ACCESS_KEY")
R2_BUCKET = os.environ.get("R2_BUCKET")
R2_DB_KEY = os.environ.get("R2_DB_KEY", "db.json")
USE_R2 = bool(R2_ENDPOINT and R2_ACCESS_KEY_ID and R2_SECRET_ACCESS_KEY and R2_BUCKET)

DATABASE_URL = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")
_pg_ready = False


def _r2_client():
    import boto3
    return boto3.client(
        "s3", endpoint_url=R2_ENDPOINT,
        aws_access_key_id=R2_ACCESS_KEY_ID,
        aws_secret_access_key=R2_SECRET_ACCESS_KEY,
        region_name="auto",
    )


def _pg_conn():
    import psycopg
    return psycopg.connect(DATABASE_URL, autocommit=True)


def _pg_init():
    global _pg_ready
    if _pg_ready:
        return
    with _pg_conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS kv (k text PRIMARY KEY, v jsonb)")
    _pg_ready = True


def _db_from_origin():
    """Le o db da origem persistente (R2 -> Postgres -> arquivo)."""
    if USE_R2:
        try:
            obj = _r2_client().get_object(Bucket=R2_BUCKET, Key=R2_DB_KEY)
            db = json.loads(obj["Body"].read().decode("utf-8"))
            db.setdefault("users", {}); db.setdefault("sessions", {})
            return db
        except Exception as e:
            msg = str(e)
            if "NoSuchKey" in msg or "Not Found" in msg or "404" in msg:
                return dict(_DEFAULT_DB)  # primeiro uso: bucket vazio
            print(f"[DB] load R2 falhou: {e}", flush=True)
    if DATABASE_URL:
        try:
            _pg_init()
            with _pg_conn() as c:
                row = c.execute("SELECT v FROM kv WHERE k='db'").fetchone()
            if row and row[0]:
                db = row[0] if isinstance(row[0], dict) else json.loads(row[0])
                db.setdefault("users", {}); db.setdefault("sessions", {})
                return db
            return dict(_DEFAULT_DB)
        except Exception as e:
            print(f"[DB] load Postgres falhou: {e}", flush=True)
    return json.loads(DB_FILE.read_text()) if DB_FILE.exists() else dict(_DEFAULT_DB)


def _db_to_origin(db):
    """Grava o db na origem persistente (write-through)."""
    if USE_R2:
        try:
            _r2_client().put_object(
                Bucket=R2_BUCKET, Key=R2_DB_KEY,
                Body=json.dumps(db).encode("utf-8"),
                ContentType="application/json",
            )
            return
        except Exception as e:
            print(f"[DB] save R2 falhou: {e}", flush=True)
    if DATABASE_URL:
        try:
            _pg_init()
            with _pg_conn() as c:
                c.execute(
                    "INSERT INTO kv (k, v) VALUES ('db', %s) "
                    "ON CONFLICT (k) DO UPDATE SET v = EXCLUDED.v",
                    (json.dumps(db),),
                )
            return
        except Exception as e:
            print(f"[DB] save Postgres falhou: {e}", flush=True)
    DB_FILE.write_text(json.dumps(db, indent=1))
KNOWN = {r["routes"][0] for r in json.loads((BASE / "route_map.json").read_text())} if (BASE / "route_map.json").exists() else set()

app = FastAPI(title="NRL private server")
import characters
app.include_router(characters.router)


def _migrate_character_exp(db):
    """Migra contas antigas: ch['exp'] passa a ser exp TOTAL CUMULATIVO (Personagem.SetExp
    @0x4004ef4 espera total acumulado). Antes guardavamos so o progresso dentro do nivel
    (curva aproximada 100*nivel). total = ExpTotal(nivel) + exp_intra, com teto no
    maxLevel do tier. Idempotente via ch['expCum']."""
    changed = False
    try:
        import equipment as eqmod
        for u in (db.get("users") or {}).values():
            for ch in (u.get("characters") or []):
                if ch.get("expCum"):
                    continue
                try:
                    entry = characters.find_entry(str(ch.get("id"))) or {}
                    star = characters.char_star(ch, entry)
                    tier = eqmod._tier_key(star)
                    max_level = (eqmod._CHAR_STARS.get(tier) or (100, 1.0, 0))[0]
                    lvl = int(ch.get("level") or 1)
                    total = eqmod._equip_total_exp_for_level(lvl) + int(ch.get("exp") or 0)
                    cap = eqmod._equip_total_exp_for_level(max_level)
                    ch["exp"] = min(total, cap)
                    ch["expCum"] = True
                    changed = True
                except Exception:
                    continue
    except Exception:
        return False
    return changed


def load():
    global _DB_CACHE
    if _DB_CACHE is None:
        _DB_CACHE = _db_from_origin()
        if _migrate_character_exp(_DB_CACHE):
            try:
                _db_to_origin(_DB_CACHE)   # persiste a migracao 1x (exp cumulativo)
            except Exception:
                pass
    return _DB_CACHE


def save(db):
    global _DB_CACHE
    _DB_CACHE = db
    _db_to_origin(db)


def now_ms():
    return int(time.time() * 1000)


def _decode_jwt_uid(token: str):
    """Extrai o uid estavel do ID token do Firebase SEM validar assinatura (o
    servidor e privado e confia no cliente; so precisamos da identidade da conta).
    O uid do Firebase vem na claim user_id/sub (ou localId)."""
    try:
        parts = (token or "").split(".")
        if len(parts) < 2:
            return None
        pad = parts[1] + "=" * (-len(parts[1]) % 4)
        claims = json.loads(base64.urlsafe_b64decode(pad).decode("utf-8", "replace"))
        for k in ("user_id", "uid", "sub", "localId"):
            v = claims.get(k)
            if v:
                return str(v)
    except Exception:
        return None
    return None


def uid_from(request: Request):
    """Identidade da conta, em ordem: header x-user-id -> uid do token Firebase
    (Authorization: Bearer <jwt>) -> None. NUNCA retorna 'anon'."""
    xid = request.headers.get("x-user-id")
    if xid:
        return xid
    auth = request.headers.get("authorization") or ""
    if auth[:7].lower() == "bearer ":
        u = _decode_jwt_uid(auth[7:].strip())
        if u:
            return u
    return None


def find_user(db, request: Request):
    """Acha a conta por userId (chave) ou accountUserId (uid do Firebase). Sem
    identidade -> None -> exists:false -> onboarding. Com identidade real que nao
    casa -> None (conta NOVA): nao ha mais fallback para 'unico usuario', que
    mascarava contas novas com a conta existente e fazia o tutorial ser pulado."""
    uid = uid_from(request) or ""
    if not uid:
        return None
    u = db["users"].get(uid)
    if u:
        return u
    return next((x for x in db["users"].values() if x.get("accountUserId") == uid), None)


from collections import deque
RECENT = deque(maxlen=400)


@app.middleware("http")
async def audit(request: Request, call_next):
    from starlette.responses import Response as _Resp
    # captura o corpo da REQUISICAO (so POST/PUT) antes de processar; Starlette cacheia,
    # entao o handler ainda consegue ler via request.json()
    rb = ""
    if request.method in ("POST", "PUT", "PATCH"):
        try:
            raw = await request.body()
            rb = raw.decode("utf-8", "replace")[:400]
        except Exception:
            rb = ""
    t0 = time.time()
    resp = await call_next(request)
    chunks = [c async for c in resp.body_iterator]
    body = b"".join(chunks)
    dur_ms = int((time.time() - t0) * 1000)
    txt = body.decode("utf-8", "replace")
    flag = None
    if "NOT_IMPLEMENTED" in txt: flag = "NOT_IMPL"
    elif '"success":false' in txt.replace(" ", ""): flag = "SUCCESS_FALSE"
    entry = {"t": now_ms(), "m": request.method, "p": request.url.path,
             "s": resp.status_code, "ms": dur_ms, "flag": flag,
             "b": txt[:2200] if any(w in request.url.path.lower() for w in ("battle", "journey", "stage")) else txt[:260]}
    if rb:
        entry["rb"] = rb
    # DIAGNOSTICO: em rotas de conta, registra qual identidade o cliente mandou
    # (header x-user-id, presenca/uid do token Firebase) para confirmar a fonte.
    _pl = request.url.path
    if ("/user/create" in _pl or "/user/starter" in _pl or _pl.endswith("/user/state")
            or "/shop/purchase" in _pl or "/purchase/banner" in _pl or "/purchase/random" in _pl):
        _h = request.headers
        _auth = _h.get("authorization") or ""
        entry["hdr"] = {
            "x-user-id": _h.get("x-user-id"),
            "auth_present": bool(_auth),
            "fb_uid": (_decode_jwt_uid(_auth[7:].strip()) if _auth[:7].lower() == "bearer " else None),
            "resolved": uid_from(request),
            "id_headers": [k for k in _h.keys() if any(s in k.lower() for s in ("user", "auth", "token", "account"))],
        }
    RECENT.append(entry)
    print(request.method, request.url.path, resp.status_code, f"{dur_ms}ms", flag or "")
    return _Resp(content=body, status_code=resp.status_code,
                 headers=dict(resp.headers), media_type=resp.media_type)


@app.get("/api/_debug/recent")
def debug_recent():
    return {"count": len(RECENT), "recent": list(RECENT)}


@app.get("/api/_debug/bad")
def debug_bad():
    """So as respostas problematicas: NOT_IMPLEMENTED, success:false, ou lentas (>5s)."""
    bad = [r for r in RECENT if r.get("flag") or (r.get("ms", 0) > 5000)]
    return {"count": len(bad), "bad": bad}


@app.get("/api/_debug/battles")
def debug_battles():
    """So rotas de batalha/journey (com body da requisicao quando POST)."""
    want = ("battle", "journey", "stage", "pve", "campaign")
    out = [r for r in RECENT if any(w in r.get("p", "").lower() for w in want)]
    return {"count": len(out), "battles": out}


@app.get("/api/_debug/resolve")
def debug_resolve(target: str = "Mission0", journeyName: str = ""):
    """Mostra o roster de inimigos que o servidor monta p/ um targetId (verificacao
    de versao/deploy: confirma personagens+slots sem precisar de uma batalha real)."""
    import battles
    body = {"targetId": target, "journeyName": journeyName or None}
    enemies = battles._resolve_enemies(target, None, body=body)
    j = battles._find_journey(body)
    return {"target": target, "journeyName": journeyName or None,
            "journeyMatched": (j or {}).get("name"),
            "count": len(enemies),
            "enemies": [{"catalogId": e.get("catalogId"), "slot": e.get("slot"),
                         "star": e.get("star")} for e in enemies]}


# Reset de contas para teste. Opera EM PROCESSO (load/save) -> zera tambem o _DB_CACHE,
# entao nao precisa de restart: a proxima re-onboard ja ve users vazio (exists:false).
RESET_TOKEN = os.environ.get("RESET_TOKEN", "ks_nexus_reset_8f3a")


@app.post("/api/_debug/reset")
async def debug_reset(request: Request):
    if request.query_params.get("t") != RESET_TOKEN:
        return {"ok": False, "error": "forbidden"}
    db = load()
    nu = len(db.get("users", {})); ns = len(db.get("sessions", {}))
    db["users"] = {}; db["sessions"] = {}
    save(db)  # grava origem + atualiza _DB_CACHE para o db vazio (flush do cache quente)
    return {"ok": True, "cleared_users": nu, "cleared_sessions": ns}


@app.post("/api/_debug/grant")
async def debug_grant(request: Request):
    """Ferramenta de DEV (nao e dado de jogo): enche uma conta de teste de recursos pra
    testar os sistemas (invocar/evoluir/equipar/etc.) sem grind. Acha a conta por
    x-user-id (sessao) ou por ?nickname=/?userId=. Defaults parrudos; aceita body opcional
    {gold, silver, energy, charCount, characters:[ids], itemAmount}."""
    if request.query_params.get("t") != RESET_TOKEN:
        return {"ok": False, "error": "forbidden"}
    try:
        body = await request.json()
    except Exception:
        body = {}
    db = load()
    u = find_user(db, request)
    if u is None:
        uid = request.query_params.get("userId"); nick = request.query_params.get("nickname")
        for x in db.get("users", {}).values():
            if (uid and x.get("userId") == uid) or (nick and x.get("nickname") == nick):
                u = x; break
    if u is None:
        return {"ok": False, "error": "user_not_found (passe ?nickname= ou ?userId=, ou x-user-id)"}
    u["gold"] = int(body.get("gold", 10_000_000))
    u["silver"] = int(body.get("silver", 10_000_000))
    u["energy"] = int(body.get("energy", 9999))

    # resourcesOnly=True: so recursos (gold/silver/energy), SEM mexer em nivel, unlocks,
    # personagens ou itens — pra encher uma conta normal que vai ser testada "na raca".
    if bool(body.get("resourcesOnly", False)):
        save(db)
        return {"ok": True, "userId": u["userId"], "nickname": u.get("nickname"),
                "gold": u["gold"], "silver": u["silver"], "energy": u["energy"],
                "resourcesOnly": True}

    u["nivel"] = int(body.get("nivel", 100))         # nivel alto -> libera modos por nivel (arena/mount/guild/weekend)
    u["debugUnlockAll"] = bool(body.get("unlockAll", True))  # libera TODOS os modos no /api/unlocks (conta de teste)
    import characters as _charlib
    char_ids = body.get("characters")
    if char_ids is None:
        cat = _charlib.catalog()
        char_ids = [c["id"] for c in cat if c.get("isInSummonPool")][: int(body.get("charCount", 25))]
    existing = {c["id"] for c in u.get("characters", [])}
    granted = 0
    for cid in char_ids:
        if str(cid) not in existing:
            _charlib.grant(u, str(cid)); granted += 1
    amt = int(body.get("itemAmount", 999))
    bag = u.setdefault("bag", {}); item_count = 0
    items_file = BASE / "data" / "items_catalog.json"
    if items_file.exists():
        for it in json.loads(items_file.read_text(encoding="utf-8")):
            iid = str(it.get("id") or "")
            if iid:
                bag[iid] = int(bag.get(iid, 0)) + amt; item_count += 1
    save(db)
    return {"ok": True, "userId": u["userId"], "nickname": u.get("nickname"),
            "gold": u["gold"], "silver": u["silver"], "energy": u["energy"], "nivel": u["nivel"],
            "unlockAllModes": u["debugUnlockAll"],
            "characters_granted": granted, "characters_total": len(u.get("characters", [])),
            "items_granted": item_count}


# ---- servidor ----------------------------------------------------------------
@app.get("/api/server/status")
def server_status():
    return {"success": True, "serverId": SERVER_ID, "maintenance": False, "message": "", "error": None}


@app.get("/api/server/time")
def server_time():
    return {"success": True, "serverTimeMs": now_ms(), "error": None}


@app.post("/api/server/init")
def server_init():
    return {"success": True, "serverId": SERVER_ID, "serverTimeMs": now_ms(), "nickColor": "#FFFFFF", "error": None}


@app.get("/api/server/list")
def server_list():
    return {"success": True, "error": None, "servers": [{
        "serverId": SERVER_ID, "nome": "Servidor Privado", "capacidade": 1000, "jogadoresAtivos": len(load()["users"]),
        "ativo": True, "manutencao": False, "adminOnly": False, "criadoEmMs": 0}]}


@app.get("/api/runtime-config/client")
def runtime_config():
    return {"success": True, "config": {"homeVideos": [], "uiTexts": {}, "chatBannedWords": [],
            "chatLanguageRooms": [], "dailyCheckin": None, "featureFlags": {}}}


# ---- conta / sessao ---------------------------------------------------------------
@app.get("/api/account/servers")      # AccountServersResponse
def account_servers(request: Request):
    db = load(); u = find_user(db, request)
    if not u:
        return {"success": True, "activeServerId": None, "servers": [],
                "starterPendingUserId": None, "starterPendingServerId": None}
    pending = not u.get("characters")   # conta criada mas starter ainda nao escolhido
    return {"success": True, "activeServerId": SERVER_ID,
            "servers": [{"serverId": SERVER_ID, "userId": u["userId"], "nickname": u["nickname"],
                         "nivel": u["nivel"], "lastPlayed": u["createdMs"]}],
            "starterPendingUserId": u["userId"] if pending else None,
            "starterPendingServerId": SERVER_ID if pending else None}


@app.post("/api/account/session/activate")   # ActivateSessionResponse
async def account_activate(request: Request):
    return {"success": True, "error": None, "message": None}


@app.post("/api/auth/session/acquire")        # AcquireSessionResponse
async def session_acquire(request: Request):
    body = await request.json()
    db = load(); sid = str(uuid.uuid4())
    user_id = body.get("accountUserId")
    db["sessions"][sid] = {"userId": user_id, "serverId": body.get("serverId") or SERVER_ID,
                           "deviceId": body.get("deviceId"), "t": now_ms()}
    save(db)
    return {"sessionId": sid, "userId": user_id, "serverId": db["sessions"][sid]["serverId"],
            "deviceId": body.get("deviceId"), "expiresAt": now_ms() + 15 * 60 * 1000}


@app.post("/api/auth/session/heartbeat")      # HeartbeatSessionResponse (MEDIDO parte5)
async def session_heartbeat():
    # MEDIDO: {success, expiresAt:{_seconds,_nanoseconds}} (timestamp Firestore), +15min
    exp_ms = now_ms() + 15 * 60 * 1000
    return {"success": True,
            "expiresAt": {"_seconds": exp_ms // 1000, "_nanoseconds": (exp_ms % 1000) * 1_000_000}}


@app.post("/api/auth/session/logout")         # BaseSessionResponse
async def session_logout():
    return {"success": True, "code": None, "message": None}


# ---- usuario ---------------------------------------------------------------------
@app.post("/api/user/create")                 # CreateUserAccountResponse
async def user_create(request: Request):
    body = await request.json(); db = load()
    # identidade real da conta; se o cliente nao mandar nenhuma, geramos uma UNICA
    # (nunca "anon") para que cada criacao seja uma conta NOVA e nao colida com outra.
    acc = uid_from(request) or body.get("accountUserId")
    if acc:
        for u in db["users"].values():
            if u.get("accountUserId") == acc:
                return {"success": True, "userId": u["userId"], "nickname": u["nickname"],
                        "alreadyExists": True, "error": None, "message": None}
    else:
        acc = "anon:" + str(uuid.uuid4())
    user_id = str(uuid.uuid4())
    db["users"][user_id] = {"userId": user_id, "accountUserId": acc, "nickname": body.get("nickname") or "Ninja",
                            "starterId": body.get("starterId"), "nivel": 1, "exp": 0,
                            "gold": 3000, "silver": 20000, "energy": 480,  # saldos iniciais oficiais (user_state nivel1)
                            "createdMs": now_ms(), "characters": []}
    # Se o starter ja veio na criacao (fluxo direto), aplica a escolha agora.
    # No fluxo newbie vem deferStarter=true -> NAO monta time fixo; espera user/starter.
    if body.get("starterId") and not body.get("deferStarter"):
        characters.set_starter(db["users"][user_id], body["starterId"])
    save(db)
    return {"success": True, "userId": user_id, "nickname": db["users"][user_id]["nickname"],
            "alreadyExists": False, "error": None, "message": None}


@app.post("/api/user/starter")                # ChooseStarterResponse
async def user_starter(request: Request):
    body = await request.json(); db = load()
    # acha a conta: por header; senao a mais recente (onboarding acabou de cria-la)
    u = find_user(db, request)
    if u is None and db["users"]:
        u = max(db["users"].values(), key=lambda x: x.get("createdMs", 0))
    chosen = body.get("starterId")
    leader_uid = None
    if u and chosen:
        characters.set_starter(u, chosen)      # ESCOLHIDO vira lider (slot 0)
        leader_uid = u["leaderUID"]
        save(db)
    return {"success": True, "leaderUID": leader_uid or chosen, "error": None, "message": None}


@app.get("/api/user/state")                   # UserStateResponse
def user_state(request: Request):
    db = load(); u = find_user(db, request)
    if not u:
        return {"success": True, "exists": False, "error": None}
    return {"success": True, "exists": True, "serverId": SERVER_ID, "nickname": u["nickname"], "nivel": u["nivel"],
            "exp": u["exp"], "gold": u["gold"], "silver": u["silver"], "energy": u["energy"], "guildId": None,
            "autoAcceptChallenges": False, "guildWarAvailable": False, "limitedChar": 0, "vipExpiresAt": None,
            "vipActive": False, "vipLevel": 0, "vipGoldRecharged": 0, "vipBadgeHidden": False,
            "firstLoginDate": None, "tutorial": tutorial.tutorial_state(u), "stickers": [], "error": None}


# ---- batalha forjada (tutorial): vitoria montada a partir do time enviado ----------
import battles
app.include_router(battles.router)

# ---- rotas conhecidas sem handler dedicado: stub bem-formado a partir dos DTOs ----------
import catalogs
app.include_router(catalogs.router)   # catalogos nao-vazios, ANTES do autostub

import journeys
app.include_router(journeys.router)   # campanha real (campaignconfig), ANTES do autostub

import spirits
app.include_router(spirits.router)    # sistema Spirits (3.3.2): shapes medidos, ANTES do autostub

import pets
app.include_router(pets.router)       # pets/user (*): ANTES do home (home tem stub /api/pets/user)
import bag
app.include_router(bag.router)        # /api/bag (BagItemDto completo): ANTES do home
import formation
app.include_router(formation.router)  # /api/formation (times, arena, ninja-war)
import survival
app.include_router(survival.router)   # /api/survival (estado/batalha)
import social
app.include_router(social.router)     # friends/lottery, referrals, grow-fund, consume-gold (parte3)
import store
app.include_router(store.router)      # /api/store/* + trade/current: ANTES do static_official
import runes
app.include_router(runes.router)      # /api/runes/*
import atlas
app.include_router(atlas.router)      # /api/atlas/*
import tower
app.include_router(tower.router)      # /api/tower/*
import weekend_ranked
app.include_router(weekend_ranked.router)  # /api/weekend-ranked/* (parte5)
import guild
app.include_router(guild.router)      # /api/guilds/* (parte5)
app.include_router(guild.guild_war_router)   # /api/guild-war/* (parte9)
import extras
app.include_router(extras.ranking_router)   # /api/ranking/rank-rewards (parte5)
app.include_router(extras.players_router)    # /api/players/{id}/battle-profile (parte5)
app.include_router(extras.daily_router)      # daily-limits/panel|raid generico (parte5), apos bag_expansion
import vip
app.include_router(vip.router)        # /api/vip, /api/user/vip*
import profile
app.include_router(profile.router)    # /api/profile/*
import events
app.include_router(events.router)     # event-calendar + energy/purchase
import dojo
app.include_router(dojo.router)       # /api/dojo/* (formacoes + NOT_MEASURED)
import duel5
app.include_router(duel5.router)      # /api/duel5/* (match 5v5 real, parte5)
app.include_router(duel5.chat_router) # /api/chat/challenge/* (convite PvP, parte5)

import home
app.include_router(home.router)       # carga da home/formacao (3.3.2): team, pets/user, bag, energy, configs

import tutorial
app.include_router(tutorial.router)   # tutorial/flags: persiste progresso do onboarding (newbie.*)

import experience
app.include_router(experience.router) # experience/process: EXP -> nivel/level-up, ANTES do autostub

import shop
app.include_router(shop.router)       # game/shop/*: invocacao (banner/summon), ANTES do autostub

import static_official
app.include_router(static_official.router)  # catalogos/configs globais verbatim (oficial), ANTES do autostub

import chests
app.include_router(chests.router)     # GET /api/chests/{id}: preview de bau (conteudo), ANTES do autostub

import rewards
app.include_router(rewards.router)    # POST rewards/seven-day/claim (passo [70] do tutorial), ANTES do autostub

import mail
app.include_router(mail.router)       # mails/*: correio (inbox vazio), ANTES do autostub

import equipment
app.include_router(equipment.router)  # equipamentos/runas: equip/unequip/unlock/xp/upgrade-star, ANTES do autostub

import autostub
app.include_router(autostub.router)
