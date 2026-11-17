from typing import List, Literal, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from app.database import get_db
from app.core.auth import security
from . import repository_inventariofisico, schema_inventariofisico

# Pendiente a proposito (decision del usuario, 2026-11-14): sin entrada en md_menu, sin
# verificar_permiso ni guard de ruta todavia. Cuando se agreguen, el MENU_CODIGO va aqui.

router = APIRouter(
    prefix="/bodega/inventariofisico",
    tags=["Stock - Inventario Fisico"])


@router.get("/pagination", response_model=schema_inventariofisico.PaginatedInventarioFisicoResponse)
def list_inventarios_paginacion(
    page: int = Query(0, ge=0),
    size: int = Query(10, ge=1),
    texto: str = Query(None),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    return repository_inventariofisico.get_inventarios_paginated(db, page, size, contexto.id_emp, texto)


@router.get("/resumen-alcance", response_model=schema_inventariofisico.ResumenAlcance)
def resumen_alcance(
    id_bodega: int,
    tipo_alcance: Literal["BODEGA", "CATEGORIA", "SUBCATEGORIA"],
    ids_categorias: List[int] = Query(default=[]),
    ids_subcategorias: List[int] = Query(default=[]),
    id_negocio: Optional[int] = None,
    incluir_sin_existencias: bool = False,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Subcategorias (con su cantidad de articulos) que quedarian en el inventario con el alcance
    elegido. Alimenta el resumen del paso 1 y la matriz de asignacion del paso 2."""
    return repository_inventariofisico.get_resumen_alcance(
        db, contexto.id_emp, id_bodega, tipo_alcance, ids_categorias, ids_subcategorias,
        id_negocio, incluir_sin_existencias)


@router.post("/iniciar", response_model=schema_inventariofisico.InventarioIniciado)
def iniciar_inventario(
    obj: schema_inventariofisico.InventarioFisicoCreate,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Crea el inventario fisico (alcance + contadores + asignacion) y congela la foto de stock,
    en una sola llamada."""
    return repository_inventariofisico.iniciar_inventario(db, contexto.id_emp, contexto.usuario.usuario, obj)


@router.get("/search", response_model=schema_inventariofisico.InventarioFisicoResponse)
def obtener_inventario(
    id_trans: int,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Un inventario fisico especifico (cabecera, contadores y subcategorias con su equipo)."""
    inventario = repository_inventariofisico.get_inventario(db, id_trans, contexto.id_emp)
    if inventario is None:
        raise HTTPException(status_code=404, detail="Inventario no encontrado")
    return inventario


@router.delete("/delete", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_inventario(
    id_trans: int,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Elimina un inventario ABIERTO o CONTADO: no tiene impacto en stock que revertir."""
    if not repository_inventariofisico.delete_inventario(db, id_trans, contexto.id_emp):
        raise HTTPException(status_code=404, detail="Inventario no encontrado")
    return None
