# DUEÑO: Benja — reemplazar mock por implementación real sin cambiar la firma
"""Textos del bot (Benja): cortos, chilenos, de 'usted', aptos para voz. Placeholders."""


def zarpe_confirmado(viaje, riesgo) -> str:
    return "Zarpe registrado. Buen viaje, vamos a estar atentos."


def pedir_dato_faltante(campo: str) -> str:
    return f"Me falta un dato: {campo}. ¿Me lo puede decir?"


def pedir_checkin(viaje) -> str:
    return "¿Todo bien por allá? Responda OK o mande su ubicación."


def recordatorio(viaje) -> str:
    return "No hemos sabido de ustedes. Por favor responda OK."


def emergencia_instrucciones() -> str:
    return "Calma. Póngase el chaleco, manténganse juntos y junto al bote, y mande su ubicación."


def alerta_familia(viaje) -> str:
    return "No hemos podido contactar a su familiar en el mar. Ya avisamos a la caleta."


def alerta_sindicato(viaje, sar_url: str) -> str:
    return f"Alerta: embarcación sin contacto. Datos para búsqueda: {sar_url}"


def bienvenida_regreso(viaje) -> str:
    return "Bienvenido de vuelta. Viaje cerrado."
