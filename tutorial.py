# tutorial.py — persistencia do progresso do tutorial (newbie funnel).
# Rotas/shape MEDIDOS do 3.3.2:
#   TutorialApi.SetFlagAsync(flag)   POST tutorial/flags  body{flag}  -> TutorialFlagsResponse
#   TutorialApi.MarkConvAsync(conv)  POST tutorial/flags  body{conv}  -> TutorialFlagsResponse
#   TutorialFlagsResponse { success, error, message }
#   UserTutorialState { firstTime, dojoUnlock, bijuuUnlock, journeyRankRewards,
#                       equipmentUnlock, eliteUnlock, conv:List<string> }
#
# FLAGS REAIS (medidos em libil2cpp.so, nao chutados):
#   TutorialProgress.ImportServerFlags le estas chaves do bloco tutorial:
#     firstTime, dojoUnlock, equipmentUnlock, eliteUnlock, bijuuUnlock,
#     journeyRankRewards  (todas BOOLEAN) + conv (List<string>).
#   O nome do flag de conclusao vem de TutorialScript.completeFlagOnFinish,
#   cuja tooltip diz textualmente: '("firstTime" | "dojoUnlock" | vazio)'.
#   O cliente envia esse nome via MarkDone -> SetFlagAsync (POST tutorial/flags
#   com JsonProperty "flag"). Guardamos o nome EXATO que o cliente mandar e
#   devolvemos aqui 1:1. Os nomes antigos newbie.* eram chute e estavam errados.
#
# SEMANTICA MEDIDA (critica): ImportServerFlags so grava no PlayerPrefs quando o
#   valor vem TRUE; FALSE e ignorado (nao reseta). A chave e por usuario
#   ("Tutorial_<userId>_<flag>"), logo o estado e POR CONTA. Entao:
#     firstTime=false => mostra o tutorial guiado (conta nova)
#     firstTime=true  => tutorial ja concluido, pula (so apos o cliente enviar
#                        o flag "firstTime" no fim do script newbie).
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
        # true SO quando o cliente enviou o flag de conclusao "firstTime"
        # (fim do script newbie). Conta nova (sem flags) => false => tutorial roda.
        "firstTime": "firstTime" in flags,
        "dojoUnlock": "dojoUnlock" in flags,
        "bijuuUnlock": "bijuuUnlock" in flags,
        "journeyRankRewards": "journeyRankRewards" in flags,
        "equipmentUnlock": "equipmentUnlock" in flags,
        "eliteUnlock": "eliteUnlock" in flags,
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
