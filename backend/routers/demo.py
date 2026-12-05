from fastapi import APIRouter

from backend import reloj

router = APIRouter(prefix="/api/demo")


@router.post("/reset")
def reset():
    reloj.reset()
    return {"ok": True}


@router.post("/simular_silencio/{viaje_id}")
def simular_silencio(viaje_id: int):
    return {"ok": True, "viaje_id": viaje_id}  # MOCK (Lucas)
