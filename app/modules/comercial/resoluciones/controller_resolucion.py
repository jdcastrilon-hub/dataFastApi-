from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.auth import security
from app.core.auth.permisos import verificar_permiso
from app.database import get_db
from . import repository_resolucion, schema_resolucion

# Codigo del formulario en md_menu (matriz de permisos)
MENU_CODIGO = "VEN_RESOL"

router = APIRouter(
    prefix="/comercial/resoluciones",
    tags=["Comercial - Resoluciones"])


def _resolucion_de_la_empresa(db: Session, id_resolucion: int, contexto: security.ContextoUsuario):
    db_resolucion = repository_resolucion.get_resolucion_by_id(db, id_resolucion, contexto.id_emp)
    if db_resolucion is None:
        raise HTTPException(status_code=404, detail="Resolución no encontrada")
    return db_resolucion


@router.get("/pagination", response_model=schema_resolucion.PaginatedResolucionResponse)
def list_resoluciones_paginacion(
        page: int = Query(0, ge=0),
        size: int = Query(10, ge=1),
        texto: str = Query(None),
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    return repository_resolucion.get_resoluciones_paginated(db, page, size, contexto.id_emp, texto)


@router.get("/listCombo", response_model=List[schema_resolucion.ResolucionCombo])
def list_resoluciones_combo(
        clase: str,
        id_sucursal: Optional[int] = Query(None),
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Resoluciones activas de una clase, de toda la empresa o de la sucursal indicada."""
    return repository_resolucion.get_resoluciones_combo(db, contexto.id_emp, clase, id_sucursal)


@router.get("/search", response_model=schema_resolucion.ResolucionDetalle)
def obtener_resolucion(
        id: int,
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    db_resolucion = _resolucion_de_la_empresa(db, id, contexto)
    detalle = schema_resolucion.ResolucionDetalle.model_validate(db_resolucion)
    detalle.usada = repository_resolucion.es_usada(db, db_resolucion.id)
    return detalle


@router.get("/preview", response_model=schema_resolucion.ResolucionPreview)
def previsualizar_numero(
        id: int,
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Siguiente numero tentativo de la resolucion, sin consumirlo."""
    return repository_resolucion.previsualizar_numero(db, id, contexto.id_emp)


@router.post("/save")
def crear_resolucion(
        resolucion: schema_resolucion.ResolucionCreate,
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Crea una resolucion. Un duplicado o una regla de BD violada lo resuelve el
    manejador global de errores; las reglas de negocio responden 400 con su causa."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "CREAR")
    repository_resolucion.create_resolucion(db=db, obj=resolucion, id_emp=contexto.id_emp)
    return {
        "status": "success",
        "message": "Resolución creada exitosamente",
        "data": None
    }


@router.put("/edit/{id_resolucion}")
def actualizar_resolucion(
        id_resolucion: int,
        resolucion: schema_resolucion.ResolucionCreate,
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    db_resolucion = _resolucion_de_la_empresa(db, id_resolucion, contexto)
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "EDITAR")
    repository_resolucion.update_resolucion(db, db_resolucion, resolucion)
    return {
        "status": "success",
        "message": "Resolución actualizada exitosamente",
        "data": None
    }


@router.delete("/delete/{id_resolucion}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_resolucion(
        id_resolucion: int,
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    db_resolucion = _resolucion_de_la_empresa(db, id_resolucion, contexto)
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "ELIMINAR")
    repository_resolucion.delete_resolucion(db, db_resolucion)
    return None
