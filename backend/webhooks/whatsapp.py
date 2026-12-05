# DUEÑO: Lucas — T-L2 completa el flujo real
import logging

from fastapi import APIRouter, Form
from fastapi.responses import Response
from xml.sax.saxutils import escape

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
    print(f"[WA] de={From} body={Body!r} media={NumMedia} {MediaUrl0} {MediaContentType0} pos=({Latitude},{Longitude}) sid={MessageSid}")
    twiml = f"<Response><Message>Recibido: {escape(Body)}</Message></Response>"
    return Response(content=twiml, media_type="application/xml; charset=utf-8")
