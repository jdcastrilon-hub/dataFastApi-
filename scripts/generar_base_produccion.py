"""Genera el archivo SQL con el que se crea la base de un entorno NUEVO (produccion, pruebas) a partir de la
base de desarrollo: la estructura completa (tablas, funciones, triggers) mas los datos base globales
(menus, permisos, modulos, catalogos DIAN, tipos de documento...). NO incluye empresas, usuarios ni datos
de negocio.

Por que asi y no con las migraciones: las migraciones de Alembic no pueden crear la base desde cero (varias
modifican procedimientos que se editaron directamente en la base). Con este archivo la base nueva queda
IGUAL a la de desarrollo, y como incluye alembic_version, desde ahi las migraciones nuevas se aplican
normalmente (`alembic upgrade head` no hace nada si ya esta al dia).

Usa pg_dump (PostgreSQL 15 o superior). Se ejecuta con la base de desarrollo al dia (en la ultima migracion):

    venv\\Scripts\\python.exe -m scripts.generar_base_produccion [archivo_de_salida]

Por defecto escribe deploy/base_produccion.sql (esa carpeta no se sube a Git: es un archivo generado).
Para cargarlo en el servidor vea deploy/LEEME.md.
"""
import glob
import os
import subprocess
import sys

from dotenv import load_dotenv
from sqlalchemy.engine import make_url

# Tablas globales (sin id_emp) cuyos datos son la base del sistema y viajan con el volcado
TABLAS_BASE = [
    "alembic_version",
    "md_modulo", "md_permisos", "md_menu", "md_menu_permisos",
    "md_reporte", "md_reporte_accion",
    "m_pais", "m_departamentos", "m_ciudades",
    "m_tipodocumentos", "m_tipoimpuesto", "m_dian_catalogo",
    "m_periodicidad", "m_costeo", "m_formulaprestamo", "m_proveedor_fe",
]

# Despues de cargar los datos, cada secuencia queda en el maximo de su tabla (si no, el siguiente
# formulario que se agregue al menu chocaria con un id ya usado).
AJUSTAR_SECUENCIAS = """
DO $$
DECLARE r record; secuencia text;
BEGIN
  FOR r IN
    SELECT a.attrelid::regclass AS tabla, a.attname AS columna, pg_get_expr(d.adbin, d.adrelid) AS valor
    FROM pg_attribute a
    JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
    WHERE a.attrelid = ANY (ARRAY[{tablas}]::regclass[]) AND pg_get_expr(d.adbin, d.adrelid) LIKE 'nextval(%'
  LOOP
    secuencia := substring(r.valor from 'nextval\\(''([^'']+)''');
    EXECUTE format('SELECT setval(%L, GREATEST(COALESCE((SELECT MAX(%I) FROM %s), 0), 1), (SELECT COUNT(*) FROM %s) > 0)',
                   secuencia, r.columna, r.tabla, r.tabla);
  END LOOP;
END $$;
"""


def buscar_pg_dump() -> str:
    if os.getenv("PG_DUMP"):
        return os.environ["PG_DUMP"]
    candidatos = sorted(glob.glob(r"C:\Program Files\PostgreSQL\*\bin\pg_dump.exe"), reverse=True)
    if candidatos:
        return candidatos[0]
    return "pg_dump"


def volcar(pg_dump: str, url, argumentos: list[str]) -> str:
    entorno = {**os.environ, "PGPASSWORD": url.password or ""}
    comando = [pg_dump, "-h", url.host or "localhost", "-p", str(url.port or 5432), "-U", url.username,
               "--no-owner", "--no-privileges", *argumentos, url.database]
    # errors="replace": los avisos de pg_dump pueden venir en la codificacion de Windows (con tildes)
    r = subprocess.run(comando, capture_output=True, text=True, encoding="utf-8", errors="replace", env=entorno)
    if r.returncode != 0:
        raise SystemExit("pg_dump fallo: " + r.stderr.strip()[:500])
    if r.stderr.strip():
        print("Aviso de pg_dump:", r.stderr.strip()[:400])
    # - restrict / unrestrict: comandos de proteccion de pg_dump >= 15.15 que un psql mas viejo no entiende.
    # - CREATE SCHEMA public: toda base nueva ya lo trae.
    ignorar = ("\\restrict", "\\unrestrict", "CREATE SCHEMA public;", "COMMENT ON SCHEMA public")
    return "\n".join(l for l in r.stdout.splitlines() if not l.startswith(ignorar)) + "\n"


def main() -> None:
    load_dotenv()
    url = make_url(os.environ["DATABASE_URL"])
    salida = sys.argv[1] if len(sys.argv) > 1 else os.path.join("deploy", "base_produccion.sql")
    pg_dump = buscar_pg_dump()

    estructura = volcar(pg_dump, url, ["--schema-only", "--schema=public"])
    datos = volcar(pg_dump, url, ["--data-only", "--schema=public", *[a for t in TABLAS_BASE for a in ("-t", f"public.{t}")]])
    tablas_sql = ", ".join(f"'public.{t}'" for t in TABLAS_BASE if t != "alembic_version")

    os.makedirs(os.path.dirname(salida) or ".", exist_ok=True)
    with open(salida, "w", encoding="utf-8", newline="\n") as f:
        f.write("-- Base de un entorno nuevo de Nekoor: estructura + datos base. Generado por scripts/generar_base_produccion.py\n")
        f.write(estructura)
        f.write("\n-- Datos base\n")
        f.write(datos)
        f.write("\n-- Secuencias al maximo de sus tablas\n")
        f.write(AJUSTAR_SECUENCIAS.format(tablas=tablas_sql))
    print(f"Archivo generado: {salida} ({os.path.getsize(salida) // 1024} KB)")
    print("Contiene la estructura y los datos base de: " + ", ".join(TABLAS_BASE))


if __name__ == "__main__":
    main()
