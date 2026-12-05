from backend import config

# En tests el scheduler no corre solo: los tests llaman a tick() a mano.
config.SCHEDULER_ACTIVO = False
