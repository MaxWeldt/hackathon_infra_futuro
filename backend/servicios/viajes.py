# DUEÑO: Lucas — reemplazar mock por implementación real sin cambiar la firma


def registrar_resultado_llamada(viaje_id: int, contesto: bool, estado: str, detalle: str) -> None:
    # MOCK (T-L4): actualizar estado del viaje según el resultado
    print(f"[MOCK resultado_llamada] viaje={viaje_id} contesto={contesto} estado={estado} {detalle}")
