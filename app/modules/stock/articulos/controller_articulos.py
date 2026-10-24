from fastapi import APIRouter, Depends, HTTPException, Response, status,Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from typing import List
from app.database import get_db
from . import repository_articulos ,schema_articulos
from app.modules.core.usuarios import model_usuario
from app.core.auth import security
from app.core.auth.permisos import verificar_permiso

# Codigo del formulario en md_menu (matriz de permisos). El id_emp de save/edit/delete
# es solo para el chequeo de permiso; el que se persiste en m_articulos.id_emp se
# deriva del negocio seleccionado (ver repository_articulos._obtener_negocio).
MENU_CODIGO = "INV_ART"

router = APIRouter(
    prefix="/bodega/articulos",
    tags=["Stock - Articulos"])

@router.get("/pagination", response_model=schema_articulos.PaginatedArticuloResponse)
def list_bodegas_paginacion(
    page: int = Query(0, ge=0),
    size: int = Query(10, ge=1),
    texto: str = Query(None),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    return repository_articulos.get_articulos_paginated(db, page, size, contexto.id_emp, texto)

@router.get("/manejaLotes", response_model=bool)
def existe_articulo_con_lote(db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Indica si al menos un articulo del catalogo de la empresa activa maneja lote -
    usado para decidir si vale la pena mostrar la columna "Lote" en grillas de detalle
    (Compra Directa, etc.)."""
    return repository_articulos.existe_articulo_con_lote(db, contexto.id_emp)

@router.get("/search", response_model=schema_articulos.ArticulosBase)
def obtener_bodega(id_articulo: int, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Busca un articulo específico x ID, dentro de la empresa activa."""
    bd_articulo = repository_articulos.get_articulo(db, id_articulo=id_articulo, id_emp=contexto.id_emp)
    if bd_articulo is None:
        raise HTTPException(status_code=404, detail="Articulo no encontrado")
    return bd_articulo

@router.get("/searchCodigoBarra", response_model=List[schema_articulos.ArticuloSearchCodigoBarra])
def search_articulos(
    query: str,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    return repository_articulos.find_codigoBarra_by_query(db, query, contexto.id_emp)

@router.get("/searchCodigoStock", response_model=List[schema_articulos.ArticuloSearchCodigoStock])
def search_articulos(
    query: str,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    return repository_articulos.find_articulos_by_query(db, query, contexto.id_emp)

#Validar si existe un codigo de barra para un articulo
@router.get("/searchArticuloByCodigoBarra", response_model=schema_articulos.GeneracionCodigoBarra)
def existe_barra(id_articulo: int, cod_barra: str, db: Session = Depends(get_db), usuario_autenticado: model_usuario.Usuario = Depends(security.obtener_usuario_actual)):
    existe = repository_articulos.check_exists_cod_barra(db, id_articulo, cod_barra)
    return repository_articulos.generacion_codigobarra(db,id_articulo,cod_barra)

#Valida el stock actual de los codigos de barra y valida si han tenido movimientos en el stock
@router.get("/stock-masivo", response_model=List[schema_articulos.ArticuloActualizacionDatos])
def get_stock_masivo(id_articulo: int,cadena: str,db: Session = Depends(get_db), usuario_autenticado: model_usuario.Usuario = Depends(security.obtener_usuario_actual)):
    return repository_articulos.consultar_stock_codigosbarra(db, cadena, id_articulo)

@router.get("/lotes", response_model=List[schema_articulos.LoteDisponible])
def get_lotes_articulo(id_articulo: int, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    return repository_articulos.get_lotes_articulo(db, id_articulo, contexto.id_emp)

#Reserva un id de lote (nextval) sin insertar en m_lotes; se materializa al guardar la transaccion que lo usa.
@router.get("/lotes/reservar", response_model=schema_articulos.LoteReservado)
def reservar_lote(id_articulo: int, codigo_lote: str, db: Session = Depends(get_db), usuario_autenticado: model_usuario.Usuario = Depends(security.obtener_usuario_actual)):
    return repository_articulos.reservar_id_lote(db, id_articulo, codigo_lote)

@router.post("/save")
def save_articulo(articulo: schema_articulos.ArticuloCreate, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Crea una nueva bodega y retorna el objeto con su ID generado."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "CREAR")
    repository_articulos.create_articulo(db=db, obj=articulo)
    return {
            "status": "success",
            "message": "Articulo creada exitosamente",
            "data": None  # Omites el objeto completo para ahorrar recursos
    }


@router.put("/edit/{id_articulo}")
def actualizar_articulo(id_articulo: int, articulo: schema_articulos.ArticuloCreate, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Actualiza los datos de una bodega existente."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "EDITAR")
    repository_articulos.update_articulo(db, id_articulo=id_articulo, obj=articulo)
    return {
                "status": "success",
                "message": "Articulo actualizado exitosamente",
                "data": None  # Omites el objeto completo para ahorrar recursos
    }

@router.delete("/delete/{id_articulo}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_bodega(id_articulo: int, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Elimina un artiulo del sistema."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "ELIMINAR")
    success = repository_articulos.delete_articulo(db, id_articulo=id_articulo)
    if not success:
        raise HTTPException(status_code=404, detail="Articulo no encontrada")
    return None