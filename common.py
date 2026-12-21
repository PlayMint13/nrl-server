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


_CLAIM_KEY_MAP = {
    "rewards": "Rewards", "missedRewards": "MissedRewards", "cosmetics": "Cosmetics",
    "characters": "Characters", "isCritical": "IsCritical", "fortunaGained": "FortunaGained",
    "guildFortuna": "GuildFortuna", "randomReward": "RandomReward",
    "newGoldBalance": "NewGoldBalance", "claimedStages": "ClaimedStages",
    "claimedQuests": "ClaimedQuests", "claimedBags": "ClaimedBags",
    "claimedMilestones": "ClaimedMilestones",
}


def claim_response(success=True, rewards=None, characters=None, error=None, **extra):
    """ClaimRewardResponse (3.3.2): TODOS os campos sao auto-properties (backing fields)
    -> JSON PascalCase: Success, Rewards, MissedRewards, Cosmetics, Characters, IsCritical,
    FortunaGained, GuildFortuna, RandomReward, NewGoldBalance, ClaimedStages, ClaimedQuests,
    ClaimedBags, ClaimedMilestones, Error."""
    r = {"Success": bool(success), "Rewards": rewards or [], "MissedRewards": [],
         "Cosmetics": [], "Characters": characters or [], "IsCritical": False,
         "FortunaGained": 0, "GuildFortuna": 0, "RandomReward": None,
         "NewGoldBalance": None, "ClaimedStages": [], "ClaimedQuests": [],
         "ClaimedBags": [], "ClaimedMilestones": [], "Error": error}
    for k, v in extra.items():
        r[_CLAIM_KEY_MAP.get(k, k)] = v
    return r


def reward_entry(item_id, amount, typ="ItemData", **extra):
    """RewardItemDto (3.3.2, auto-properties -> PascalCase)."""
    e = {"ItemId": str(item_id), "CharactersId": None, "Amount": int(amount), "Vip2x": False,
         "Type": typ, "StarOverride": None, "MaxStarsOverride": None, "PetId": None,
         "MinSpeed": None, "MaxSpeed": None, "PetUids": None}
    e.update(extra)
    return e
