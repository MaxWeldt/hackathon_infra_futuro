"""Respaldo de la base: backups/piriguin_<modo>_<AAAAMMDD-HHMMSS>.db (modo = demo | piloto, según el .env).

Usa la API de backup de SQLite: la copia es consistente aunque el servidor esté andando.

    python scripts/backup_db.py            # base del modo actual (MODO_PILOTO del .env)
    python scripts/backup_db.py --piloto   # fuerza la base del piloto (piriguin_piloto.db)
    python scripts/backup_db.py --demo     # fuerza la base de la demo (piriguin.db)
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main(argv: list[str]) -> int:
    if "--piloto" in argv:
        os.environ["MODO_PILOTO"] = "true"
    elif "--demo" in argv:
        os.environ["MODO_PILOTO"] = "false"
    from backend import config, db  # después de fijar el modo

    try:
        copia = db.respaldar()
    except FileNotFoundError as e:
        print(f"ERROR: {e}")
        return 1
    print(f"Respaldo ({config.MODO}): {db.archivo_sqlite()} → {copia} ({copia.stat().st_size / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
