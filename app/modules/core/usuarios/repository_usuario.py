from sqlalchemy import desc, or_
from sqlalchemy.orm import Session, joinedload
from . import model_usuario, esquema_usuario
from app.modules.compras.personas import modelo_personas
from app.modules.core.empresas.model_empresa import EmpresaXUser
from app.modules.core.roles import model_rol
from app.modules.core.sucursales import model_sucursal
from app.core.auth.security import obtener_password_hash

# Máximo de entradas de auditoría que se conservan en el jsonb "logs".
MAX_LOGS_AUDITORIA = 10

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
            or_(
                model_usuario.Usuario.usuario.ilike(search_filter),
                model_usuario.Usuario.nom_usuario.ilike(search_filter)
            )
        )
        .order_by(model_usuario.Usuario.nom_usuario)
        .limit(20)
        .all()
    )


# Obtener un usuario por ID, solo si pertenece a la empresa indicada (con su persona asociada)
def get_usuario(db: Session, usuario_id: int, id_emp: int):
    db_usuario = db.query(model_usuario.Usuario)\
        .join(EmpresaXUser, EmpresaXUser.id_usuario == model_usuario.Usuario.id_usuario)\
        .options(joinedload(model_usuario.Usuario.persona))\
        .filter(
            model_usuario.Usuario.id_usuario == usuario_id,
            EmpresaXUser.id_emp == id_emp
        ).first()

    if db_usuario:
        # Atributos ad-hoc (no son columnas/relationship del modelo) - solo para
        # que UsuarioResponse pueda devolver el rol/sucursales ya asignados y
        # el formulario de edicion los pre-seleccione en los pickers.
        db_usuario.id_rol = _id_rol_asignado(db, usuario_id, id_emp)
        db_usuario.sucursales = _ids_sucursal_asignada(db, usuario_id, id_emp)

    return db_usuario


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
def _sincronizar_roles_sucursales(db: Session, usuario_id: int, id_emp: int, id_rol_nuevo: int | None, ids_sucursal: list[int]):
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
    items = query.order_by(desc(model_usuario.Usuario.fecha_mod)).offset(offset).limit(size).all()

    total_pages = (total_records + size - 1) // size

    return {
        "content": items,
        "totalElements": total_records,
        "totalPages": total_pages,
        "number": page,
        "size": size
    }


# Crear un usuario: registra md_usuarios y lo asocia a la empresa via md_empresaxuser
def create_usuario(db: Session, obj: esquema_usuario.UsuarioCreate):
    logs_dict = _limitar_logs([log.model_dump() for log in obj.logs])
    persona_id_final = obj.id_persona

    # La clave es NOT NULL en la BD: si viene vacia, se deja en None a proposito para
    # que el manejador global de IntegrityError devuelva un mensaje amigable (sin
    # necesidad de una validacion previa por separado).
    clave_segura = obtener_password_hash(obj.clave) if obj.clave else None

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
        activo=True
    )
    db.add(bd_empresaxuser)

    # 4. Asignar de una vez a sus tablas base (rol/sucursal) - aprovecha el
    # alta en vez de obligar a ir a Roles/Sucursales por separado despues.
    _sincronizar_roles_sucursales(db, bd_usuario.id_usuario, obj.id_emp, obj.id_rol, obj.sucursales)

    db.commit()
    db.refresh(bd_usuario)

    return bd_usuario


# Actualizar un usuario existente. Tambien actualiza los datos propios de la persona
# ligada (misma logica que proveedores: no se permite reasignar a otra persona desde
# aqui, solo corregir los datos de la que ya esta ligada). La asociacion a empresa
# (md_empresaxuser) no se toca aqui, se fija solo al crear.
def update_usuario(db: Session, usuario_id: int, id_emp: int, obj: esquema_usuario.UsuarioCreate):
    db_query = db.query(model_usuario.Usuario).filter(model_usuario.Usuario.id_usuario == usuario_id)
    db_usuario = db_query.first()

    if db_usuario:
        logs_dict = _limitar_logs([log.model_dump() for log in obj.logs])

        valores = {
            "usuario": obj.usuario,
            "nom_usuario": obj.nom_usuario,
            "activo": obj.activo,
            "logs": logs_dict,
            "fecha_mod": obj.fecha_mod
        }
        # Clave en blanco = no cambiarla
        if obj.clave:
            valores["clave"] = obtener_password_hash(obj.clave)

        db_query.update(valores, synchronize_session=False)

        if obj.persona:
            db.query(modelo_personas.Persona)\
                .filter(modelo_personas.Persona.id_persona == db_usuario.id_persona)\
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

        _sincronizar_roles_sucursales(db, usuario_id, id_emp, obj.id_rol, obj.sucursales)

        db.commit()
        db.refresh(db_usuario)
    return db_usuario


# "Mi Perfil": el propio usuario logueado, con los roles que tiene en la empresa
# activa. id_usuario sale siempre del JWT (usuario_autenticado), nunca de un
# parametro del cliente - no es un CRUD administrativo, es autoservicio.
def get_mi_perfil(db: Session, id_usuario: int, id_emp: int):
    db_usuario = db.query(model_usuario.Usuario)\
        .options(joinedload(model_usuario.Usuario.persona))\
        .filter(model_usuario.Usuario.id_usuario == id_usuario)\
        .first()
    if not db_usuario:
        return None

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
        "persona": db_usuario.persona,
        "roles": roles,
        "logs": db_usuario.logs or [],
    }


# Edita los datos propios (usuario/nomUsuario + su persona ligada). No toca
# activo/clave/logs de rol - eso sigue siendo resorte de Administracion.
def update_mi_perfil(db: Session, id_usuario: int, obj: esquema_usuario.MiPerfilUpdate):
    db_usuario = db.query(model_usuario.Usuario).filter(model_usuario.Usuario.id_usuario == id_usuario).first()
    if not db_usuario:
        return None

    logs_dict = _limitar_logs([log.model_dump() for log in obj.logs])

    db_usuario.usuario = obj.usuario
    db_usuario.nom_usuario = obj.nom_usuario
    db_usuario.logs = logs_dict
    db_usuario.fecha_mod = obj.fecha_mod

    db.query(modelo_personas.Persona)\
        .filter(modelo_personas.Persona.id_persona == db_usuario.id_persona)\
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
