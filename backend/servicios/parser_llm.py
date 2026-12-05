# DUEÑO: Lucas — reemplazar mock por implementación real sin cambiar la firma
def parsear(texto: str, caleta: dict) -> dict:
    # MOCK (Lucas): contrato 8.2
    return {
        "intencion": "zarpe",
        "zona_desc": "12 millas al oeste",
        "zona_lat": caleta.get("lat", -36.62) ,
        "zona_lon": caleta.get("lon", -73.33) - 0.2,
        "tripulantes": 4,
        "eta_local": "18:00",
        "faltantes": [],
        "es_emergencia": False,
    }
