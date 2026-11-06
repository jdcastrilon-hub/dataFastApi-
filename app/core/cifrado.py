import json
import os
from typing import Any, Dict

from cryptography.fernet import Fernet, InvalidToken


def _fernet() -> Fernet:
    """La llave se lee al usarla (no al importar) para que la app arranque aunque
    ningun modulo guarde secretos todavia. Se genera con Fernet.generate_key()."""
    llave = os.getenv("SECRETS_KEY")
    if not llave:
        raise RuntimeError("Falta la variable de entorno SECRETS_KEY (ver .env) para cifrar secretos.")
    return Fernet(llave.encode())


def cifrar_json(datos: Dict[str, Any]) -> str:
    """Cifra un diccionario (p. ej. credenciales de un proveedor) para guardarlo en una columna de texto."""
    return _fernet().encrypt(json.dumps(datos).encode()).decode()


def descifrar_json(texto: str) -> Dict[str, Any]:
    """Inverso de cifrar_json. Falla con un mensaje claro si la llave cambio."""
    try:
        return json.loads(_fernet().decrypt(texto.encode()))
    except InvalidToken:
        raise RuntimeError(
            "No se pudo descifrar el secreto: SECRETS_KEY cambió desde que se guardó. "
            "Hay que volver a digitar las credenciales.")
