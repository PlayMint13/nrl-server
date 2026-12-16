# tutorial.py — persistencia do progresso do tutorial (newbie funnel).
# Rotas/shape MEDIDOS do 3.3.2:
#   TutorialApi.SetFlagAsync(flag)   POST tutorial/flags  body{flag}  -> TutorialFlagsResponse
#   TutorialApi.MarkConvAsync(conv)  POST tutorial/flags  body{conv}  -> TutorialFlagsResponse
#   TutorialFlagsResponse { success, error, message }
#   UserTutorialState { firstTime, dojoUnlock, bijuuUnlock, journeyRankRewards,
#                       equipmentUnlock, eliteUnlock, conv:List<string> }
#
# Flags observados no binario: newbie.started, newbie.nickname, newbie.team,
#   newbie.card_revealed, newbie.fight1, newbie.fight2, newbie.seven_day.
# Guardamos TODOS os flags/convs que o cliente mandar (nao inventamos). O user/state
# reflete conv[] e firstTime reais; os unlocks sao derivados dos flags conhecidos
# (se o nome exato do flag nao casar, fica false — mesmo efeito do stub, sem inventar).
from fastapi import APIRouter, Request

router = APIRouter()


def ensure_tutorial(u):
    t = u.setdefault("tutorial", {})
    t.setdefault("flags", [])
    t.setdefault("convs", [])
    return t


def tutorial_state(u):
    """Monta UserTutorialState a partir do progresso salvo na conta."""
    t = (u or {}).get("tutorial", {}) if u else {}
    flags = set(t.get("flags", []))
    convs = list(t.get("convs", []))
    return {
        # firstTime cai pra false assim que o funil comeca (newbie.started/nickname)
        "firstTime": not (flags & {"newbie.started", "newbie.nickname"}),
        "dojoUnlock": "newbie.dojo" in flags,
        "bijuuUnlock": "newbie.bijuu" in flags,
        "journeyRankRewards": "newbie.journey_rank" in flags,
        "equipmentUnlock": "newbie.equipment" in flags,
        "eliteUnlock": "newbie.elite" in flags,
        "conv": convs,
    }


@router.post("/api/tutorial/flags")
async def tutorial_flags(request: Request):
    from main import load, save, find_user
    try:
        body = await request.json()
    except Exception:
        body = {}
    db = load()
    u = find_user(db, request)
    if u is None and db["users"]:
        # onboarding: a conta mais recente
        u = max(db["users"].values(), key=lambda x: x.get("createdMs", 0))
    if u is not None:
        t = ensure_tutorial(u)
        flag = (body or {}).get("flag")
        conv = (body or {}).get("conv")
        if flag and flag not in t["flags"]:
            t["flags"].append(flag)
        if conv and conv not in t["convs"]:
            t["convs"].append(conv)
        save(db)
    return {"success": True, "error": None, "message": None}
