"""Crea la PRIMERA empresa y su usuario propietario en una base nueva (recien cargada con base_produccion.sql).

Hace falta porque cada pieza pide a la otra: un usuario necesita una persona, la persona necesita una
empresa, y el alta de una empresa necesita un usuario existente. Este script resuelve el circulo con una
empresa provisional (id 0) que se elimina al terminar, todo en una sola transaccion.

Despues de esto, las empresas de los clientes se crean con POST /core/empresas/save (Postman, cabecera
x-admin-key) y el propietario las administra como superadministrador.

    venv\\Scripts\\python.exe -m scripts.crear_plataforma

Pide los datos por pantalla. La clave se escribe sin mostrarse y no queda guardada en ningun archivo.
"""
import getpass
import sys
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

# Registra todos los modelos
from app import main  # noqa: F401
from app.core.auth.security import obtener_password_hash
from app.database import SessionLocal
from app.modules.core.empresas import repository_empresa, schema_empresa
from app.modules.core.usuarios import repository_usuario

ID_PROVISIONAL = 0
LARGO_MINIMO_CLAVE = repository_usuario.LARGO_MINIMO_CLAVE


@dataclass
class Datos:
    # Empresa
    nom_emp: str
    razon_social: str
    cod_doc: str          # tipo de documento de la empresa, p. ej. NIT
    nit: str
    direccion: str
    cod_ciudad: str       # codigo DANE de la ciudad, p. ej. 76001
    telefono: str
    correo: str
    # Propietario
    usuario: str
    clave: str
    tipo_doc_persona: str  # p. ej. CC
    documento: str
    nombres: str
    apellidos: str


def crear(db: Session, d: Datos) -> int:
    """Crea la empresa y el propietario. Devuelve el id de la empresa. No confirma: quien llama decide."""
    if db.execute(text("SELECT count(*) FROM md_empresas")).scalar():
        raise ValueError("La base ya tiene empresas. Las empresas nuevas se crean con POST /core/empresas/save.")
    if db.execute(text("SELECT count(*) FROM md_usuarios WHERE usuario = :u"), {"u": d.usuario}).scalar():
        raise ValueError("Ya existe un usuario con ese nombre.")
    if len(d.clave) < LARGO_MINIMO_CLAVE:
        raise ValueError(f"La clave debe tener al menos {LARGO_MINIMO_CLAVE} caracteres.")

    ciudad = db.execute(text("SELECT id_ciudad FROM m_ciudades WHERE cod_ciudad = :c"), {"c": d.cod_ciudad}).scalar()
    if ciudad is None:
        raise ValueError(f"La ciudad {d.cod_ciudad} no esta en el catalogo m_ciudades. Cargue primero las ciudades.")
    tipo_doc = db.execute(text("SELECT id FROM m_tipodocumentos WHERE cod_tipodoc = :t"), {"t": d.tipo_doc_persona}).scalar()
    if tipo_doc is None:
        raise ValueError(f"El tipo de documento {d.tipo_doc_persona} no existe.")

    ahora = datetime.now()
    nombre_completo = f"{d.nombres} {d.apellidos}".strip()

    # 1. Empresa provisional, solo para poder crear la persona y el usuario
    db.execute(text("""INSERT INTO md_empresas (id_emp, nom_emp, razon_social, cod_doc, nit, direccion, cod_ciudad, telefono, correo, activa, fecha_mod)
                       VALUES (:i, 'provisional', 'provisional', 'NIT', '0', '-', :c, '0', '-', false, :f)"""),
               {"i": ID_PROVISIONAL, "c": int(d.cod_ciudad), "f": ahora})
    id_persona = db.execute(text("""INSERT INTO m_personas (id_emp, id_tipodoc, cod_tit, nombres, apellidos, nombre_completo, id_ciudad,
                                                          tipo_persona, fecha_mod, logs)
                                    VALUES (:e, :t, :d, :n, :a, :nc, :ci, 'N', :f, '[]') RETURNING id_persona"""),
                            {"e": ID_PROVISIONAL, "t": tipo_doc, "d": d.documento, "n": d.nombres, "a": d.apellidos,
                             "nc": nombre_completo, "ci": ciudad, "f": ahora}).scalar()
    id_usuario = db.execute(text("""INSERT INTO md_usuarios (usuario, clave, id_persona, nom_usuario, activo, fecha_mod, logs)
                                    VALUES (:u, :c, :p, :n, true, :f, '[]') RETURNING id_usuario"""),
                            {"u": d.usuario, "c": obtener_password_hash(d.clave), "p": id_persona, "n": nombre_completo, "f": ahora}).scalar()

    # 2. El alta normal de empresa: roles, catalogos base y el propietario como superadministrador.
    # Su persona en la empresa nueva se copia de la provisional.
    empresa = repository_empresa.create_empresa(db, schema_empresa.EmpresaCreate(
        nomEmp=d.nom_emp, razonSocial=d.razon_social, codDoc=d.cod_doc, nit=d.nit, direccion=d.direccion,
        codCiudad=int(d.cod_ciudad), telefono=d.telefono, correo=d.correo, usuario=d.usuario, fechaMod=ahora,
        logs=[{"operacion": "Nuevo", "usuario_mod": "plataforma", "fecha_mod": ahora.isoformat()}]))

    # 3. Se retira lo provisional: la cuenta pasa a su persona de la empresa real
    persona_real = db.execute(text("SELECT id_persona FROM md_empresaxuser WHERE id_usuario = :u AND id_emp = :e"),
                              {"u": id_usuario, "e": empresa.id_emp}).scalar()
    db.execute(text("UPDATE md_usuarios SET id_persona = :p, id_emp_principal = :e WHERE id_usuario = :u"),
               {"p": persona_real, "e": empresa.id_emp, "u": id_usuario})
    db.execute(text("DELETE FROM m_personas WHERE id_persona = :p"), {"p": id_persona})
    db.execute(text("DELETE FROM md_empresas WHERE id_emp = :e"), {"e": ID_PROVISIONAL})
    return empresa.id_emp


def pedir(etiqueta: str, defecto: str = "") -> str:
    sufijo = f" [{defecto}]" if defecto else ""
    valor = input(f"{etiqueta}{sufijo}: ").strip()
    return valor or defecto


def main_script() -> int:
    print("Primera empresa de la plataforma y su usuario propietario.\n")
    print("-- Empresa")
    nom_emp = pedir("Nombre comercial")
    razon = pedir("Razon social", nom_emp)
    cod_doc = pedir("Tipo de documento de la empresa", "NIT")
    nit = pedir("NIT (con digito de verificacion)")
    direccion = pedir("Direccion")
    cod_ciudad = pedir("Codigo DANE de la ciudad", "76001")
    telefono = pedir("Telefono")
    correo = pedir("Correo de la empresa")
    print("\n-- Propietario (superadministrador)")
    usuario = pedir("Usuario (para ingresar)")
    tipo_doc = pedir("Tipo de documento de la persona", "CC")
    documento = pedir("Numero de documento")
    nombres = pedir("Nombres")
    apellidos = pedir("Apellidos")
    clave = getpass.getpass("Clave: ")
    if clave != getpass.getpass("Repite la clave: "):
        print("Las claves no coinciden.")
        return 1

    db = SessionLocal()
    try:
        # La alta confirma por su cuenta; aqui todo debe ser una sola transaccion
        db.commit = db.flush
        id_emp = crear(db, Datos(nom_emp, razon, cod_doc, nit, direccion, cod_ciudad, telefono, correo,
                                 usuario, clave, tipo_doc, documento, nombres, apellidos))
        del db.commit
        db.commit()
    except ValueError as e:
        db.rollback()
        print(f"No se creo nada: {e}")
        return 1
    except Exception as e:  # noqa: BLE001
        db.rollback()
        print(f"No se creo nada. Error: {e}")
        return 1
    finally:
        db.close()

    print(f"\nListo. Empresa {id_emp} creada; el usuario '{usuario}' es su superadministrador.")
    print("Siguiente paso: ingresar a la aplicacion y crear las empresas de los clientes.")
    return 0


if __name__ == "__main__":
    sys.exit(main_script())
