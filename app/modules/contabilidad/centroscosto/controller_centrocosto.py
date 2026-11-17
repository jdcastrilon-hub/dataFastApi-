from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from typing import List
from app.database import get_db
from app.core.auth import security
from app.core.auth.permisos import verificar_permiso
from . import repository_centrocosto, schema_centrocosto

# Codigo del formulario en md_menu (matriz de permisos)
MENU_CODIGO = "CON_CC"

router = APIRouter(
    prefix="/contabilidad/centroscosto",
    tags=["Contabilidad - Centros de costo"])


@router.get("/pagination", response_model=schema_centrocosto.PaginatedCentroCostoResponse)
def list_paginacion(
    page: int = Query(0, ge=0),
    size: int = Query(10, ge=1),
    texto: str = Query(None),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    return repository_centrocosto.get_paginated(db, page, size, contexto.id_emp, texto)


@router.get("/listCombo", response_model=List[schema_centrocosto.CentroCostoCombo])
def list_combo(db: Session = Depends(get_db),
               contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Registros activos de la empresa para selectores."""
    return repository_centrocosto.get_combo(db, contexto.id_emp)


@router.get("/search", response_model=schema_centrocosto.CentroCostoBase)
def obtener(id_centrocosto: int, db: Session = Depends(get_db),
             contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    db_obj = repository_centrocosto.get_one(db, id_centrocosto, contexto.id_emp)
    if db_obj is None:
        raise HTTPException(status_code=404, detail="Registro no encontrado")
    return db_obj


@router.post("/save")
def crear(obj: schema_centrocosto.CentroCostoCreate, db: Session = Depends(get_db),
          contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Crea un centro de costo. La empresa sale del token. No se atrapan excepciones de BD a proposito:
    los handlers globales devuelven el mensaje amigable (ej. codigo duplicado)."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "CREAR")
    repository_centrocosto.create(db, obj, contexto.id_emp)
    return {"status": "success", "message": "Registro creado exitosamente", "data": None}


@router.put("/edit")
def editar(id_centrocosto: int, obj: schema_centrocosto.CentroCostoCreate, db: Session = Depends(get_db),
           contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    if repository_centrocosto.get_one(db, id_centrocosto, contexto.id_emp) is None:
        raise HTTPException(status_code=404, detail="Registro no encontrado")
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "EDITAR")
    repository_centrocosto.update(db, id_centrocosto, contexto.id_emp, obj)
    return {"status": "success", "message": "Registro editado exitosamente", "data": None}


@router.delete("/delete", status_code=status.HTTP_204_NO_CONTENT)
def eliminar(id_centrocosto: int, db: Session = Depends(get_db),
             contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    if repository_centrocosto.get_one(db, id_centrocosto, contexto.id_emp) is None:
        raise HTTPException(status_code=404, detail="Registro no encontrado")
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "ELIMINAR")
    repository_centrocosto.delete(db, id_centrocosto, contexto.id_emp)
    return None
