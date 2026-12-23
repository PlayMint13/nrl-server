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

# Lojas MEDIDAS (data/official/stores/*.json, capturas A6): storeId -> state.
_STORES = {}
_stores_dir = _DATA / "stores"
if _stores_dir.is_dir():
    for _f in _stores_dir.glob("*.json"):
        try:
            _st = json.loads(_f.read_text(encoding="utf-8")).get("state") or {}
            if _st.get("storeId"):
                _STORES[str(_st["storeId"])] = _st
        except Exception:
            pass

# Refresh MEDIDO das capturas (erro "Insufficient <cur> to refresh shop. Required: 100"):
# lojas refreshaveis e a moeda do refresh (custo 100). Demais = "cannot be refreshed manually".
_REFRESH = {
    "dojo_shop": ("3039", 100), "tower_shop": ("3108", 100), "ShopSurvival": ("3", 100),
    "StoreRankingConfig": ("medals", 100), "GhostKingdomConfig": ("lua", 100),
}

# currency string do config -> campo do user (quando for moeda de saldo)
_CURR_FIELD = {"gold": "gold", "silver": "silver", "energy": "energy"}


def _event():
    return _CFG.get("event") or {}


def _store_state_cfg(store_id):
    """State de config de uma loja: evento de troca OU uma das lojas medidas."""
    if store_id == str(((_CFG.get("state") or {}).get("storeId")) or ""):
        return _CFG.get("state") or {}
    return _STORES.get(store_id)


def _selected_items(store_id):
    return ((_store_state_cfg(store_id) or {}).get("selectedItems")) or []


def _store_id():
    return str(((_CFG.get("state") or {}).get("storeId")) or "")


def _user_store(u, store_id=None):
    """Estado por conta e por loja (usage/purchased/refresh)."""
    if store_id is None or store_id == _store_id():
        return u.setdefault("storeTrade", {"usage": {}, "purchasedItems": [], "refreshCount": 0})
    stores = u.setdefault("stores", {})
    return stores.setdefault(store_id, {"usage": {}, "purchasedItems": [], "refreshCount": 0})


def _balance(u, currency):
    if currency in _CURR_FIELD:
        return int(u.get(_CURR_FIELD[currency]) or 0)
    return bag_count(u, currency)


def _spend(u, currency, amount):
    if currency in _CURR_FIELD:
        u[_CURR_FIELD[currency]] = int(u.get(_CURR_FIELD[currency]) or 0) - amount
        return True
    return bag_take(u, currency, amount)


def _state_response(u, store_id=None):
    cfg_state = _store_state_cfg(store_id) if store_id else (_CFG.get("state") or {})
    cfg_state = cfg_state or {}
    sid = str(cfg_state.get("storeId") or store_id or "")
    st = _user_store(u, sid) if u else {"usage": {}, "purchasedItems": [], "refreshCount": 0}
    usage = st.get("usage") or {}
    selected = []
    for it in (cfg_state.get("selectedItems") or []):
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
    if _store_state_cfg(store_id) is None:
        return {"success": False, "state": None, "error": "STORE_NOT_FOUND"}
    u = find_user_loose(load(), request)
    return {"success": True, "state": _state_response(u, store_id), "error": None}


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
    if _store_state_cfg(store_id) is None:
        return _purchase_fail(None, item_id, qty, "STORE_NOT_FOUND")
    entry = next((it for it in _selected_items(store_id) if str(it.get("itemId")) == item_id), None)
    if entry is None:
        return _purchase_fail(None, item_id, qty, "ITEM_NOT_FOUND")
    if not entry.get("active", True):
        return _purchase_fail(None, item_id, qty, "ITEM_INACTIVE")
    db = load()
    u = find_user_loose(db, request)
    if u is None:
        return _purchase_fail(None, item_id, qty, "USER_NOT_FOUND")
    st = _user_store(u, store_id)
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
    """Refresh MEDIDO das capturas: lojas sem rotacao manual -> erro oficial; lojas
    refreshaveis -> custo 100 da moeda do shop (dojo:3039, tower:3108, survival:3,
    ranking:medals, ghost:lua). O POOL de re-roll NAO foi capturado, entao nao ha como
    sortear itens novos: cobramos o custo e devolvemos o mesmo state (flag: sem re-roll real).
    Para nao roubar moeda a toa, so cobra se o usuario tiver o custo; senao devolve o erro oficial."""
    from main import load, save
    db = load()
    u = find_user_loose(db, request)
    if _store_state_cfg(store_id) is None:
        return {"success": False, "state": None, "consumedCurrency": None,
                "consumedAmount": 0, "error": "STORE_NOT_FOUND"}
    if store_id not in _REFRESH:
        return {"success": False, "state": _state_response(u, store_id), "consumedCurrency": None,
                "consumedAmount": 0, "error": "This shop cannot be refreshed manually"}
    currency, cost = _REFRESH[store_id]
    if u is None:
        return {"success": False, "state": None, "consumedCurrency": currency,
                "consumedAmount": 0, "error": "USER_NOT_FOUND"}
    if _balance(u, currency) < cost:
        return {"success": False, "state": _state_response(u, store_id),
                "consumedCurrency": currency, "consumedAmount": 0,
                "error": f"Insufficient {currency} to refresh shop. Required: {cost}"}
    _spend(u, currency, cost)
    st = _user_store(u, store_id)
    st["refreshCount"] = int(st.get("refreshCount") or 0) + 1
    save(db)
    return {"success": True, "state": _state_response(u, store_id),
            "consumedCurrency": currency, "consumedAmount": cost, "error": None}
