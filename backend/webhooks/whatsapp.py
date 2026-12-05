import logging

from fastapi import APIRouter, Form
from fastapi.responses import Response

router = APIRouter(prefix="/webhooks")
log = logging.getLogger(__name__)


@router.post("/whatsapp")
async def whatsapp(
    From: str = Form(""),
    Body: str = Form(""),
    NumMedia: int = Form(0),
    MediaUrl0: str | None = Form(None),
    MediaContentType0: str | None = Form(None),
    Latitude: float | None = Form(None),
    Longitude: float | None = Form(None),
    MessageSid: str = Form(""),
):
    log.info("WA de %s: %r media=%s %s", From, Body, NumMedia, MediaUrl0)
    twiml = f"<Response><Message>Recibido: {Body}</Message></Response>"
    return Response(content=twiml, media_type="application/xml")
