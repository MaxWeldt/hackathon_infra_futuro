# TEMPORAL — Benja lo reemplaza (mantener la firma seed(reset: bool))
"""Datos de demo: 8 caletas (principal: Tongoy, Coquimbo), 5 pescadores, 5 embarcaciones, 2 viajes EN_MAR.

El 5.º es el PESCADOR DE LA DEMO EN VIVO (celular real del sandbox): sin viaje sembrado, zarpa durante la demo.

Uso: python -m backend.seed  (resetea la DB)
"""
from datetime import datetime, timedelta

from sqlmodel import Session, select

from backend import config, db, reloj
from backend.models import Caleta, Embarcacion, Estado, Evento, Pescador, Viaje

# Caletas reales, coordenadas EN TIERRA (en la caleta). Fuente: OpenStreetMap/Nominatim.
# La primera es la principal de la demo: ahí quedan inscritos los pescadores.
CALETAS = [
    {"nombre": "Caleta Tongoy", "lat": -30.2572, "lon": -71.4929, "capitania": "Coquimbo"},  # demo y piloto
    {"nombre": "Caleta Tumbes", "lat": -36.6402, "lon": -73.0941, "capitania": "Talcahuano"},
    {"nombre": "Caleta San Vicente", "lat": -36.7243, "lon": -73.1218, "capitania": "Talcahuano"},
    {"nombre": "Caleta Los Vilos", "lat": -31.9092, "lon": -71.5091, "capitania": "Los Vilos"},
    {"nombre": "Caleta Quintay", "lat": -33.1943, "lon": -71.6966, "capitania": "Valparaíso"},
    {"nombre": "Caleta San Antonio", "lat": -33.5813, "lon": -71.6151, "capitania": "San Antonio"},
    {"nombre": "Caleta Lebu", "lat": -37.6102, "lon": -73.6561, "capitania": "Lebu"},
    {"nombre": "Caleta Portales", "lat": -33.0322, "lon": -71.5915, "capitania": "Valparaíso"},
]
CALETA = CALETAS[0]  # compatibilidad

# (nombre, teléfono, contacto, relación, teléfono del contacto | None → +5690000001N de relleno)
PESCADORES = [
    ("Juan Pérez", "+56900000001", "María Pérez", "esposa", None),
    ("Pedro Soto", "+56900000002", "Ana Soto", "hija", None),
    ("Luis Muñoz", "+56900000003", "Rosa Muñoz", "madre", None),
    ("Carlos Rojas", "+56900000004", "Elena Rojas", "esposa", None),
    # Demo en vivo: celular real (WHATSAPP_DESTINO_DEMO) y contacto real (debe estar en TELEFONOS_PERMITIDOS)
    ("José Contreras", "+56942165088", "Rosa Contreras", "esposa", "+56991280178"),
]

EMBARCACIONES = [
    ("Don Lucho", "COQ-1234", 9.5, "azul"),
    ("Santa Rosa", "COQ-2345", 8.0, "blanco"),
    ("Esperanza II", "COQ-3456", 11.0, "rojo"),
    ("El Tongoyino", "COQ-4567", 7.5, "verde"),
    ("Doña Rosa", "COQ-5678", 8.5, "amarillo"),
]

# Viajes EN_MAR mar adentro frente a Tongoy (oeste / noroeste de la bahía), nunca en tierra.
# Verificado (06-12-2026): elevación 0 m (Open-Meteo elevation), fuera de toda comuna (Nominatim reverse)
# y Open-Meteo Marine devuelve oleaje en ambos puntos. Calculados con parser_llm.desplazar desde la caleta.
# NOTA PARA BENJA: los viajes de relleno deben ir con fantasma=True (el scheduler los ignora;
# si no, piden check-in y escalan solos, y con Twilio real llamarían a números de relleno).
VIAJES = [
    # (indice pescador/embarcación, tripulantes, zona_desc, lat, lon, semaforo, razon)
    (0, 4, "12 millas al noroeste de Caleta Tongoy", -30.1160, -71.6563, "amarillo", "Ola máx 2.3 m; ráfagas 24 kn"),
    (1, 3, "12 millas al oeste de Caleta Tongoy", -30.2572, -71.7240, "verde", "Ola máx 1.4 m; ráfagas 15 kn"),
]


def seed(reset: bool = False, ahora: datetime | None = None, piloto: bool | None = None) -> bool:
    """Carga los datos de demo. Sin reset, no hace nada si ya hay datos. Devuelve True si sembró.

    `ahora` fija la hora de referencia de los viajes (para que el reset sea determinista).
    `piloto` (por defecto config.MODO_PILOTO): SOLO las caletas. Los pescadores reales se inscriben por
    Telegram; no hay pescadores de relleno ni viajes fantasma."""
    piloto = config.MODO_PILOTO if piloto is None else piloto
    if reset:
        db.reset_db()  # borra la DB completa (tablas incluidas) y la recrea
    else:
        db.init_db()
    with Session(db.engine) as s:
        if not reset and s.exec(select(Caleta)).first() is not None:
            return False

        t = ahora or reloj.ahora()
        caletas = [Caleta(**c) for c in CALETAS]
        s.add_all(caletas)
        s.flush()
        if piloto:
            s.commit()
            return True
        caleta = caletas[0]  # Tongoy (principal)

        pescadores = []
        for i, (nombre, tel, contacto, relacion, tel_contacto) in enumerate(PESCADORES):
            p = Pescador(
                nombre=nombre,
                telefono_e164=tel,
                caleta_id=caleta.id,
                contactos_emergencia=[
                    {"nombre": contacto, "telefono": tel_contacto or f"+5690000001{i + 1}", "relacion": relacion}
                ],
            )
            s.add(p)
            pescadores.append(p)
        s.flush()

        embarcaciones = []
        for (nombre, matricula, eslora, color), p in zip(EMBARCACIONES, pescadores):
            e = Embarcacion(nombre=nombre, matricula=matricula, eslora_m=eslora, color=color, armador_id=p.id)
            s.add(e)
            embarcaciones.append(e)
        s.flush()

        for i, trip, zona, lat, lon, semaforo, razon in VIAJES:
            v = Viaje(
                embarcacion_id=embarcaciones[i].id,
                pescador_id=pescadores[i].id,
                tripulantes=trip,
                zona_desc=zona,
                zona_lat=lat,
                zona_lon=lon,
                salida_ts=t - timedelta(hours=3),
                eta_ts=t + timedelta(hours=5),
                estado=Estado.EN_MAR,
                estado_desde_ts=t - timedelta(hours=3),
                ultima_lat=lat,
                ultima_lon=lon,
                ultima_pos_ts=t - timedelta(minutes=30),
                ultimo_contacto_ts=t - timedelta(minutes=30),
                semaforo=semaforo,
                semaforo_razon=razon,
                fantasma=True,  # relleno para el mapa
            )
            s.add(v)
            s.flush()
            s.add(Evento(viaje_id=v.id, ts=v.salida_ts, tipo="zarpe", detalle_json={"zona_desc": zona}))
            s.add(Evento(viaje_id=v.id, ts=v.ultimo_contacto_ts, tipo="checkin",
                         detalle_json={"lat": lat, "lon": lon}))
        s.commit()
    return True


if __name__ == "__main__":
    seed(reset=True)
    print("Seed listo.")
