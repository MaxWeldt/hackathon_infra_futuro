# Modelos (contrato 8.1). Importar desde aquí: `from backend.models import Viaje, Evento, ...`
from backend.models.caleta import Caleta
from backend.models.embarcacion import Embarcacion
from backend.models.evento import Evento
from backend.models.pescador import Pescador
from backend.models.viaje import Estado, Viaje

ESTADOS_ACTIVOS = [
    Estado.PLANIFICADO,
    Estado.EN_MAR,
    Estado.ATRASADO,
    Estado.LLAMANDO,
    Estado.ALERTA_CALETA,
    Estado.ALERTA_SAR,
]

__all__ = ["Caleta", "Embarcacion", "Evento", "Pescador", "Estado", "Viaje", "ESTADOS_ACTIVOS"]
