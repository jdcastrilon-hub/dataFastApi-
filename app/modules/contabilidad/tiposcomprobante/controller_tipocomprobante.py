from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from typing import List
from app.database import get_db
from app.core.auth import security
from app.core.auth.permisos import verificar_permiso
from . import repository_tipocomprobante, schema_tipocomprobante

# Codigo del formulario en md_menu (matriz de permisos)
MENU_CODIGO = "CON_TCOMP"

router = APIRouter(
    prefix="/contabilidad/tiposcomprobante",
    tags=["Contabilidad - Tipos de comprobante"])


@router.get("/pagination", response_model=schema_tipocomprobante.PaginatedTipoComprobanteResponse)
def list_paginacion(
    page: int = Query(0, ge=0),
    size: int = Query(10, ge=1),
    texto: str = Query(None),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    return repository_tipocomprobante.get_paginated(db, page, size, contexto.id_emp, texto)


@router.get("/listCombo", response_model=List[schema_tipocomprobante.TipoComprobanteCombo])
def list_combo(db: Session = Depends(get_db),
               contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Registros activos de la empresa para selectores."""
    return repository_tipocomprobante.get_combo(db, contexto.id_emp)


@router.get("/search", response_model=schema_tipocomprobante.TipoComprobanteBase)
def obtener(id_tipocomprobante: int, db: Session = Depends(get_db),
             contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    db_obj = repository_tipocomprobante.get_one(db, id_tipocomprobante, contexto.id_emp)
    if db_obj is None:
        raise HTTPException(status_code=404, detail="Registro no encontrado")
    return db_obj


@router.post("/save")
def crear(obj: schema_tipocomprobante.TipoComprobanteCreate, db: Session = Depends(get_db),
          contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Crea un tipo de comprobante. La empresa sale del token. No se atrapan excepciones de BD a proposito:
    los handlers globales devuelven el mensaje amigable (ej. codigo duplicado)."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "CREAR")
    repository_tipocomprobante.create(db, obj, contexto.id_emp)
    return {"status": "success", "message": "Registro creado exitosamente", "data": None}


@router.put("/edit")
def editar(id_tipocomprobante: int, obj: schema_tipocomprobante.TipoComprobanteCreate, db: Session = Depends(get_db),
           contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    if repository_tipocomprobante.get_one(db, id_tipocomprobante, contexto.id_emp) is None:
        raise HTTPException(status_code=404, detail="Registro no encontrado")
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "EDITAR")
    repository_tipocomprobante.update(db, id_tipocomprobante, contexto.id_emp, obj)
    return {"status": "success", "message": "Registro editado exitosamente", "data": None}


@router.delete("/delete", status_code=status.HTTP_204_NO_CONTENT)
def eliminar(id_tipocomprobante: int, db: Session = Depends(get_db),
             contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    if repository_tipocomprobante.get_one(db, id_tipocomprobante, contexto.id_emp) is None:
        raise HTTPException(status_code=404, detail="Registro no encontrado")
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "ELIMINAR")
    repository_tipocomprobante.delete(db, id_tipocomprobante, contexto.id_emp)
    return None
