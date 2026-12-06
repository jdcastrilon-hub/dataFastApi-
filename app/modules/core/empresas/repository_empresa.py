import base64
import hashlib
import struct
from typing import Any, Dict, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy import desc, func, text
from sqlalchemy.orm import Session , joinedload
from sqlalchemy.exc import IntegrityError, DataError
from . import model_empresa, schema_empresa
from app.exceptions import TransaccionValidationError
from app.modules.core.roles import model_rol
from app.modules.core.usuarios import model_usuario, repository_usuario
from app.modules.compras.personas import modelo_personas

MAX_LOGS_AUDITORIA = 10

def _limitar_logs(logs: list) -> list:
    if not logs:
        return logs
    return logs[-MAX_LOGS_AUDITORIA:]


# Obtener todas las bodegas ordenadas de mayor a menor
# Solo la empresa activa del token: antes devolvian TODAS las empresas del sistema a cualquier usuario
# autenticado (fuga entre clientes: nombres, razon social y negocios de las demas empresas).
def get_empresas(db: Session, id_emp: int):
    return db.query(model_empresa.Empresa).filter(model_empresa.Empresa.id_emp == id_emp).all()

def get_empresasByNegocios(db: Session, id_emp: int):
    return db.query(model_empresa.Empresa).options(
        joinedload(model_empresa.Empresa.negocios)).filter(model_empresa.Empresa.id_emp == id_emp).all()


# "Mi Empresa" (Administracion): un solo registro, el de la empresa activa.
def get_empresa(db: Session, id_emp: int):
    return db.query(model_empresa.Empresa).filter(model_empresa.Empresa.id_emp == id_emp).first()


def update_empresa_perfil(db: Session, id_emp: int, obj):
    db_empresa = get_empresa(db, id_emp)
    if not db_empresa:
        return None

    # Solo los campos de perfil - id_shard/id_plan nunca se tocan aqui, ni
    # siquiera si vinieran en el payload (no forman parte de EmpresaPerfilUpdate).
    db_empresa.nom_emp = obj.nom_emp
    db_empresa.razon_social = obj.razon_social
    db_empresa.cod_doc = obj.cod_doc
    db_empresa.nit = obj.nit
    db_empresa.direccion = obj.direccion
    db_empresa.cod_ciudad = obj.cod_ciudad
    db_empresa.telefono = obj.telefono
    db_empresa.correo = obj.correo
    db_empresa.regimen_fiscal = (obj.regimen_fiscal or '').strip() or None
    db_empresa.codigo_ciiu = (obj.codigo_ciiu or '').strip() or None
    db_empresa.logs = _limitar_logs([log.model_dump() for log in obj.logs])
    db_empresa.fecha_mod = obj.fecha_mod

    db.commit()
    db.refresh(db_empresa)
    return db_empresa


# ---- Logo de la empresa (tirilla). Se guarda un PNG ya normalizado por el navegador (blanco y negro,
# ancho maximo 576 px = papel de 80 mm); aqui solo se valida que sea PNG y que no se pase de tamano.
LOGO_MAX_BYTES = 100 * 1024
LOGO_MAX_ANCHO = 576
LOGO_MAX_ALTO = 300
_PNG_FIRMA = b"\x89PNG\r\n\x1a\n"


def validar_logo_png(datos: bytes) -> Tuple[int, int]:
    """Devuelve (ancho, alto) leidos de la cabecera IHDR; lanza 400 si no es un PNG valido o es muy grande."""
    if not datos:
        raise HTTPException(status_code=400, detail="El archivo del logo está vacío.")
    if len(datos) > LOGO_MAX_BYTES:
        raise HTTPException(status_code=400, detail=f"El logo pesa más de {LOGO_MAX_BYTES // 1024} KB.")
    if len(datos) < 33 or not datos.startswith(_PNG_FIRMA) or datos[12:16] != b"IHDR":
        raise HTTPException(status_code=400, detail="El logo debe ser una imagen PNG.")
    ancho, alto = struct.unpack(">II", datos[16:24])
    if ancho < 1 or alto < 1 or ancho > LOGO_MAX_ANCHO or alto > LOGO_MAX_ALTO:
        raise HTTPException(
            status_code=400, detail=f"El logo debe medir como máximo {LOGO_MAX_ANCHO} x {LOGO_MAX_ALTO} píxeles.")
    return ancho, alto


def get_logo(db: Session, id_emp: int):
    return db.query(model_empresa.EmpresaLogo).filter(model_empresa.EmpresaLogo.id_emp == id_emp).first()


def logo_datos(db: Session, id_emp: int) -> Optional[Dict[str, Any]]:
    """El logo como data URL (lo que pide pdfMake) con su huella, o None si la empresa no tiene."""
    logo = get_logo(db, id_emp)
    if logo is None:
        return None
    b64 = base64.b64encode(logo.imagen).decode("ascii")
    return {"dataUrl": f"data:{logo.tipo_mime};base64,{b64}", "huella": logo.huella, "ancho": logo.ancho, "alto": logo.alto}


def guardar_logo(db: Session, id_emp: int, datos: bytes) -> None:
    ancho, alto = validar_logo_png(datos)
    huella = hashlib.sha256(datos).hexdigest()
    logo = get_logo(db, id_emp)
    if logo is None:
        logo = model_empresa.EmpresaLogo(id_emp=id_emp)
        db.add(logo)
    logo.imagen, logo.tipo_mime, logo.ancho, logo.alto, logo.huella = datos, "image/png", ancho, alto, huella
    logo.fecha_mod = func.now()
    db.commit()


def eliminar_logo(db: Session, id_emp: int) -> None:
    logo = get_logo(db, id_emp)
    if logo is not None:
        db.delete(logo)
        db.commit()


# Provisioning: crea la empresa, su rol superadmin, asocia un usuario YA
# EXISTENTE (nunca se crea uno aqui) y carga los 4 maestros base (via
# sp_core_nuevaempresa) - todo en una sola transaccion. Ver
# docs/tecnica/specs/core/creacion-empresa.md.
def create_empresa(db: Session, obj: schema_empresa.EmpresaCreate):
    try:
        bd_empresa = model_empresa.Empresa(
            nom_emp=obj.nom_emp,
            razon_social=obj.razon_social,
            cod_doc=obj.cod_doc,
            nit=obj.nit,
            direccion=obj.direccion,
            cod_ciudad=obj.cod_ciudad,
            telefono=obj.telefono,
            correo=obj.correo,
            activa=True,
            logs=_limitar_logs([log.model_dump() for log in obj.logs]),
            fecha_mod=obj.fecha_mod,
        )
        db.add(bd_empresa)
        db.flush()  # necesitamos bd_empresa.id_emp

        # logs/fecha_mod de los roles = los de la empresa (mismo criterio que el SP
        # con los maestros): RolBase.logs es obligatorio en el response, un NULL
        # rompe la apertura del registro en la app.
        logs_empresa = bd_empresa.logs or []
        bd_rol = model_rol.Rol(
            id_emp=bd_empresa.id_emp,
            codigo="SUPERADMIN",
            nombre="Superadmin",
            descripcion="Rol de administracion total, creado automaticamente al provisionar la empresa",
            activo=True,
            es_superadmin=True,
            logs=logs_empresa,
            fecha_mod=bd_empresa.fecha_mod,
        )
        db.add(bd_rol)
        db.flush()  # necesitamos bd_rol.id_rol

        # Rol base "Admin" - toda empresa nace con SUPERADMIN + Admin, para
        # tener un orden consistente entre empresas. Nace vacio (sin ningun
        # md_rol_permiso) - el superadmin lo configura desde Permisos, mismo
        # criterio deny-by-default que ya usa el resto del sistema. No se
        # asocia a ningun usuario aca (a diferencia de SUPERADMIN): queda como
        # plantilla lista para asignar a los usuarios que se creen despues.
        # es_protegido=True: no se puede eliminar desde la pantalla de Roles
        # (ver repository_rol.py::delete_rol).
        db.add(model_rol.Rol(
            id_emp=bd_empresa.id_emp,
            codigo="Admin",
            nombre="Administrador",
            descripcion="Rol base de la empresa, sin permisos precargados - se configura desde Permisos",
            activo=True,
            es_protegido=True,
            logs=logs_empresa,
            fecha_mod=bd_empresa.fecha_mod,
        ))

        # El usuario administrador debe preexistir - no se crea aqui ni se
        # pre-valida (una sola llamada de guardado que falla con mensaje claro,
        # no verificaciones aparte). Si no existe, id_usuario queda None y el
        # NOT NULL de md_empresaxuser/md_usuarioxrol lo rechaza mas abajo.
        usuario_db = db.query(model_usuario.Usuario).filter(
            model_usuario.Usuario.usuario == obj.usuario
        ).first()
        id_usuario = usuario_db.id_usuario if usuario_db else None

        # Su persona en la empresa nueva: la que ya tenga con ese documento o una copia de la de origen
        id_persona = None
        if usuario_db:
            origen = db.get(modelo_personas.Persona, usuario_db.id_persona)
            id_persona = repository_usuario.persona_para_empresa(db, bd_empresa.id_emp, origen)

        db.add(model_empresa.EmpresaXUser(id_usuario=id_usuario, id_emp=bd_empresa.id_emp, activo=True, id_persona=id_persona))
        db.add(model_rol.RolXUsuario(id_usuario=id_usuario, id_rol=bd_rol.id_rol))

        # Catalogos base de arranque (estados/unidades/motivos de ajuste/tipos de
        # servicio) - valores fijos definidos en el SP, no una copia de otra
        # empresa (ver migracion 433c60103665_agregar_sp_core_nuevaempresa).
        db.execute(text("CALL public.sp_core_nuevaempresa(:id_emp)"), {"id_emp": bd_empresa.id_emp})

        db.commit()
        db.refresh(bd_empresa)
        return bd_empresa
    except (IntegrityError, DataError):
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise TransaccionValidationError(str(e))