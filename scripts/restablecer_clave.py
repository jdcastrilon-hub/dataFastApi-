"""Restablece la clave de un usuario. Uso exclusivo de quien administra la
plataforma, desde el servidor: es la salida cuando un usuario de varias empresas
olvida su clave, porque ninguna empresa puede cambiarsela (ver
docs/tecnica/specs/core/seguridad-administracion.md).

La clave se pide por consola sin mostrarse y no se recibe como argumento, para
que no quede en el historial de comandos.

    venv\\Scripts\\python.exe -m scripts.restablecer_clave <usuario>
"""
import getpass
import sys

from app.database import SessionLocal
from app.modules.core.usuarios import model_usuario, repository_usuario
# Registra los modelos relacionados para que el ORM pueda resolver las relaciones
from app import main  # noqa: F401


def main_script() -> int:
    if len(sys.argv) != 2:
        print("Uso: python -m scripts.restablecer_clave <usuario>")
        return 2

    db = SessionLocal()
    try:
        usuario = db.query(model_usuario.Usuario).filter(model_usuario.Usuario.usuario == sys.argv[1]).first()
        if usuario is None:
            print("No existe un usuario con ese nombre.")
            return 1

        nueva = getpass.getpass("Clave nueva: ")
        if nueva != getpass.getpass("Repite la clave nueva: "):
            print("Las claves no coinciden.")
            return 1

        error = repository_usuario.error_de_clave_nueva(nueva)
        if error:
            print(error)
            return 1

        repository_usuario.guardar_clave(db, usuario, nueva, "plataforma")
        print(f"Clave restablecida para {usuario.usuario}.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main_script())
