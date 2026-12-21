"""StoreApi (3.3.2): loja / evento de troca.

  GET  /api/store/trade/current      -> GetCurrentTradeEventResponse (config OFICIAL
                                        data/official/store_trade_current.json + uso da conta)
  GET  /api/store/{storeId}/state    -> GetShopStateResponse
  POST /api/store/purchase           -> StorePurchaseResponse
  POST /api/store/{storeId}/refresh  -> StoreRefreshResponse (custo/regra NAO MEDIDOS)

DADOS MEDIDOS: selectedItems com costs[{currency,amount}], limit, rewardAmount, itemType,
  active e o storeId do evento (store_trade_current.json oficial).
  Moedas: "gold"/"silver"/"energy" -> saldo do user; qualquer outro id -> item na bolsa
  (ex.: 5014 Sino de Natal 2026, 5015 Meia de Natal 2026). Itens do tipo "character" sao
  concedidos como personagem (characters.grant); os demais vao para a bolsa.
NAO MEDIDO:
  - desconto de guilda/VIP: os campos guildDiscountPercent/vipDiscountPercent nao vieram
    no estado oficial capturado -> 0 (aplicar desconto mudaria preco real).
  - semantica exata do limite (aqui: currentUsage += quantity comprada) e do refresh.
  - refreshCost/consumedCurrency (state oficial nao trouxe refreshCost) -> erro explicito.
"""
import json
from pathlib import Path
from fastapi import APIRouter, Request
from common import find_user_loose, CURRENCY_ITEM, bag_add, bag_take, bag_count

router = APIRouter()
_DATA = Path(__file__).parent / "data" / "official"
_CFG = json.loads((_DATA / "store_trade_current.json").read_text(encoding="utf-8"))

# currency string do config -> campo do user (quando for moeda de saldo)
_CURR_FIELD = {"gold": "gold", "silver": "silver", "energy": "energy"}


def _event():
    return _CFG.get("event") or {}


def _selected_items():
    return ((_CFG.get("state") or {}).get("selectedItems")) or []


def _store_id():
    return str(((_CFG.get("state") or {}).get("storeId")) or "")


def _user_store(u):
    return u.setdefault("storeTrade", {"usage": {}, "purchasedItems": [], "refreshCount": 0})


def _balance(u, currency):
    if currency in _CURR_FIELD:
        return int(u.get(_CURR_FIELD[currency]) or 0)
    return bag_count(u, currency)


def _spend(u, currency, amount):
    if currency in _CURR_FIELD:
        u[_CURR_FIELD[currency]] = int(u.get(_CURR_FIELD[currency]) or 0) - amount
        return True
    return bag_take(u, currency, amount)


def _state_response(u):
    cfg_state = _CFG.get("state") or {}
    st = _user_store(u) if u else {"usage": {}, "purchasedItems": [], "refreshCount": 0}
    usage = st.get("usage") or {}
    selected = []
    for it in _selected_items():
        copy = dict(it)
        copy["currentUsage"] = int(usage.get(str(it.get("itemId")), 0) or (it.get("currentUsage") or 0))
        selected.append(copy)
    return {
        "storeId": cfg_state.get("storeId"),
        "selectedItems": selected,
        "purchasedItems": list(st.get("purchasedItems") or []),
        "refreshCount": int(st.get("refreshCount") or 0),
        "refreshCost": int(cfg_state.get("refreshCost") or 0),
        "guildDiscountPercent": int(cfg_state.get("guildDiscountPercent") or 0),
        "vipDiscountPercent": int(cfg_state.get("vipDiscountPercent") or 0),
        "guildShopLevel": int(cfg_state.get("guildShopLevel") or 0),
        "contributionBalance": int(cfg_state.get("contributionBalance") or 0),
    }


@router.get("/api/store/trade/current")     # GetCurrentTradeEventResponse
def store_trade_current(request: Request):
    from main import load
    u = find_user_loose(load(), request)
    return {"success": True, "event": _event(), "state": _state_response(u)}


@router.get("/api/store/{store_id}/state")  # GetShopStateResponse
def store_state(store_id: str, request: Request):
    from main import load
    if store_id != _store_id():
        return {"success": False, "state": None, "error": "STORE_NOT_FOUND"}
    u = find_user_loose(load(), request)
    return {"success": True, "state": _state_response(u), "error": None}


def _purchase_fail(u, item_id, qty, code):
    return {"success": False, "error": code, "itemId": item_id, "quantity": qty,
            "consumed": {}, "newBalances": {}, "inventory": None,
            "limitState": None, "contributionBalance": None}


@router.post("/api/store/purchase")         # StorePurchaseResponse
async def store_purchase(request: Request):
    from main import load, save
    import characters as charlib
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = body if isinstance(body, dict) else {}
    store_id = str(body.get("storeId") or "")
    item_id = str(body.get("itemId") or "")
    try:
        qty = int(body.get("quantity") or 0)
    except Exception:
        qty = 0
    if not store_id or not item_id or qty <= 0:
        return _purchase_fail(None, item_id, qty, "VALIDATION_ERROR")
    if store_id != _store_id():
        return _purchase_fail(None, item_id, qty, "STORE_NOT_FOUND")
    entry = next((it for it in _selected_items() if str(it.get("itemId")) == item_id), None)
    if entry is None:
        return _purchase_fail(None, item_id, qty, "ITEM_NOT_FOUND")
    if not entry.get("active", True):
        return _purchase_fail(None, item_id, qty, "ITEM_INACTIVE")
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return _purchase_fail(None, item_id, qty, "USER_NOT_FOUND")
    st = _user_store(u)
    usage = st.setdefault("usage", {})
    cur_usage = int(usage.get(item_id, 0) or 0)
    limit = int(entry.get("limit") or 0)
    if limit > 0 and cur_usage + qty > limit:
        return _purchase_fail(u, item_id, qty, "LIMIT_REACHED")
    # custo total = costs por unidade * qty
    costs = {}
    for c in entry.get("costs") or []:
        cur = str(c.get("currency"))
        costs[cur] = costs.get(cur, 0) + int(c.get("amount") or 0) * qty
    for cur, amount in costs.items():
        if _balance(u, cur) < amount:
            return _purchase_fail(u, item_id, qty, "INSUFFICIENT_FUNDS")
    # debita tudo
    for cur, amount in costs.items():
        _spend(u, cur, amount)
    new_balances = {cur: _balance(u, cur) for cur in costs}
    # entrega
    reward_amount = int(entry.get("rewardAmount") or 1) * qty
    itype = str(entry.get("itemType") or "")
    delivered_qty = reward_amount
    if itype == "character":
        for _ in range(reward_amount):
            charlib.grant(u, item_id)
        delivered_to = "character"
    else:
        bag_add(u, item_id, reward_amount)
        delivered_to = "currency" if item_id in CURRENCY_ITEM else "bag"
        delivered_qty = int(u.get(CURRENCY_ITEM[item_id]) or 0) if item_id in CURRENCY_ITEM \
            else bag_count(u, item_id)
    usage[item_id] = cur_usage + qty
    purchased = st.setdefault("purchasedItems", [])
    if item_id not in purchased:
        purchased.append(item_id)
    save(db)
    remaining = (limit - usage[item_id]) if limit > 0 else -1
    return {
        "success": True, "error": None, "itemId": item_id, "quantity": qty,
        "consumed": costs, "newBalances": new_balances,
        "inventory": {"itemId": item_id, "Quantidade": delivered_qty,
                      "deliveredTo": delivered_to},
        "limitState": {"currentUsage": usage[item_id], "limit": limit,
                       "remaining": remaining},
        "contributionBalance": None,
    }


@router.post("/api/store/{store_id}/refresh")   # StoreRefreshResponse
def store_refresh(store_id: str, request: Request):
    from main import load
    u = find_user_loose(load(), request)
    if store_id != _store_id():
        return {"success": False, "state": None, "consumedCurrency": None,
                "consumedAmount": 0, "error": "STORE_NOT_FOUND"}
    return {"success": False, "state": _state_response(u), "consumedCurrency": None,
            "consumedAmount": 0, "error": "STORE_REFRESH_NOT_MEASURED"}
