from fastapi import APIRouter, Depends, HTTPException, Response, status,Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from typing import List
from app.database import get_db
from . import repository_articulos ,schema_articulos
from app.modules.stock.bodegas import repository_bodega
from app.modules.core.usuarios import model_usuario
from app.core.auth import security
from app.core.auth.permisos import verificar_permiso

# Codigo del formulario en md_menu (matriz de permisos). El id_emp de save/edit/delete
# es solo para el chequeo de permiso; el que se persiste en m_articulos.id_emp se
# deriva del negocio seleccionado (ver repository_articulos._obtener_negocio).
MENU_CODIGO = "INV_ART"
# Los articulos de servicio (tipo que no maneja inventario) se administran desde Comercial, con su
# propio permiso: un usuario de Inventario no crea ni edita servicios, y al reves.
MENU_SERVICIOS = "VEN_SERV"


def _menu_del_tipo(db: Session, id_tiposervicio: int) -> str:
    """Formulario de md_menu (matriz de permisos) que gobierna a los articulos de ese tipo."""
    return MENU_CODIGO if repository_articulos.tipo_maneja_inventario(db, id_tiposervicio) else MENU_SERVICIOS

router = APIRouter(
    prefix="/bodega/articulos",
    tags=["Stock - Articulos"])

@router.get("/pagination", response_model=schema_articulos.PaginatedArticuloResponse)
def list_bodegas_paginacion(
    page: int = Query(0, ge=0),
    size: int = Query(10, ge=1),
    texto: str = Query(None),
    maneja_inventario: bool | None = Query(None),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    return repository_articulos.get_articulos_paginated(db, page, size, contexto.id_emp, texto, maneja_inventario)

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
    solo_vendibles: bool = Query(False),
    solo_inventariables: bool = Query(False),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    return repository_articulos.find_codigoBarra_by_query(db, query, contexto.id_emp, solo_vendibles, solo_inventariables)

@router.get("/searchCodigoStock", response_model=List[schema_articulos.ArticuloSearchCodigoStock])
def search_articulos(
    query: str,
    solo_inventariables: bool = Query(False),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    return repository_articulos.find_articulos_by_query(db, query, contexto.id_emp, solo_inventariables)

#Validar si existe un codigo de barra para un articulo
@router.get("/searchArticuloByCodigoBarra", response_model=schema_articulos.GeneracionCodigoBarra)
def existe_barra(id_articulo: int, cod_barra: str, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    repository_articulos.validar_articulo_de_empresa(db, id_articulo, contexto.id_emp)
    existe = repository_articulos.check_exists_cod_barra(db, id_articulo, cod_barra)
    return repository_articulos.generacion_codigobarra(db,id_articulo,cod_barra)

#Valida el stock actual de los codigos de barra y valida si han tenido movimientos en el stock
@router.get("/stock-masivo", response_model=List[schema_articulos.ArticuloActualizacionDatos])
def get_stock_masivo(id_articulo: int,cadena: str,db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    repository_articulos.validar_articulo_de_empresa(db, id_articulo, contexto.id_emp)
    return repository_articulos.consultar_stock_codigosbarra(db, cadena, id_articulo)

@router.get("/lotes", response_model=List[schema_articulos.LoteDisponible])
def get_lotes_articulo(id_articulo: int, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    return repository_articulos.get_lotes_articulo(db, id_articulo, contexto.id_emp)

# Lotes vendibles de un articulo en la bodega/estado de la venta (con existencias, ordenados por
# vencimiento). Los usan venta directa y POS; el /lotes de arriba trae todos los lotes del articulo.
@router.get("/lotes/venta", response_model=List[schema_articulos.LoteVenta])
def get_lotes_venta(id_articulo: int, id_bodega: int, id_estado: int, id_trans: int | None = None,
                    db: Session = Depends(get_db),
                    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    repository_articulos.validar_articulo_de_empresa(db, id_articulo, contexto.id_emp)
    repository_bodega.validar_bodega_de_empresa(db, id_bodega, contexto.id_emp)
    return repository_articulos.get_lotes_venta(db, id_articulo, id_bodega, id_estado, contexto.id_emp, id_trans)

# Corrige la fecha de vencimiento de un lote existente (el codigo del lote no se puede cambiar).
@router.put("/lotes/{id_lote}/vencimiento")
def actualizar_vencimiento_lote(id_lote: int, datos: schema_articulos.LoteVencimientoUpdate, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "EDITAR")
    return repository_articulos.actualizar_vencimiento_lote(
        db, id_lote, datos.fec_vencimiento, contexto.id_emp, contexto.usuario.nom_usuario)

#Reserva un id de lote (nextval) sin insertar en m_lotes; se materializa al guardar la transaccion que lo usa.
@router.get("/lotes/reservar", response_model=schema_articulos.LoteReservado)
def reservar_lote(id_articulo: int, codigo_lote: str, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    repository_articulos.validar_articulo_de_empresa(db, id_articulo, contexto.id_emp)
    return repository_articulos.reservar_id_lote(db, id_articulo, codigo_lote)

@router.post("/save")
def save_articulo(articulo: schema_articulos.ArticuloCreate, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Crea una nueva bodega y retorna el objeto con su ID generado."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, _menu_del_tipo(db, articulo.id_tiposervicio), "CREAR")
    repository_articulos.create_articulo(db=db, obj=articulo)
    return {
            "status": "success",
            "message": "Articulo creada exitosamente",
            "data": None  # Omites el objeto completo para ahorrar recursos
    }


@router.put("/edit/{id_articulo}")
def actualizar_articulo(id_articulo: int, articulo: schema_articulos.ArticuloCreate, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Actualiza los datos de una bodega existente."""
    # Del articulo de la empresa activa (404 si no es suyo): se pide el permiso del tipo actual y del tipo nuevo
    actual = repository_articulos.get_articulo(db, id_articulo=id_articulo, id_emp=contexto.id_emp)
    if actual is None:
        raise HTTPException(status_code=404, detail="Articulo no encontrado")
    for menu in {_menu_del_tipo(db, actual.id_tiposervicio), _menu_del_tipo(db, articulo.id_tiposervicio)}:
        verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, menu, "EDITAR")
    repository_articulos.update_articulo(db, id_articulo=id_articulo, obj=articulo)
    return {
                "status": "success",
                "message": "Articulo actualizado exitosamente",
                "data": None  # Omites el objeto completo para ahorrar recursos
    }

@router.delete("/delete/{id_articulo}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_bodega(id_articulo: int, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Elimina un artiulo del sistema."""
    actual = repository_articulos.get_articulo(db, id_articulo=id_articulo, id_emp=contexto.id_emp)
    if actual is None:
        raise HTTPException(status_code=404, detail="Articulo no encontrada")
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, _menu_del_tipo(db, actual.id_tiposervicio), "ELIMINAR")
    success = repository_articulos.delete_articulo(db, id_articulo=id_articulo)
    if not success:
        raise HTTPException(status_code=404, detail="Articulo no encontrada")
    return None