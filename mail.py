"""mails/* — Correio / caixa de entrada (EmailBoxApi). Endpoints MEDIDOS:
  GET    mails?pageSize=..        -> ListEmailBoxResponse {success, items:[MailSummary], nextPageToken}
  GET    mails/{id}              -> GetMailResponse
  POST   mails/{id}/collect      -> CollectMailResponse {success, collected, failed, collectedAttachments}
  POST   mails/collect-all       -> CollectAllMailsResponse {success, collected, failed, collectedAttachments}
  DELETE mails                   -> DeleteMailsResponse {success, deleted, error}

Sem sistema de correio gerando mails ainda -> inbox VAZIO (estado valido; a tela abre
sem erro). Quando houver fonte de mails (recompensas por correio), guardamos em
user["mails"] e preenchemos aqui."""
from fastapi import APIRouter, Request

router = APIRouter(prefix="/api/mails")


def _user_mails(request):
    from main import load, find_user
    u = find_user(load(), request)
    return list((u or {}).get("mails") or [])


@router.get("")                       # ListEmailBoxResponse
@router.get("/")
def list_mails(request: Request):
    return {"success": True, "items": _user_mails(request), "nextPageToken": None, "error": None}


@router.get("/{mail_id}")             # GetMailResponse
def get_mail(mail_id: str, request: Request):
    return {"success": True, "mail": None, "error": None}


@router.post("/collect-all")          # CollectAllMailsResponse
async def collect_all(request: Request):
    return {"success": True, "collected": 0, "failed": 0, "collectedAttachments": [], "error": None}


@router.post("/{mail_id}/collect")    # CollectMailResponse
async def collect(mail_id: str, request: Request):
    return {"success": True, "collected": 0, "failed": 0, "collectedAttachments": [], "error": None}


@router.delete("")                    # DeleteMailsResponse
@router.delete("/")
async def delete_mails(request: Request):
    return {"success": True, "deleted": 0, "error": None}
