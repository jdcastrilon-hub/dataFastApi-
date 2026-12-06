"""Genera claves nuevas para un entorno (desarrollo o produccion) y las muestra en pantalla.

Se ejecuta en tu terminal; los valores no se guardan en ningun archivo. Copialos tu a
Easypanel (variables del servicio de la API) o a tu .env. Cada entorno debe tener los suyos.

    venv\\Scripts\\python.exe -m scripts.generar_claves
"""
import secrets

from cryptography.fernet import Fernet

print("SECRET_KEY=" + secrets.token_urlsafe(48))
print("ADMIN_KEY=" + secrets.token_urlsafe(32))
print("SECRETS_KEY=" + Fernet.generate_key().decode())
