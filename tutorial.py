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
import time
from fastapi import APIRouter, Request

router = APIRouter()

# enum REAL de flags (ordem da mensagem de validacao oficial)
_FLAG_ENUM = ("firstTime", "dojoUnlock", "bijuuUnlock", "journeyRankRewards",
              "equipmentUnlock", "eliteUnlock")


def ensure_tutorial(u):
    t = u.setdefault("tutorial", {})
    t.setdefault("flags", [])          # ordem de insercao
    t.setdefault("convs", [])
    return t


def _build_tutorial(t):
    """Objeto 'tutorial' como o oficial: SO flags true (ordem de insercao),
    depois finishedAt (se firstTime), depois conv (se houver)."""
    out = {}
    for f in t.get("flags", []):
        out[f] = True
    if "firstTime" in t.get("flags", []) and t.get("finishedAt"):
        out["finishedAt"] = t["finishedAt"]
    if t.get("convs"):
        out["conv"] = list(t["convs"])
    return out


def tutorial_state(u):
    """UserTutorialState p/ GET user/state: null se a conta nunca postou nada
    (conta nova => tutorial roda); senao o objeto com as flags/convs."""
    t = (u or {}).get("tutorial") if u else None
    if not t or (not t.get("flags") and not t.get("convs")):
        return None
    return _build_tutorial(t)


@router.post("/api/tutorial/flags")
async def tutorial_flags(request: Request):
    from main import load, save, find_user
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        return {"success": False, "error": "INVALID_BODY",
                "message": "Envie exatamente um dos campos: flag ou conv."}
    flag = body.get("flag")
    conv = body.get("conv")
    # exatamente um dos campos
    if (flag is None) == (conv is None):
        return {"success": False, "error": "INVALID_BODY",
                "message": "Envie exatamente um dos campos: flag ou conv."}
    if flag is not None and flag not in _FLAG_ENUM:
        return {"success": False, "error": "INVALID_BODY",
                "message": "Invalid enum value."}
    db = load()
    u = find_user(db, request)
    if u is None and db["users"]:
        u = max(db["users"].values(), key=lambda x: x.get("createdMs", 0))
    if u is None:
        return {"success": False, "error": "Erro interno."}
    t = ensure_tutorial(u)
    if flag is not None:
        if flag not in t["flags"]:
            t["flags"].append(flag)
        if flag == "firstTime":
            now = time.time()
            t["finishedAt"] = {"_seconds": int(now),
                               "_nanoseconds": int((now - int(now)) * 1e9)}
    elif conv is not None:
        if conv not in t["convs"]:
            t["convs"].append(conv)
    save(db)
    return {"success": True, "tutorial": _build_tutorial(t)}
