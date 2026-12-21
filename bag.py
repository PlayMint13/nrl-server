"""BagApi (3.3.2, shapes medidos no metadata):
  GET  /api/bag                   -> GetBagResponse {success, items:[BagItemDto], slotsBag, maxSlots}
  GET  /api/bag/items?ids=a,b     -> GetBagResponse filtrado (RefreshCreditedItemsAsync)
  POST /api/bag/sell              body {txnId, items:[{itemId, quantity}]} -> SellBagResponse
  POST /api/bag/expand-slots      body {quantity} -> ExpandBagSlotsResponse
  POST /api/bag/add-items         body {txnId, items:[{itemId, quantity}], reason}
                                  ou {itemId, quantity, reason} -> AddBagItemsResponse

BagItemDto {id, Quantidade, isRune, runeData{name,attributeType,expValue,silverValue,type},
            isFood, foodData{name,expValue}} — runeData/foodData medidos no bag_items_catalog.

DADOS MEDIDOS:
  - silverValue por item (bag_items_catalog) = valor de venda no Sell (mesma fonte que o
    CharacterSell usa em values.silver).
  - Runa: isRune=true, attributeType, expValue, silverValue, type='Runa'.
  - Comida: type='Comida', expValue.
  - slotsBag=0 / maxSlots=98 na conta capturada (conta1_bag).
NAO MEDIDO (erro explicito, sem inventar):
  - custo/quantidade por expansao de mochila (BagExpandManager carrega custos de asset do
    cliente; nao ha config no servidor) -> BAG_EXPANSION_COST_NOT_MEASURED.
"""
import json
from pathlib import Path
from fastapi import APIRouter, Request
from common import (find_user_loose, CURRENCY_ITEM, bag_of, bag_count, bag_add,
                    bag_take)

router = APIRouter()
_DATA = Path(__file__).parent / "data" / "official"
_CAT = {str(i["id"]): i for i in
        json.loads((_DATA / "bag_items_catalog.json").read_text(encoding="utf-8"))["items"]}


def _bag_item_dto(item_id, qty):
    e = _CAT.get(str(item_id)) or {}
    is_rune = bool(e.get("isRune"))
    is_food = e.get("type") == "Comida"
    return {
        "id": str(item_id),
        "Quantidade": int(qty),
        "isRune": is_rune,
        "runeData": ({"name": e.get("name"), "attributeType": e.get("attributeType"),
                      "expValue": int(e.get("expValue") or 0),
                      "silverValue": int(e.get("silverValue") or 0),
                      "type": e.get("type")} if is_rune else None),
        "isFood": is_food,
        "foodData": ({"name": e.get("name"), "expValue": int(e.get("expValue") or 0)}
                     if is_food else None),
    }


def bag_items_dto(user, only_ids=None):
    bag = (user or {}).get("bag") or {}
    out = []
    for k, v in bag.items():
        if str(k) in CURRENCY_ITEM:          # moeda vive no saldo do user, nao na bolsa
            continue
        if only_ids is not None and str(k) not in only_ids:
            continue
        q = int(v or 0)
        if q > 0:
            out.append(_bag_item_dto(k, q))
    return out


def _slots(user):
    """slotsBag = slots extras comprados; maxSlots = 98 (medido na conta capturada) + extras."""
    extra = int((user or {}).get("bagSlots") or 0)
    return extra, 98 + extra


def _bag_response(user, only_ids=None, error=None, success=True):
    extra, max_slots = _slots(user)
    return {"success": success, "items": bag_items_dto(user, only_ids),
            "slotsBag": extra, "maxSlots": max_slots}


@router.get("/api/bag")                    # GetBagResponse
def bag_get(request: Request):
    from main import load
    u = find_user_loose(load(), request)
    if u is None:
        return {"success": True, "items": [], "slotsBag": 0, "maxSlots": 98}
    return _bag_response(u)


@router.get("/api/bag/items")              # RefreshCreditedItemsAsync -> GetBagResponse
def bag_items(request: Request):
    from main import load
    u = find_user_loose(load(), request)
    raw = request.query_params.get("ids") or ""
    ids = {x.strip() for x in raw.split(",") if x.strip()}
    if u is None:
        return {"success": True, "items": [], "slotsBag": 0, "maxSlots": 98}
    return _bag_response(u, only_ids=ids if ids else None)


# ---- venda ---------------------------------------------------------------------

def _sell_fail(u, err):
    extra, max_slots = _slots(u)
    return {"success": False, "data": {"silverAdded": 0,
                                       "currentSilver": int((u or {}).get("silver") or 0),
                                       "soldItems": []}, "error": err}


@router.post("/api/bag/sell")              # SellBagResponse
async def bag_sell(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    if isinstance(body, list):
        items = body
    elif isinstance(body, dict):
        items = body.get("items") or []
    else:
        items = []
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return _sell_fail(None, "USER_NOT_FOUND")
    if not items:
        return _sell_fail(u, "VALIDATION_ERROR")
    # valida tudo antes de mutar (transacao tudo-ou-nada)
    plan = []
    for it in items:
        iid = str((it or {}).get("itemId") or "")
        try:
            qty = int((it or {}).get("quantity") or 0)
        except Exception:
            qty = 0
        if not iid or qty <= 0:
            return _sell_fail(u, "VALIDATION_ERROR")
        if iid in CURRENCY_ITEM:
            return _sell_fail(u, "CURRENCY_NOT_SELLABLE")
        entry = _CAT.get(iid)
        if entry is None or int(entry.get("silverValue") or 0) <= 0:
            return _sell_fail(u, "ITEM_NOT_SELLABLE")
        if bag_count(u, iid) < qty:
            return _sell_fail(u, "INSUFFICIENT_ITEMS")
        plan.append((iid, qty, int(entry["silverValue"])))
    silver_added = 0
    sold = []
    for iid, qty, price in plan:
        bag_take(u, iid, qty)
        silver_added += price * qty
        sold.append({"itemId": iid, "quantity": qty})
    u["silver"] = int(u.get("silver") or 0) + silver_added
    save(db)
    return {"success": True, "data": {"silverAdded": silver_added,
                                      "currentSilver": int(u["silver"]),
                                      "soldItems": sold}, "error": None}


# ---- expansao de mochila (custo NAO MEDIDO) ------------------------------------

@router.post("/api/bag/expand-slots")      # ExpandBagSlotsResponse
async def bag_expand(request: Request):
    from main import load
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    db = load()
    u = find_user_loose(db, request)
    extra, max_slots = _slots(u)
    return {"success": False,
            "data": {"goldSpent": 0, "currentGold": int((u or {}).get("gold") or 0),
                     "slotsBag": extra, "maxSlots": max_slots},
            "error": "BAG_EXPANSION_COST_NOT_MEASURED"}


# ---- credito de itens ----------------------------------------------------------

@router.post("/api/bag/add-items")         # AddBagItemsResponse
async def bag_add_items(request: Request):
    from main import load, save
    try:
        body = await request.json()
    except Exception:
        body = {}
    if isinstance(body, list):
        items = body
    elif isinstance(body, dict):
        if isinstance(body.get("items"), list):
            items = body["items"]
        elif body.get("itemId") is not None:
            items = [{"itemId": body.get("itemId"), "quantity": body.get("quantity")}]
        else:
            items = []
    else:
        items = []
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return {"success": False, "data": {"addedItems": []}, "error": "USER_NOT_FOUND"}
    added = []
    for it in items:
        iid = str((it or {}).get("itemId") or "")
        try:
            qty = int((it or {}).get("quantity") or 0)
        except Exception:
            qty = 0
        if not iid or qty <= 0:
            return {"success": False, "data": {"addedItems": []}, "error": "VALIDATION_ERROR"}
        bag_add(u, iid, qty)
        total = (int(u.get(CURRENCY_ITEM[iid]) or 0) if iid in CURRENCY_ITEM
                 else bag_count(u, iid))
        added.append({"itemId": iid, "quantity": qty, "newTotal": total})
    save(db)
    return {"success": True, "data": {"addedItems": added}, "error": None}
