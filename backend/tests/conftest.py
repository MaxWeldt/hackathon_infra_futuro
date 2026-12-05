from backend import config, db

# En tests el scheduler no corre solo: los tests llaman a tick() a mano.
config.SCHEDULER_ACTIVO = False
# Nunca tocar la DB real del PC: por defecto, DB en memoria.
db.usar_engine("sqlite://")
db.init_db()
