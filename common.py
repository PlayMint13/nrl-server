"""Helpers compartilhados entre modulos de estado de conta.

REGRA DE OURO: nada de dado de jogo inventado. Tudo aqui e utilitario de forma
(JSON/shape camelCase, saldo de itens, datas) — nenhum numero de jogo.
"""
from datetime import datetime, timezone

# Itens-moeda do bag_items_catalog.json (BagApi.IsCurrencyId): id -> campo do user.
# MEDIDO: 310=Gold (type gold), 311=Silver (type silver), 80=Energia (type energy).
CURRENCY_ITEM = {"310": "gold", "311": "silver", "80": "energy"}


def today_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + \
        "%03dZ" % (datetime.now(timezone.utc).microsecond // 1000)


def find_user_loose(db, request):
    """main.find_user e, sem identidade/nao casou, cai para o unico usuario (ou o
    mais recente) — mesmo comportamento dos handlers ja existentes (rewards.py)."""
    from main import find_user
    u = find_user(db, request)
    if u is not None:
        return u
    users = list(db.get("users", {}).values())
    if not users:
        return None
    if len(users) == 1:
        return users[0]
    return max(users, key=lambda x: x.get("createdMs", 0))


def bag_of(user):
    return user.setdefault("bag", {})


def bag_count(user, item_id):
    return int(user.get("bag", {}).get(str(item_id), 0) or 0)


def bag_add(user, item_id, qty):
    """Credita item na bolsa. Itens-moeda (gold/silver/energy) viram saldo do user
    (BagApi.IsCurrencyId medido no binario 3.3.2)."""
    item_id = str(item_id)
    qty = int(qty or 0)
    if qty <= 0:
        return None
    field = CURRENCY_ITEM.get(item_id)
    if field:
        user[field] = int(user.get(field) or 0) + qty
        return field
    bag = bag_of(user)
    bag[item_id] = int(bag.get(item_id, 0) or 0) + qty
    return "bag"


def bag_take(user, item_id, qty):
    item_id = str(item_id)
    qty = int(qty or 0)
    bag = bag_of(user)
    have = int(bag.get(item_id, 0) or 0)
    if have < qty:
        return False
    left = have - qty
    if left:
        bag[item_id] = left
    else:
        bag.pop(item_id, None)
    return True


def claim_response(success=True, rewards=None, characters=None, error=None, **extra):
    """ClaimRewardResponse — MEDIDO na captura oficial (060 seven-day claim): JSON minusculo
    {success, rewards, characters}. (A nota antiga de PascalCase estava ERRADA e fazia o cliente
    ler 'success' como null -> 'Nao foi possivel coletar a recompensa'.) Mantemos os demais
    campos em camelCase; o cliente ignora os que nao usa."""
    r = {"success": bool(success), "rewards": rewards or [], "missedRewards": [],
         "cosmetics": [], "characters": characters or [], "isCritical": False,
         "fortunaGained": 0, "guildFortuna": 0, "randomReward": None,
         "newGoldBalance": None, "claimedStages": [], "claimedQuests": [],
         "claimedBags": [], "claimedMilestones": [], "error": error}
    for k, v in extra.items():
        r[k] = v
    return r


def reward_entry(item_id, amount, typ="ItemData", **extra):
    """RewardItemDto (camelCase). CRITICO: starOverride/maxStarsOverride/minSpeed/maxSpeed sao
    System.Single (float NAO-anulavel) no cliente; mandar null quebra a desserializacao INTEIRA
    da resposta com HTTP 200 ('Error converting value null to type System.Single', MEDIDO no
    logcat em rewards[0].starOverride). O oficial 060 OMITE esses campos (manda so {itemId,
    amount, type}), deixando o cliente usar o default. Entao so enviamos campos com valor:
    qualquer None e descartado (value-types usam o default do cliente; nunca viram null)."""
    e = {"itemId": str(item_id), "amount": int(amount), "type": typ}
    e.update(extra)
    return {k: v for k, v in e.items() if v is not None}
