from datetime import timedelta

from sqlmodel import Session, select

from backend import reloj
from backend.db.db import crear_tablas, engine
from backend.models.caleta import Caleta
from backend.models.embarcacion import Embarcacion
from backend.models.pescador import Pescador
from backend.models.viaje import Estado, Viaje


def seed() -> None:
    crear_tablas()

    with Session(engine) as session:
        ya_existe = session.exec(
            select(Caleta).where(Caleta.nombre == "Tumbes")
        ).first()

        if ya_existe:
            print("El seed ya existe; no se agregaron duplicados.")
            return

        caleta = Caleta(
            nombre="Tumbes",
            lat=-36.62,
            lon=-73.33,
            capitania="Talcahuano",
        )
        session.add(caleta)
        session.flush()

        pescadores = [
            Pescador(
                nombre="Pescador Demo 1",
                telefono_e164="+56900000001",
                caleta_id=caleta.id,
            ),
            Pescador(
                nombre="Pescador Demo 2",
                telefono_e164="+56900000002",
                caleta_id=caleta.id,
            ),
            Pescador(
                nombre="Pescador Demo 3",
                telefono_e164="+56900000003",
                caleta_id=caleta.id,
            ),
        ]
        session.add_all(pescadores)
        session.flush()

        embarcaciones = [
            Embarcacion(
                nombre="Brisa del Sur",
                matricula="DEMO-001",
                eslora_m=8.5,
                color="Azul",
                armador_id=pescadores[0].id,
            ),
            Embarcacion(
                nombre="Nueva Esperanza",
                matricula="DEMO-002",
                eslora_m=7.8,
                color="Blanca",
                armador_id=pescadores[1].id,
            ),
            Embarcacion(
                nombre="Estrella de Tumbes",
                matricula="DEMO-003",
                eslora_m=9.0,
                color="Roja",
                armador_id=pescadores[2].id,
            ),
        ]
        session.add_all(embarcaciones)
        session.flush()

        ahora = reloj.ahora()
        viajes = [
            Viaje(
                embarcacion_id=embarcaciones[0].id,
                pescador_id=pescadores[0].id,
                tripulantes=3,
                zona_desc="Al oeste de Punta Tumbes",
                zona_lat=-36.62,
                zona_lon=-73.48,
                salida_ts=ahora - timedelta(hours=2),
                eta_ts=ahora + timedelta(hours=2),
                estado=Estado.EN_MAR,
                ultima_lat=-36.63,
                ultima_lon=-73.46,
                ultima_pos_ts=ahora - timedelta(minutes=10),
                ultimo_contacto_ts=ahora - timedelta(minutes=10),
                semaforo="VERDE",
                semaforo_razon="Datos ficticios para la demo",
            ),
            Viaje(
                embarcacion_id=embarcaciones[1].id,
                pescador_id=pescadores[1].id,
                tripulantes=4,
                zona_desc="Al suroeste de Punta Tumbes",
                zona_lat=-36.72,
                zona_lon=-73.42,
                salida_ts=ahora - timedelta(hours=1),
                eta_ts=ahora + timedelta(hours=3),
                estado=Estado.EN_MAR,
                ultima_lat=-36.70,
                ultima_lon=-73.43,
                ultima_pos_ts=ahora - timedelta(minutes=15),
                ultimo_contacto_ts=ahora - timedelta(minutes=15),
                semaforo="AMARILLO",
                semaforo_razon="Datos ficticios para la demo",
            ),
            Viaje(
                embarcacion_id=embarcaciones[2].id,
                pescador_id=pescadores[2].id,
                tripulantes=2,
                zona_desc="Al noroeste de Punta Tumbes",
                zona_lat=-36.56,
                zona_lon=-73.47,
                salida_ts=ahora - timedelta(minutes=30),
                eta_ts=ahora + timedelta(hours=4),
                estado=Estado.EN_MAR,
                ultima_lat=-36.57,
                ultima_lon=-73.45,
                ultima_pos_ts=ahora - timedelta(minutes=5),
                ultimo_contacto_ts=ahora - timedelta(minutes=5),
                semaforo="VERDE",
                semaforo_razon="Datos ficticios para la demo",
            ),
        ]
        session.add_all(viajes)
        session.commit()

        print("Seed de Tumbes creado.")


if __name__ == "__main__":
    seed()