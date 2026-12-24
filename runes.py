"""RuneApi (3.3.2, shapes medidos no metadata):
  GET  /api/runes                              -> GetRunesResponse {runes:[{itemId,quantity}]}
  GET  /api/runes/recommendations?equipmentId= -> RuneRecommendationsResponse
  POST /api/runes/recommendations/like         -> RuneComboLikeResponse
  POST /api/runes/upgrade                      -> UpgradeRuneResponse
  POST /api/runes/convert                      -> ConvertRuneResponse
  GET  /api/runes/{runeId}                     -> GetRuneByIdResponse {itemId, quantity}

DADOS MEDIDOS: catalogo de runas (bag_items_catalog: RuneA/C/D/E/P/HP/Sep-1..10, isRune,
attributeType, expValue=100, silverValue=100, amount = valor do atributo).
NAO MEDIDO (erro explicito, sem inventar custo/taxa):
  - custo silver e quantidade consumida por sintese (RuneIdDictionary.CustoPorNivel e
    asset do cliente, nao veio nos artefatos) -> RUNE_UPGRADE_TABLE_NOT_MEASURED.
  - custo/regra de conversao entre runas -> RUNE_CONVERT_TABLE_NOT_MEASURED.
  - combinacoes recomendadas (calculadas no servidor oficial) -> NOT_MEASURED.
"""
import json
import re
from pathlib import Path
from fastapi import APIRouter, Request
from common import find_user_loose, bag_count, bag_add, bag_take

router = APIRouter(prefix="/api/runes")
_DATA = Path(__file__).parent / "data" / "official"
_CAT = {str(i["id"]): i for i in
        json.loads((_DATA / "bag_items_catalog.json").read_text(encoding="utf-8"))["items"]}
_RUNES = {k: v for k, v in _CAT.items() if v.get("isRune")}
_RUNE_RE = re.compile(r"^(Rune[A-Za-z]+)-(\d+)$")

try:
    _RUNE_OPS = json.loads((_DATA / "rune_ops.json").read_text(encoding="utf-8"))
except Exception:
    _RUNE_OPS = {}


def _rune_parts(rune_id):
    """(tipo, nivel) a partir de 'RuneX-N', ou (None, None)."""
    m = _RUNE_RE.match(rune_id or "")
    return (m.group(1), int(m.group(2))) if m else (None, None)


def _convert_unit_cost(level):
    """Custo de conversao por unidade (gold). Valor medido onde houver; senao hipotese 4^nivel."""
    cfg = (_RUNE_OPS.get("convert") or {})
    by = cfg.get("costByLevel") or {}
    if str(level) in by:
        return int(by[str(level)])
    return 4 ** int(level)    # 4^nivel CONFIRMADO (capturas A4 nv1-4: 4,16,64,256)


def _rune_list(u):
    bag = (u or {}).get("bag") or {}
    out = []
    for rid in _RUNES:
        q = int(bag.get(rid, 0) or 0)
        if q > 0:
            out.append({"itemId": rid, "quantity": q})
    return out


@router.get("")                             # GetAllAsync -> GetRunesResponse
def runes_all(request: Request):
    from main import load
    u = find_user_loose(load(), request)
    return {"runes": _rune_list(u) if u else []}


try:
    _RUNE_RECS = json.loads((_DATA / "rune_recommendations.json").read_text(encoding="utf-8"))
except Exception:
    _RUNE_RECS = {}


@router.get("/recommendations")             # GetRecommendationsAsync (MEDIDO)
def runes_recommendations(request: Request):
    equipment_id = request.query_params.get("equipmentId") or _RUNE_RECS.get("equipmentId")
    return {"success": True, "equipmentId": equipment_id,
            "combos": _RUNE_RECS.get("combos", []), "error": None}


@router.post("/recommendations/like")       # ToggleComboLikeAsync
async def runes_recommendation_like(request: Request):
    """Toggle local do like (estado por conta). Contagem global oficial nao e
    reproduzida: likes = 1 se curtido, 0 caso contrario (marcado)."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    eq = str(body.get("equipmentId") or "")
    key = str(body.get("comboKey") or "")
    if not eq or not key:
        return {"success": False, "code": None, "comboKey": key, "liked": False,
                "likes": 0, "error": "VALIDATION_ERROR"}
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "code": None, "comboKey": key, "liked": False,
                "likes": 0, "error": "USER_NOT_FOUND"}
    likes = u.setdefault("runeLikes", {}).setdefault(eq, {})
    liked = not bool(likes.get(key))
    if liked:
        likes[key] = True
    else:
        likes.pop(key, None)
    save(db)
    return {"success": True, "code": None, "comboKey": key, "liked": liked,
            "likes": 1 if liked else 0, "error": None}


@router.post("/upgrade")                    # UpgradeAsync -> UpgradeRuneResponse
async def runes_upgrade(request: Request):
    """Sintese MEDIDA (108/109): consome 4x RuneX-N e produz quantity x RuneX-(N+1), sem
    custo de moeda. quantity = quantas do proximo nivel sintetizar."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    rune_id = str(body.get("runeId") or "")
    try:
        qty = int(body.get("quantity") or 0)
    except Exception:
        qty = 0
    db = load()
    u = find_user_loose(db, request)
    silver = int((u or {}).get("silver") or 0)

    def _fail(err):
        return {"success": False, "newSilver": silver, "consumedRuneId": rune_id,
                "consumedQuantity": 0, "nextRuneId": None, "quantitySynthesized": 0,
                "error": err}

    typ, lvl = _rune_parts(rune_id)
    if rune_id not in _RUNES or qty <= 0 or typ is None:
        return _fail("VALIDATION_ERROR")
    if u is None:
        return _fail("USER_NOT_FOUND")
    next_id = f"{typ}-{lvl + 1}"
    if next_id not in _RUNES:
        return _fail("RUNE_MAX_LEVEL")          # nivel maximo, sem proximo

    per = int((_RUNE_OPS.get("upgrade") or {}).get("consumePerSynth") or 4)
    need = per * qty
    if bag_count(u, rune_id) < need:
        return _fail("INSUFFICIENT_RUNES")

    bag_take(u, rune_id, need)
    bag_add(u, next_id, qty)
    save(db)
    return {"success": True, "consumedRuneId": rune_id, "consumedQuantity": need,
            "nextRuneId": next_id, "quantitySynthesized": qty,
            "newSilver": int(u.get("silver") or 0), "completedMilestones": []}


@router.post("/convert")                    # ConvertAsync -> ConvertRuneResponse
async def runes_convert(request: Request):
    """Conversao MEDIDA (072): mesmo nivel (026), precisa possuir origem (055), custo em gold
    (nivel 3 = 64 medido; outros niveis por hipotese 4^nivel). Converte quantity origem->destino."""
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    origin = str(body.get("originRuneId") or "")
    target = str(body.get("targetRuneId") or "")
    try:
        qty = int(body.get("quantity") or 0)
    except Exception:
        qty = 0
    db = load()
    u = find_user_loose(db, request)
    gold = int((u or {}).get("gold") or 0)

    def _fail(err, msg=None):
        out = {"success": False, "newGold": gold, "newBalance": gold, "totalCost": 0,
               "originRuneId": origin, "targetRuneId": target, "quantity": qty, "error": err}
        if msg:
            out["message"] = msg
        return out

    o_typ, o_lvl = _rune_parts(origin)
    t_typ, t_lvl = _rune_parts(target)
    if origin not in _RUNES or target not in _RUNES or qty <= 0 or o_typ is None or t_typ is None:
        return _fail("VALIDATION_ERROR")
    if u is None:
        return _fail("USER_NOT_FOUND")
    if o_lvl != t_lvl:
        return _fail("RUNE_LEVEL_MISMATCH", "As runas de origem e destino devem ser do mesmo nível.")
    if bag_count(u, origin) < qty:
        return _fail("RUNE_ORIGIN_MISSING", "O usuário não possui a runa de origem.")

    total_cost = _convert_unit_cost(o_lvl) * qty
    if gold < total_cost:
        return _fail("INSUFFICIENT_GOLD")

    bag_take(u, origin, qty)
    bag_add(u, target, qty)
    u["gold"] = gold - total_cost
    save(db)
    return {"success": True, "userId": u.get("userId"),
            "originRuneId": origin, "targetRuneId": target, "quantity": qty,
            "totalCost": total_cost, "goldBefore": gold, "newBalance": int(u["gold"])}


@router.get("/{rune_id}")                   # GetByIdAsync -> GetRuneByIdResponse
def runes_by_id(rune_id: str, request: Request):
    from main import load
    u = find_user_loose(load(), request)
    return {"itemId": rune_id, "quantity": bag_count(u, rune_id) if u else 0}
