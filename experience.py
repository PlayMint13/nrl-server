"""experience/process — ROTA REMOVIDA no servidor oficial 3.3.2.

Confirmado na captura oficial (RELATORIO_NRLegends): o endpoint responde HTTP 410
com code EXPERIENCE_PROCESS_GONE. A EXP e o level-up passaram a ser concedidos
DENTRO do battles/start (e do phases/resolve final), em journeyCompletion.expDetails.
Mantemos a rota devolvendo 410 identico ao oficial para o cliente se comportar igual.
"""
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter(prefix="/api/experience")


@router.post("/process")
async def process(request: Request):
    return JSONResponse(status_code=410, content={
        "success": False, "code": "EXPERIENCE_PROCESS_GONE",
        "error": "Rota removida: a experiência é concedida pelo servidor."})
