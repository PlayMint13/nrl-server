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
from common import find_user_loose, bag_count

router = APIRouter(prefix="/api/runes")
_DATA = Path(__file__).parent / "data" / "official"
_CAT = {str(i["id"]): i for i in
        json.loads((_DATA / "bag_items_catalog.json").read_text(encoding="utf-8"))["items"]}
_RUNES = {k: v for k, v in _CAT.items() if v.get("isRune")}
_RUNE_RE = re.compile(r"^(Rune[A-Za-z]+)-(\d+)$")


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


@router.get("/recommendations")             # GetRecommendationsAsync
def runes_recommendations(request: Request):
    equipment_id = request.query_params.get("equipmentId") or None
    return {"success": False, "equipmentId": equipment_id, "combos": [],
            "error": "RUNE_RECOMMENDATIONS_NOT_MEASURED"}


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
    from main import load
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
    return {"success": False, "newSilver": silver, "consumedRuneId": rune_id,
            "consumedQuantity": 0, "nextRuneId": None, "quantitySynthesized": 0,
            "error": "RUNE_UPGRADE_TABLE_NOT_MEASURED" if rune_id in _RUNES and qty > 0
                     else "VALIDATION_ERROR"}


@router.post("/convert")                    # ConvertAsync -> ConvertRuneResponse
async def runes_convert(request: Request):
    from main import load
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
    ok_req = origin in _RUNES and target in _RUNES and qty > 0
    return {"success": False, "newGold": gold, "newBalance": gold, "totalCost": 0,
            "originRuneId": origin, "originItemId": origin,
            "originQuantity": bag_count(u, origin) if u else 0,
            "targetRuneId": target, "targetItemId": target,
            "targetQuantity": bag_count(u, target) if u else 0,
            "quantity": qty,
            "error": "RUNE_CONVERT_TABLE_NOT_MEASURED" if ok_req else "VALIDATION_ERROR"}


@router.get("/{rune_id}")                   # GetByIdAsync -> GetRuneByIdResponse
def runes_by_id(rune_id: str, request: Request):
    from main import load
    u = find_user_loose(load(), request)
    return {"itemId": rune_id, "quantity": bag_count(u, rune_id) if u else 0}
