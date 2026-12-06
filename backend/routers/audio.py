import logging

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from groq import Groq, GroqError

from backend import config
from backend.seguridad import solo_local

router = APIRouter()
log = logging.getLogger(__name__)


@router.post("/transcribir", dependencies=[Depends(solo_local)])  # gasta cuota de Groq: solo desde el PC
async def transcribir_audio(audio: UploadFile = File(...)):
    if not config.GROQ_API_KEY:
        raise HTTPException(status_code=503, detail="La transcripción no está configurada")

    contenido = await audio.read()
    if not contenido:
        raise HTTPException(status_code=400, detail="El archivo de audio está vacío")

    client = Groq(api_key=config.GROQ_API_KEY)
    try:
        transcripcion = await run_in_threadpool(
            client.audio.transcriptions.create,
            file=(audio.filename or "audio", contenido),
            model="whisper-large-v3-turbo",
            language="es",
            response_format="json",
        )
    except GroqError as exc:
        log.exception("La transcripción de audio falló en Groq")
        raise HTTPException(status_code=502, detail="No se pudo transcribir el audio") from exc

    return {"texto": transcripcion.text}
