from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import List
from app.database import get_db
from . import repository_usuario, esquema_usuario
from app.modules.core.usuarios import model_usuario
from app.core.auth import security
from app.core.auth.permisos import verificar_permiso

# Codigo del formulario en md_menu (matriz de permisos)
MENU_CODIGO = "ADM_USR"

router = APIRouter(
    prefix="/core/usuarios",
    tags=["Core - usuario"])

@router.get("/pagination", response_model=esquema_usuario.PaginatedUsuarioResponse)
def list_usuarios_paginacion(
    page: int = Query(0, ge=0),
    size: int = Query(10, ge=1),
    texto: str = Query(None),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    return repository_usuario.get_usuario_paginated(db, page, size, contexto.id_emp, texto)

@router.get("/search", response_model=List[esquema_usuario.UsuarioSearch])
def usuario_search(
    query: str,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Autocompletar (combo-usuario: asignacion en roles/sucursales/cajas/conceptos,
    etc), acotado a los usuarios de la empresa actual. No confundir con /detalle,
    que es la busqueda por id usada por la pantalla de edicion."""
    return repository_usuario.find_usuarios_by_query(db, query, contexto.id_emp)

@router.get("/detalle", response_model=esquema_usuario.UsuarioResponse)
def obtener_usuario(
    usuario_id: int,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Busca un usuario especifico x ID, solo si pertenece a la empresa actual."""
    db_usuario = repository_usuario.get_usuario(db, usuario_id=usuario_id, id_emp=contexto.id_emp)
    if db_usuario is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    return db_usuario

@router.post("/save")
def create_usuario(db_usuario: esquema_usuario.UsuarioCreate, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Crea un nuevo usuario (y lo asocia a la empresa actual via md_empresaxuser).
    No se atrapa la excepcion aqui a proposito: asi los errores de integridad
    (ej. usuario o documento duplicado) los resuelve el manejador global de
    IntegrityError con un mensaje amigable, en una sola llamada."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "CREAR")
    db_usuario.id_emp = contexto.id_emp  # la empresa sale del token, no del body
    repository_usuario.create_usuario(db=db, obj=db_usuario, id_actor=contexto.usuario.id_usuario)
    return {
        "status": "success",
        "message": "Usuario creado exitosamente",
        "data": None
    }

@router.post("/asociar")
def asociar_usuario_existente(obj: esquema_usuario.AsociarUsuario, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Asocia a la empresa activa un usuario que ya existe en otra (ver
    repository_usuario.asociar_existente). Mismo permiso que crear un usuario."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "CREAR")
    repository_usuario.asociar_existente(db, contexto.id_emp, obj, contexto.usuario)
    return {
        "status": "success",
        "message": "Usuario asociado exitosamente",
        "data": None
    }

@router.put("/edit")
def actualizar_usuario(usuario_id: int, db_usuario: esquema_usuario.UsuarioCreate, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Actualiza los datos propios de un usuario existente (ver nota en create_usuario sobre el manejo de errores)."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "EDITAR")
    db_actual = repository_usuario.get_usuario(db, usuario_id=usuario_id, id_emp=contexto.id_emp)
    if db_actual is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    db_usuario.id_emp = contexto.id_emp
    repository_usuario.update_usuario(db, usuario_id=usuario_id, id_emp=contexto.id_emp, obj=db_usuario,
                                      id_actor=contexto.usuario.id_usuario)
    return {
        "status": "success",
        "message": "Usuario editado exitosamente",
        "data": None
    }

@router.get("/mi-perfil", response_model=esquema_usuario.MiPerfilResponse)
def obtener_mi_perfil(db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Datos propios del usuario logueado (modal 'Mi Perfil' del toolbar): su
    md_usuarios + m_personas, mas los roles que tiene en la empresa activa."""
    perfil = repository_usuario.get_mi_perfil(db, id_usuario=contexto.usuario.id_usuario, id_emp=contexto.id_emp)
    if perfil is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    return perfil

@router.put("/mi-perfil")
def actualizar_mi_perfil(obj: esquema_usuario.MiPerfilUpdate, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Edita los datos propios del usuario logueado. Sin verificar_permiso: cada
    usuario siempre puede editar su propio perfil, no es un permiso administrable.
    id_usuario sale del JWT, nunca de un parametro - no se puede editar el perfil
    de otro usuario desde aca (ver nota en create_usuario sobre manejo de errores)."""
    db_usuario = repository_usuario.update_mi_perfil(db, id_usuario=contexto.usuario.id_usuario, id_emp=contexto.id_emp, obj=obj)
    if db_usuario is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    return {
        "status": "success",
        "message": "Perfil actualizado exitosamente",
        "data": None
    }

@router.get("/mi-avatar", response_model=esquema_usuario.AvatarUsuario)
def obtener_mi_avatar(contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Gato del usuario logueado (saludo del inicio y barra superior)."""
    return {"avatar": contexto.usuario.avatar}

@router.put("/mi-avatar")
def cambiar_mi_avatar(obj: esquema_usuario.AvatarUsuario, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Autoservicio como mi-perfil: sin verificar_permiso y el usuario sale del JWT."""
    repository_usuario.cambiar_mi_avatar(db, contexto.usuario.id_usuario, obj.avatar)
    return {
        "status": "success",
        "message": "Avatar actualizado",
        "data": None
    }

@router.put("/mi-clave")
def cambiar_mi_clave(obj: esquema_usuario.CambioClave, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Cambia la clave del usuario logueado. Sin verificar_permiso, igual que
    mi-perfil: es autoservicio y el usuario sale del JWT."""
    repository_usuario.cambiar_mi_clave(db, contexto.usuario, obj)
    return {
        "status": "success",
        "message": "Contraseña actualizada exitosamente",
        "data": None
    }
