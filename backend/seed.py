# TEMPORAL — Benja lo reemplaza (mantener la firma seed(reset: bool))
"""Datos de demo: 8 caletas (principal: Tumbes, Talcahuano), 5 pescadores, 5 embarcaciones, 2 viajes EN_MAR.

El 5.º es el PESCADOR DE LA DEMO EN VIVO (celular real del sandbox): sin viaje sembrado, zarpa durante la demo.

Uso: python -m backend.seed  (resetea la DB)
"""
from datetime import datetime, timedelta

from sqlmodel import Session, select

from backend import db, reloj
from backend.models import Caleta, Embarcacion, Estado, Evento, Pescador, Viaje

# Caletas reales, coordenadas EN TIERRA (en la caleta). Fuente: OpenStreetMap/Nominatim.
# La primera es la principal de la demo: ahí quedan inscritos los pescadores.
CALETAS = [
    {"nombre": "Caleta Tumbes", "lat": -36.6402, "lon": -73.0941, "capitania": "Talcahuano"},
    {"nombre": "Caleta San Vicente", "lat": -36.7243, "lon": -73.1218, "capitania": "Talcahuano"},
    {"nombre": "Caleta Tongoy", "lat": -30.2572, "lon": -71.4929, "capitania": "Coquimbo"},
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
    ("Don Lucho", "TAL-1234", 9.5, "azul"),
    ("Santa Rosa", "TAL-2345", 8.0, "blanco"),
    ("Esperanza II", "TAL-3456", 11.0, "rojo"),
    ("El Tumbino", "TAL-4567", 7.5, "verde"),
    ("Doña Rosa", "TAL-5678", 8.5, "amarillo"),
]

# Viajes EN_MAR (coordenadas mar adentro frente a Talcahuano, nunca en tierra)
# NOTA PARA BENJA: los viajes de relleno deben ir con fantasma=True (el scheduler los ignora;
# si no, piden check-in y escalan solos, y con Twilio real llamarían a números de relleno).
VIAJES = [
    # (indice pescador/embarcación, tripulantes, zona_desc, lat, lon, semaforo, razon)
    (0, 4, "12 millas al oeste de Punta Tumbes", -36.62, -73.33, "amarillo", "Ola máx 2.3 m; ráfagas 24 kn"),
    (1, 3, "8 millas al noroeste de Caleta Tumbes", -36.55, -73.24, "verde", "Ola máx 1.4 m; ráfagas 15 kn"),
]


def seed(reset: bool = False, ahora: datetime | None = None) -> bool:
    """Carga los datos de demo. Sin reset, no hace nada si ya hay datos. Devuelve True si sembró.

    `ahora` fija la hora de referencia de los viajes (para que el reset sea determinista)."""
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
        caleta = caletas[0]  # Tumbes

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
