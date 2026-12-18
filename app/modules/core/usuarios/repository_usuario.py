from datetime import datetime
from fastapi import HTTPException
from sqlalchemy import and_, desc, or_
from sqlalchemy.orm import Session
from . import model_usuario, esquema_usuario, repository_acceso
from app.modules.compras.personas import modelo_personas
from app.modules.core.empresas.model_empresa import EmpresaXUser
from app.modules.core.roles import model_rol
from app.modules.core.roles.repository_rol import usuario_es_superadmin
from app.modules.core.sucursales import model_sucursal
from app.modules.core.informes import repository_plantilla
from app.core.auth.security import obtener_password_hash, verificar_password

# Máximo de entradas de auditoría que se conservan en el jsonb "logs".
MAX_LOGS_AUDITORIA = 10

LARGO_MINIMO_CLAVE = 8
LARGO_MAXIMO_CLAVE_BYTES = 72  # limite de bcrypt: lo que pase de ahi no cuenta

def _limitar_logs(logs):
    if not logs:
        return logs
    return logs[-MAX_LOGS_AUDITORIA:]


def find_usuarios_by_query(db: Session, query: str, id_emp: int):
    search_filter = f"%{query}%"

    return (
        db.query(
            model_usuario.Usuario.id_usuario.label("idUsuario"),
            model_usuario.Usuario.usuario.label("usuario"),
            model_usuario.Usuario.nom_usuario.label("nombreCompleto")
        )
        # Solo usuarios asociados a la empresa actual (via md_empresaxuser) - este
        # combo se usa para asignar usuarios a roles/sucursales/cajas/conceptos, y
        # asignarle algo de otra empresa a un usuario que nunca perteneció a ella
        # no tiene sentido.
        .join(EmpresaXUser, EmpresaXUser.id_usuario == model_usuario.Usuario.id_usuario)
        .filter(
            model_usuario.Usuario.activo == True,
            EmpresaXUser.id_emp == id_emp,
            EmpresaXUser.activo == True,
            or_(
                model_usuario.Usuario.usuario.ilike(search_filter),
                model_usuario.Usuario.nom_usuario.ilike(search_filter)
            )
        )
        .order_by(model_usuario.Usuario.nom_usuario)
        .limit(20)
        .all()
    )


def _usuario_de_la_empresa(db: Session, usuario_id: int, id_emp: int):
    """(usuario, acceso) solo si el usuario tiene relacion con la empresa."""
    return db.query(model_usuario.Usuario, EmpresaXUser)\
        .join(EmpresaXUser, EmpresaXUser.id_usuario == model_usuario.Usuario.id_usuario)\
        .filter(
            model_usuario.Usuario.id_usuario == usuario_id,
            EmpresaXUser.id_emp == id_emp
        ).first()


def persona_para_empresa(db: Session, id_emp: int, origen: modelo_personas.Persona) -> int:
    """La persona de un usuario EN una empresa: la que la empresa ya tenga con ese documento (sin
    modificarla) o, si no la tiene, una copia de la de origen. Cada empresa lleva su propio directorio."""
    existente = db.query(modelo_personas.Persona.id_persona).filter(
        modelo_personas.Persona.id_emp == id_emp, modelo_personas.Persona.cod_tit == origen.cod_tit).first()
    if existente:
        return existente.id_persona

    copia = modelo_personas.Persona(
        id_emp=id_emp, id_tipodoc=origen.id_tipodoc, cod_tit=origen.cod_tit, nombres=origen.nombres,
        apellidos=origen.apellidos, nombre_completo=origen.nombre_completo, sexo=origen.sexo,
        fec_nacimiento=origen.fec_nacimiento, direccion=origen.direccion, telefono=origen.telefono,
        mail=origen.mail, id_ciudad=origen.id_ciudad, tipo_persona=origen.tipo_persona,
        logs=origen.logs, fecha_mod=datetime.now())
    db.add(copia)
    db.flush()
    return copia.id_persona


# Obtener un usuario por ID, solo si pertenece a la empresa indicada (con su persona asociada).
# Devuelve un dict y no el objeto ORM porque "activo" es el estado EN ESTA EMPRESA
# (cuenta y acceso), que no es la columna md_usuarios.activo.
def get_usuario(db: Session, usuario_id: int, id_emp: int):
    fila = _usuario_de_la_empresa(db, usuario_id, id_emp)
    if fila is None:
        return None
    usuario, acceso = fila

    return {
        "id_usuario": usuario.id_usuario,
        "id_persona": acceso.id_persona,
        "usuario": usuario.usuario,
        "nom_usuario": usuario.nom_usuario,
        "activo": bool(usuario.activo and acceso.activo),
        "fecha_mod": usuario.fecha_mod,
        "logs": usuario.logs or [],
        "persona": db.get(modelo_personas.Persona, acceso.id_persona),
        # Rol/sucursales ya asignados, para pre-seleccionar los pickers al editar
        "id_rol": _id_rol_asignado(db, usuario_id, id_emp),
        "sucursales": _ids_sucursal_asignada(db, usuario_id, id_emp),
        "es_compartido": repository_acceso.es_compartido(db, usuario_id),
    }


# Un usuario tiene a lo sumo un rol no-superadmin por empresa (ver
# repository_rol.py::_validar_un_rol_por_usuario) - de haber mas de uno por
# alguna inconsistencia previa a esta regla, se devuelve cualquiera de ellos,
# no es un caso que deberia poder ocurrir de aca en adelante.
def _id_rol_asignado(db: Session, usuario_id: int, id_emp: int) -> int | None:
    fila = db.query(model_rol.RolXUsuario.id_rol)\
        .join(model_rol.Rol, model_rol.Rol.id_rol == model_rol.RolXUsuario.id_rol)\
        .filter(
            model_rol.RolXUsuario.id_usuario == usuario_id,
            model_rol.Rol.id_emp == id_emp,
            model_rol.Rol.es_superadmin == False
        ).first()
    return fila.id_rol if fila else None


def _ids_sucursal_asignada(db: Session, usuario_id: int, id_emp: int) -> list[int]:
    return [
        row.id_sucursal for row in
        db.query(model_sucursal.SucursalXUsuario.id_sucursal)
        .join(model_sucursal.Sucursal, model_sucursal.Sucursal.id == model_sucursal.SucursalXUsuario.id_sucursal)
        .filter(model_sucursal.SucursalXUsuario.id_usuario == usuario_id, model_sucursal.Sucursal.id_emp == id_emp)
        .all()
    ]


# Reemplaza (borra e reinserta) el rol/sucursales de un usuario dentro de UNA
# sola empresa - un usuario puede pertenecer a varias empresas (o tener otro
# rol en otra), asi que el borrado nunca es "todo lo del usuario", siempre
# acotado a lo que pertenece a este id_emp. Los ids recibidos se validan
# contra la empresa (defensivo, se descartan en silencio los que no
# pertenezcan - mismo criterio que guardar_matriz). Los roles superadmin
# quedan fuera de este picker en ambas direcciones (ni se otorgan ni se
# revocan desde aca) - esa asignacion sigue siendo exclusiva de la propia
# pantalla de Roles. Un usuario solo puede tener UN rol no-superadmin por
# empresa (ver repository_rol.py::_validar_un_rol_por_usuario, misma regla
# aplicada del otro lado en la grilla de usuarios del rol) - id_rol_nuevo es
# unico, no una lista, asi que la reemplazamos directamente en vez de
# necesitar una validacion de conflicto (siempre reemplaza, nunca se suma).
def _sincronizar_roles_sucursales(db: Session, usuario_id: int, id_emp: int, id_rol_nuevo: int | None, ids_sucursal: list[int],
                                  id_actor: int | None = None):
    # Se lee ANTES de borrar: la plantilla de informes solo se aplica si el rol cambia de verdad
    rol_anterior = repository_plantilla.rol_de_informes(db, usuario_id, id_emp)
    ids_rol_asignables = set(
        row.id_rol for row in
        db.query(model_rol.Rol.id_rol)
        .filter(model_rol.Rol.id_emp == id_emp, model_rol.Rol.es_superadmin == False)
        .all()
    )
    ids_sucursal_de_la_empresa = set(
        row.id for row in db.query(model_sucursal.Sucursal.id).filter(model_sucursal.Sucursal.id_emp == id_emp).all()
    )

    db.query(model_rol.RolXUsuario).filter(
        model_rol.RolXUsuario.id_usuario == usuario_id,
        model_rol.RolXUsuario.id_rol.in_(ids_rol_asignables)
    ).delete(synchronize_session=False)
    db.query(model_sucursal.SucursalXUsuario).filter(
        model_sucursal.SucursalXUsuario.id_usuario == usuario_id,
        model_sucursal.SucursalXUsuario.id_sucursal.in_(ids_sucursal_de_la_empresa)
    ).delete(synchronize_session=False)

    if id_rol_nuevo is not None and id_rol_nuevo in ids_rol_asignables:
        db.add(model_rol.RolXUsuario(id_usuario=usuario_id, id_rol=id_rol_nuevo))
    for id_sucursal in ids_sucursal_de_la_empresa.intersection(ids_sucursal):
        db.add(model_sucursal.SucursalXUsuario(id_usuario=usuario_id, id_sucursal=id_sucursal))

    rol_final = id_rol_nuevo if id_rol_nuevo in ids_rol_asignables else None
    repository_plantilla.aplicar_cambio_de_rol(db, usuario_id, id_emp, rol_anterior, rol_final, id_actor)


# Paginacion: solo usuarios asociados (via md_empresaxuser) a la empresa indicada
def get_usuario_paginated(db: Session, page: int, size: int, id_emp: int, texto: str = None):
    query = db.query(model_usuario.Usuario)\
        .join(EmpresaXUser, EmpresaXUser.id_usuario == model_usuario.Usuario.id_usuario)\
        .filter(EmpresaXUser.id_emp == id_emp)

    if texto:
        patron = f"%{texto}%"
        query = query.filter(
            or_(
                model_usuario.Usuario.usuario.ilike(patron),
                model_usuario.Usuario.nom_usuario.ilike(patron)
            )
        )

    total_records = query.count()

    offset = page * size
    # "activo" en la lista es el estado en esta empresa: cuenta y acceso
    filas = query.add_columns(and_(model_usuario.Usuario.activo, EmpresaXUser.activo))\
        .order_by(desc(model_usuario.Usuario.fecha_mod)).offset(offset).limit(size).all()
    items = [
        {
            "id_usuario": usuario.id_usuario,
            "usuario": usuario.usuario,
            "nom_usuario": usuario.nom_usuario,
            "activo": bool(activo),
            "fecha_mod": usuario.fecha_mod,
        }
        for usuario, activo in filas
    ]

    total_pages = (total_records + size - 1) // size

    return {
        "content": items,
        "totalElements": total_records,
        "totalPages": total_pages,
        "number": page,
        "size": size
    }


# Crear un usuario: registra md_usuarios y lo asocia a la empresa via md_empresaxuser
def create_usuario(db: Session, obj: esquema_usuario.UsuarioCreate, id_actor: int | None = None):
    logs_dict = _limitar_logs([log.model_dump() for log in obj.logs])
    persona_id_final = obj.id_persona

    # La clave es NOT NULL en la BD: si viene vacia, se deja en None a proposito para
    # que el manejador global de IntegrityError devuelva un mensaje amigable (sin
    # necesidad de una validacion previa por separado).
    clave_segura = obtener_password_hash(obj.clave) if obj.clave else None

    if obj.id_persona:
        persona_propia = db.query(modelo_personas.Persona.id_persona).filter(
            modelo_personas.Persona.id_persona == obj.id_persona,
            modelo_personas.Persona.id_emp == obj.id_emp).first()
        if persona_propia is None:
            raise HTTPException(status_code=400, detail="La persona seleccionada no pertenece a la empresa activa.")

    if obj.id_persona == 0:
        # 1. Crear persona
        bd_persona = modelo_personas.Persona(
            id_emp=obj.id_emp,
            id_tipodoc=obj.persona.id_tipodoc,
            cod_tit=obj.persona.cod_tit,
            nombres=obj.persona.nombres,
            apellidos=obj.persona.apellidos,
            nombre_completo=obj.persona.nombre_completo,
            sexo=obj.persona.sexo,
            fec_nacimiento=obj.persona.fec_nacimiento,
            direccion=obj.persona.direccion,
            telefono=obj.persona.telefono,
            mail=obj.persona.mail,
            id_ciudad=obj.persona.id_ciudad,
            tipo_persona=obj.persona.tipo_persona,
            logs=logs_dict,
            fecha_mod=obj.fecha_mod
        )
        db.add(bd_persona)
        db.flush()
        persona_id_final = bd_persona.id_persona

    # 2. Crear usuario
    bd_usuario = model_usuario.Usuario(
        usuario=obj.usuario,
        clave=clave_segura,
        id_persona=persona_id_final,
        nom_usuario=obj.nom_usuario,
        activo=obj.activo,
        logs=logs_dict,
        fecha_mod=obj.fecha_mod
    )
    db.add(bd_usuario)
    db.flush()

    # 3. Asociar el usuario a la empresa actual
    bd_empresaxuser = EmpresaXUser(
        id_usuario=bd_usuario.id_usuario,
        id_emp=obj.id_emp,
        activo=True,
        id_persona=persona_id_final
    )
    db.add(bd_empresaxuser)

    # 4. Asignar de una vez a sus tablas base (rol/sucursal) - aprovecha el
    # alta en vez de obligar a ir a Roles/Sucursales por separado despues.
    _sincronizar_roles_sucursales(db, bd_usuario.id_usuario, obj.id_emp, obj.id_rol, obj.sucursales, id_actor)

    db.commit()
    db.refresh(bd_usuario)

    return bd_usuario


def _validar_edicion(db: Session, usuario: model_usuario.Usuario, id_emp: int,
                     obj: esquema_usuario.UsuarioCreate, id_actor: int, compartido: bool) -> None:
    """Reglas que no dependen del permiso: protegen la cuenta de quien SI puede
    editar usuarios (ver docs/tecnica/specs/core/seguridad-administracion.md)."""
    if usuario_es_superadmin(db, usuario.id_usuario, id_emp) and not usuario_es_superadmin(db, id_actor, id_emp):
        raise HTTPException(status_code=403, detail="Solo un superadministrador puede modificar a otro superadministrador.")

    if compartido:
        if obj.usuario != usuario.usuario or obj.nom_usuario != usuario.nom_usuario or obj.clave:
            raise HTTPException(
                status_code=403,
                detail="Este usuario pertenece a varias empresas: su usuario, nombre y clave no se cambian desde una "
                       "empresa. Puedes cambiar su rol, sus sucursales y su acceso a esta empresa.")
        if obj.activo and not usuario.activo:
            raise HTTPException(
                status_code=403,
                detail="La cuenta de este usuario está bloqueada. Solicita su reactivación a quien administra la plataforma.")


# Actualizar un usuario existente. Tambien actualiza los datos propios de la persona
# ligada (misma logica que proveedores: no se permite reasignar a otra persona desde
# aqui, solo corregir los datos de la que ya esta ligada). En un usuario compartido
# entre empresas, "activo" es el acceso a la empresa actual y la cuenta no se toca.
def update_usuario(db: Session, usuario_id: int, id_emp: int, obj: esquema_usuario.UsuarioCreate,
                   id_actor: int):
    fila = _usuario_de_la_empresa(db, usuario_id, id_emp)
    db_query = db.query(model_usuario.Usuario).filter(model_usuario.Usuario.id_usuario == usuario_id)
    db_usuario = fila[0] if fila else None

    if db_usuario:
        acceso = fila[1]
        compartido = repository_acceso.es_compartido(db, usuario_id)
        _validar_edicion(db, db_usuario, id_emp, obj, id_actor, compartido)

        logs_dict = _limitar_logs([log.model_dump() for log in obj.logs])

        valores = {
            "logs": logs_dict,
            "fecha_mod": obj.fecha_mod
        }
        if compartido:
            acceso.activo = obj.activo
        else:
            valores.update({"usuario": obj.usuario, "nom_usuario": obj.nom_usuario, "activo": obj.activo})
            if obj.activo:
                acceso.activo = True
            # Clave en blanco = no cambiarla
            if obj.clave:
                valores["clave"] = obtener_password_hash(obj.clave)

        db_query.update(valores, synchronize_session=False)

        if obj.persona:
            db.query(modelo_personas.Persona)\
                .filter(modelo_personas.Persona.id_persona == acceso.id_persona)\
                .update({
                    "id_tipodoc": obj.persona.id_tipodoc,
                    "cod_tit": obj.persona.cod_tit,
                    "nombres": obj.persona.nombres,
                    "apellidos": obj.persona.apellidos,
                    "nombre_completo": obj.persona.nombre_completo,
                    "sexo": obj.persona.sexo,
                    "fec_nacimiento": obj.persona.fec_nacimiento,
                    "direccion": obj.persona.direccion,
                    "telefono": obj.persona.telefono,
                    "mail": obj.persona.mail,
                    "id_ciudad": obj.persona.id_ciudad,
                    "tipo_persona": obj.persona.tipo_persona,
                    "fecha_mod": obj.fecha_mod
                }, synchronize_session=False)

        _sincronizar_roles_sucursales(db, usuario_id, id_emp, obj.id_rol, obj.sucursales, id_actor)

        db.commit()
        db.refresh(db_usuario)
    return db_usuario


# "Mi Perfil": el propio usuario logueado, con los roles que tiene en la empresa
# activa. id_usuario sale siempre del JWT (usuario_autenticado), nunca de un
# parametro del cliente - no es un CRUD administrativo, es autoservicio.
def get_mi_perfil(db: Session, id_usuario: int, id_emp: int):
    fila = _usuario_de_la_empresa(db, id_usuario, id_emp)
    if fila is None:
        return None
    db_usuario, acceso = fila

    roles = db.query(model_rol.Rol)\
        .join(model_rol.RolXUsuario, model_rol.RolXUsuario.id_rol == model_rol.Rol.id_rol)\
        .filter(
            model_rol.RolXUsuario.id_usuario == id_usuario,
            model_rol.Rol.id_emp == id_emp,
            model_rol.Rol.activo == True
        ).all()

    return {
        "id_usuario": db_usuario.id_usuario,
        "usuario": db_usuario.usuario,
        "nom_usuario": db_usuario.nom_usuario,
        "persona": db.get(modelo_personas.Persona, acceso.id_persona),
        "roles": roles,
        "logs": db_usuario.logs or [],
    }


# Edita los datos propios (usuario/nomUsuario + su persona ligada). No toca
# activo/clave/logs de rol - eso sigue siendo resorte de Administracion.
def update_mi_perfil(db: Session, id_usuario: int, id_emp: int, obj: esquema_usuario.MiPerfilUpdate):
    fila = _usuario_de_la_empresa(db, id_usuario, id_emp)
    if fila is None:
        return None
    db_usuario, acceso = fila

    logs_dict = _limitar_logs([log.model_dump() for log in obj.logs])

    db_usuario.usuario = obj.usuario
    db_usuario.nom_usuario = obj.nom_usuario
    db_usuario.logs = logs_dict
    db_usuario.fecha_mod = obj.fecha_mod

    db.query(modelo_personas.Persona)\
        .filter(modelo_personas.Persona.id_persona == acceso.id_persona)\
        .update({
            "id_tipodoc": obj.persona.id_tipodoc,
            "cod_tit": obj.persona.cod_tit,
            "nombres": obj.persona.nombres,
            "apellidos": obj.persona.apellidos,
            "nombre_completo": obj.persona.nombre_completo,
            "sexo": obj.persona.sexo,
            "fec_nacimiento": obj.persona.fec_nacimiento,
            "direccion": obj.persona.direccion,
            "telefono": obj.persona.telefono,
            "mail": obj.persona.mail,
            "id_ciudad": obj.persona.id_ciudad,
            "tipo_persona": obj.persona.tipo_persona,
            "fecha_mod": obj.fecha_mod
        }, synchronize_session=False)

    db.commit()
    db.refresh(db_usuario)
    return db_usuario


def error_de_clave_nueva(clave: str) -> str | None:
    if len(clave) < LARGO_MINIMO_CLAVE:
        return f"La clave nueva debe tener al menos {LARGO_MINIMO_CLAVE} caracteres."
    if len(clave.encode("utf-8")) > LARGO_MAXIMO_CLAVE_BYTES:
        return "La clave nueva es demasiado larga."
    return None


def guardar_clave(db: Session, usuario: model_usuario.Usuario, clave_nueva: str, usuario_mod: str) -> None:
    ahora = datetime.now()
    usuario.clave = obtener_password_hash(clave_nueva)
    usuario.logs = _limitar_logs(list(usuario.logs or []) + [
        {"operacion": "Cambio de clave", "usuario_mod": usuario_mod, "fecha_mod": ahora.isoformat()}])
    usuario.fecha_mod = ahora
    db.commit()


# El propio usuario cambia su clave: es la unica via cuando pertenece a varias
# empresas. Las reglas van aqui y no como restricciones de Pydantic para que un
# error de validacion nunca devuelva la clave en la respuesta.
def cambiar_mi_clave(db: Session, usuario: model_usuario.Usuario, obj: esquema_usuario.CambioClave) -> None:
    if not verificar_password(obj.clave_actual, usuario.clave):
        # 400 y no 401: un 401 le cierra la sesion en el frontend
        raise HTTPException(status_code=400, detail="La clave actual no es correcta.")
    error = error_de_clave_nueva(obj.clave_nueva)
    if error:
        raise HTTPException(status_code=400, detail=error)
    if obj.clave_nueva == obj.clave_actual:
        raise HTTPException(status_code=400, detail="La clave nueva debe ser distinta de la actual.")
    guardar_clave(db, usuario, obj.clave_nueva, usuario.usuario)


# Asociar a la empresa activa un usuario que ya existe en otra. El usuario y el
# documento de su persona tienen que coincidir (quien administra no puede
# descubrir cuentas ajenas con solo adivinar un nombre). La cuenta no se toca:
# solo se crea su acceso, con su persona en esta empresa, rol y sucursales.
def asociar_existente(db: Session, id_emp: int, obj: esquema_usuario.AsociarUsuario,
                      actor: model_usuario.Usuario) -> model_usuario.Usuario:
    usuario = db.query(model_usuario.Usuario).filter(model_usuario.Usuario.usuario == obj.usuario.strip()).first()

    origen = None
    if usuario:
        ids_persona = {usuario.id_persona}.union(
            fila.id_persona for fila in db.query(EmpresaXUser.id_persona).filter(EmpresaXUser.id_usuario == usuario.id_usuario))
        origen = db.query(modelo_personas.Persona).filter(
            modelo_personas.Persona.id_persona.in_(ids_persona),
            modelo_personas.Persona.cod_tit == obj.documento.strip()).first()
    if origen is None:
        # Un solo mensaje para ambos casos: no se revela cual de los dos datos falla
        raise HTTPException(status_code=400, detail="No existe un usuario con ese nombre y ese documento.")

    if db.query(EmpresaXUser.id_usuario).filter(
            EmpresaXUser.id_usuario == usuario.id_usuario, EmpresaXUser.id_emp == id_emp).first():
        raise HTTPException(status_code=400, detail="Este usuario ya está asociado a esta empresa: búscalo en la lista.")
    if not usuario.activo:
        raise HTTPException(
            status_code=403,
            detail="La cuenta de este usuario está bloqueada. Solicita su reactivación a quien administra la plataforma.")

    db.add(EmpresaXUser(id_usuario=usuario.id_usuario, id_emp=id_emp, activo=True,
                        id_persona=persona_para_empresa(db, id_emp, origen)))
    db.flush()

    _sincronizar_roles_sucursales(db, usuario.id_usuario, id_emp, obj.id_rol, obj.sucursales, actor.id_usuario)
    usuario.logs = _limitar_logs(list(usuario.logs or []) + [
        {"operacion": "Asociado a empresa", "usuario_mod": actor.usuario, "fecha_mod": datetime.now().isoformat()}])

    db.commit()
    return usuario


def cambiar_mi_avatar(db: Session, id_usuario: int, avatar: str | None) -> None:
    # fecha_mod se conserva: cambiar de gato no es modificar el usuario (la lista de Administracion ordena por ella)
    db.query(model_usuario.Usuario).filter(model_usuario.Usuario.id_usuario == id_usuario).update(
        {model_usuario.Usuario.avatar: avatar, model_usuario.Usuario.fecha_mod: model_usuario.Usuario.fecha_mod},
        synchronize_session=False)
    db.commit()
