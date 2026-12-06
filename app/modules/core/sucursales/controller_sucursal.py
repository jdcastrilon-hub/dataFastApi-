from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from typing import List
from app.database import get_db
from . import repository_sucursal, schema_sucursal
from app.modules.core.usuarios import model_usuario
from app.core.auth import security
from app.core.auth.permisos import verificar_permiso
from app.modules.core.roles.repository_rol import usuario_es_superadmin


# Codigo del formulario en md_menu (matriz de permisos)
MENU_CODIGO = "ADM_SUC"

router = APIRouter(
    prefix="/core/sucursal",
    tags=["Sucursales"])

@router.get("/pagination", response_model=schema_sucursal.PaginatedSucursalResponse)
def list_sucursales_paginacion(
    page: int = Query(0, ge=0),
    size: int = Query(10, ge=1),
    texto: str = Query(None),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    return repository_sucursal.get_sucursales_paginated(db, page, size, contexto.id_emp, texto)

@router.get("/search", response_model=schema_sucursal.SucursalBase)
def obtener_sucursal(
    id_sucursal: int,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Busca una sucursal especifica x ID, solo si pertenece a la empresa actual."""
    db_sucursal = repository_sucursal.get_sucursal(db, id_sucursal=id_sucursal, id_emp=contexto.id_emp)
    if db_sucursal is None:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")
    return db_sucursal

@router.post("/save")
def crear_sucursal(sucursal: schema_sucursal.SucursalCreate, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Crea una nueva sucursal. No se atrapa la excepcion aqui a proposito: los errores
    de integridad (ej. codigo duplicado en la misma empresa) los resuelve el
    manejador global con un mensaje amigable."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "CREAR")
    sucursal.id_emp = contexto.id_emp  # la empresa sale del token, no del body
    repository_sucursal.create_sucursal(db=db, obj=sucursal)
    return {
        "status": "success",
        "message": "Sucursal creada exitosamente",
        "data": None
    }

@router.put("/edit/{id_sucursal}")
def actualizar_sucursal(id_sucursal: int, sucursal: schema_sucursal.SucursalCreate, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Edita una sucursal existente (ver nota en crear_sucursal sobre el manejo de errores)."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "EDITAR")
    sucursal.id_emp = contexto.id_emp
    db_actual = repository_sucursal.update_sucursal(db, id_sucursal=id_sucursal, id_emp=contexto.id_emp, obj=sucursal)
    if db_actual is None:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")
    return {
        "status": "success",
        "message": "Sucursal editada exitosamente",
        "data": None
    }

@router.delete("/delete/{id_sucursal}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_sucursal(id_sucursal: int, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Elimina una sucursal del sistema."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "ELIMINAR")
    success = repository_sucursal.delete_sucursal(db, id_sucursal=id_sucursal, id_emp=contexto.id_emp)
    if not success:
        raise HTTPException(status_code=404, detail="Sucursal no encontrada")
    return None

@router.get("/list", response_model=List[schema_sucursal.SucursalBase])
def list_sucursales(page: int = 0, size: int = 100, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    print("page")
    return repository_sucursal.get_sucursales(db, page, size)

@router.get("/combo", response_model=List[schema_sucursal.SucursalListCombo])
def list_sucursales(page: int = 0, size: int = 100, db: Session = Depends(get_db),  contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    print("page")
    return repository_sucursal.get_sucursales(db, contexto.id_emp)

@router.get("/comboBybodegas", response_model=List[schema_sucursal.SucursalListComboByBodegas])
def list_sucursales_With_Bodegas(db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    return repository_sucursal.get_sucursales_by_bodegas(db, id_empresa=contexto.id_emp)

@router.get("/comboBycajas", response_model=List[schema_sucursal.SucursalListComboByCajas])
def list_sucursales_With_Cajas(usuario: str = None, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Sucursales con sus cajas POS, para elegir en Abrir Turno. La empresa sale del
    token (id_empresa se acepta solo por compatibilidad). Un usuario normal ve unicamente
    las cajas que tiene asignadas (m_cajasxuser); el superadmin ve todas las de la empresa
    y puede abrir turno en cualquiera, sin estar asociado."""
    if usuario_es_superadmin(db, contexto.usuario.id_usuario, contexto.id_emp):
        usuario = None
    return repository_sucursal.get_sucursales_by_cajas(db, id_empresa=contexto.id_emp, usuario=usuario)
