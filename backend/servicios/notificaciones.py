# DUEÑO: Max — reemplazar mock por implementación real sin cambiar la firma


def enviar_whatsapp(to_e164: str, texto: str, audio_url: str | None = None) -> None:
    # MOCK: solo print
    print(f"[MOCK WA] -> {to_e164}: {texto} (audio={audio_url})")


def llamar(to_e164: str, modo: str, variables: dict) -> str:
    # MOCK: modo = "pescador" | "familia" → id de llamada
    print(f"[MOCK LLAMADA] {modo} -> {to_e164} {variables}")
    return "mock-call-id"


def avisar_contactos(viaje_id: int, texto: str, llamar_tambien: bool = False) -> None:
    # MOCK: solo print
    print(f"[MOCK AVISAR] viaje={viaje_id} llamar={llamar_tambien}: {texto}")
