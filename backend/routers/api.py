from fastapi import APIRouter

from backend import reloj

router = APIRouter(prefix="/api")


@router.get("/reloj")
def get_reloj():
    return {"ahora": reloj.ahora().isoformat()}


@router.get("/viajes")
def listar_viajes():
    return []  # MOCK (Lucas)
