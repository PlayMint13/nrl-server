"""Responder genérico: para qualquer rota conhecida (route_map.json) sem handler
dedicado, devolve um corpo bem-formado com valores default do DTO de resposta medido
(route_types.json). Objetivo: o cliente não recebe success:false e não trava no boot.

Valores default: bool->False, números->0, string->"" , List<>->[], Dictionary<>->{},
Nullable<>/objeto desconhecido->None, DTO aninhado->recursão, campo 'success'->True,
campo 'error'/'code'/'message'->None. NÃO são dados reais de jogo; é esqueleto vazio.
"""
import json, re
from pathlib import Path
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

BASE = Path(__file__).parent
CAT = json.loads((BASE / "route_types.json").read_text()) if (BASE / "route_types.json").exists() else {}
ROUTES = json.loads((BASE / "route_map.json").read_text()) if (BASE / "route_map.json").exists() else []

_num = re.compile(r'^(int|long|short|byte|float|double|decimal|Int32|Int64|Single|Double|sbyte|uint|ulong|ushort)$')


def default_for(typ, depth=0):
    t = (typ or "").strip()
    if depth > 6:
        return None
    if t.startswith("List<") or t.startswith("IEnumerable<") or t.startswith("IList<") or t.endswith("[]"):
        return []
    if t.startswith("Dictionary<") or t.startswith("IDictionary<"):
        return {}
    if t.startswith("Nullable<"):
        return None
    if t in ("bool", "Boolean"):
        return False
    if _num.match(t):
        return 0
    if t in ("string", "String"):
        return ""
    if t in ("object", "DateTime", "Color", "Guid"):
        return None
    base = t.split("<")[0].split(".")[-1]
    if base in CAT:
        d = CAT[base]
        if d.get("kind") == "enum":
            return None
        obj = {}
        for (ftype, fname, fval) in d["fields"]:
            if fname in ("success",):
                obj[fname] = True
            elif fname in ("error", "code", "message"):
                obj[fname] = None
            else:
                obj[fname] = default_for(ftype, depth + 1)
        return obj
    return None


def response_for(return_type):
    t = re.sub(r'^Task<(.*)>$', r'\1', (return_type or "").strip())
    if not t or t == "Task":
        return {"success": True, "error": None}
    val = default_for(t)
    if isinstance(val, dict):
        val.setdefault("success", True)
        return val
    # retorno é lista/escalar puro (ex.: List<CharacterCatalogEntry>)
    return val if val is not None else {"success": True, "error": None}


def _static_prefix(route_strs):
    """Pega o 1o fragmento de rota e corta no 1o placeholder {..}."""
    for s in route_strs:
        if "/" in s or s.replace("_", "").replace("-", "").isalnum():
            frag = s.split("{")[0].rstrip("/")
            if frag:
                return frag
    return None


# indexa rotas conhecidas por (verbo, prefixo-estatico)
INDEX = []
for r in ROUTES:
    pref = _static_prefix(r.get("routes", []))
    if not pref:
        continue
    verbs = r.get("verbs") or []
    INDEX.append((pref, set(verbs), r.get("returns")))
INDEX.sort(key=lambda x: len(x[0]), reverse=True)  # prefixo mais longo primeiro

router = APIRouter()


@router.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def catch_all(path: str, request: Request):
    full = path.rstrip("/")
    method = request.method
    best = None
    for pref, verbs, ret in INDEX:
        if full == pref or full.startswith(pref + "/") or full.startswith(pref):
            if not verbs or method in verbs or (method == "GET" and not verbs):
                best = ret
                break
    body = response_for(best) if best is not None else {"success": True, "error": None}
    kind = ("stub:" + str(best)) if best else "GENERIC"
    # loga no stdout -> aparece nos Logs do Render; filtre por "AUTOSTUB"
    print(f"[AUTOSTUB] {method} /{path} -> {kind}", flush=True)
    return JSONResponse(body, status_code=200)
