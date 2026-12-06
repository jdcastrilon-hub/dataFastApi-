from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Response, status,Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from typing import List, Optional
from app.database import get_db
from . import repository_monitor, schema_monitor
from app.modules.core.usuarios import model_usuario
from app.core.auth import security
from app.modules.core.informes.repository_informe import verificar_informe
from app.core.auth.permisos import verificar_permiso

router = APIRouter(
    prefix="/bodega/monitor",
    tags=["Stock - Monitor"])

@router.get("/filtrovista1", response_model=schema_monitor.filtrosgeneralesxempresa)
def filtrosvista1(db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):

    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, "INV_MON", "VER")
    data = repository_monitor.get_filtros_vista_inventario(db, contexto.id_emp)
    
    if not data:
        # Devolver lista vacia , si no hay data
        return []
        
    return data


@router.get("/inventario", response_model=schema_monitor.MonitorInventario)
def get_monitorcomprasrealizadas_data(
   # tipo_reporte: str,
    bodega: int,
    negocio : int,
    categoria: int,
    subcategoria : int,
    estado: int = 0,
    articulos: List[int] = Query([]),
    page: int = Query(0, ge=0),
    size: int = Query(10, ge=1),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)
):
    verificar_informe(db, contexto.usuario.id_usuario, contexto.id_emp, "REP_INVENTARIO.VER")
    return repository_monitor.get_monitorinventario_data(db, contexto.id_emp, bodega, negocio,categoria,subcategoria,page,size,articulos,estado)


@router.get("/kardex", response_model=List[schema_monitor.MovimientoStock])
def get_kardex(
    id_articulo: int,
    id_codbarra: int = 0,
    id_bodega: int = 0,
    fecha_inicial: Optional[date] = None,
    fecha_final: Optional[date] = None,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)
):
    verificar_informe(db, contexto.usuario.id_usuario, contexto.id_emp, "REP_INVENTARIO.KARDEX", "REP_VALORACION.KARDEX")
    return repository_monitor.get_kardex_articulo(db, contexto.id_emp, id_articulo, id_codbarra, id_bodega, fecha_inicial, fecha_final)


@router.get("/inventario/export")
def exportar_inventario(
    bodega: int,
    negocio: int,
    categoria: int,
    subcategoria: int,
    estado: int = 0,
    articulos: List[int] = Query([]),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)
):
    verificar_informe(db, contexto.usuario.id_usuario, contexto.id_emp, "REP_INVENTARIO.EXPORTAR")
    filas = repository_monitor.get_inventario_export_data(db, contexto.id_emp, bodega, negocio, categoria, subcategoria, articulos, estado)
    buffer = repository_monitor.generar_excel_inventario(filas)
    return Response(
        content=buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="inventario.xlsx"'}
    )


@router.get("/valoracion", response_model=schema_monitor.MonitorValoracion)
def get_valoracion(
    bodega: int,
    negocio: int,
    categoria: int,
    subcategoria: int,
    articulos: List[int] = Query([]),
    page: int = Query(0, ge=0),
    size: int = Query(10, ge=1),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)
):
    verificar_informe(db, contexto.usuario.id_usuario, contexto.id_emp, "REP_VALORACION.VER")
    return repository_monitor.get_valoracion_data(db, contexto.id_emp, bodega, negocio, categoria, subcategoria, page, size, articulos)


@router.get("/valoracion/export")
def exportar_valoracion(
    bodega: int,
    negocio: int,
    categoria: int,
    subcategoria: int,
    articulos: List[int] = Query([]),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)
):
    verificar_informe(db, contexto.usuario.id_usuario, contexto.id_emp, "REP_VALORACION.EXPORTAR")
    filas = repository_monitor.get_valoracion_export_data(db, contexto.id_emp, bodega, negocio, categoria, subcategoria, articulos)
    buffer = repository_monitor.generar_excel_valoracion(filas)
    return Response(
        content=buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="valoracion.xlsx"'}
    )


@router.get("/stockminimo", response_model=schema_monitor.MonitorStockMinimo)
def get_stockminimo(
    bodega: int,
    negocio: int,
    categoria: int,
    subcategoria: int,
    articulos: List[int] = Query([]),
    page: int = Query(0, ge=0),
    size: int = Query(10, ge=1),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)
):
    verificar_informe(db, contexto.usuario.id_usuario, contexto.id_emp, "REP_STOCK_MINIMO.VER")
    return repository_monitor.get_stockminimo_data(db, contexto.id_emp, bodega, negocio, categoria, subcategoria, page, size, articulos)


@router.get("/stockminimo/export")
def exportar_stockminimo(
    bodega: int,
    negocio: int,
    categoria: int,
    subcategoria: int,
    articulos: List[int] = Query([]),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)
):
    verificar_informe(db, contexto.usuario.id_usuario, contexto.id_emp, "REP_STOCK_MINIMO.EXPORTAR")
    filas = repository_monitor.get_stockminimo_export_data(db, contexto.id_emp, bodega, negocio, categoria, subcategoria, articulos)
    buffer = repository_monitor.generar_excel_stockminimo(filas)
    return Response(
        content=buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="stock_minimo.xlsx"'}
    )


@router.get("/vencimientos", response_model=schema_monitor.MonitorVencimientos)
def get_vencimientos(
    bodega: int,
    negocio: int,
    categoria: int,
    subcategoria: int,
    articulos: List[int] = Query([]),
    page: int = Query(0, ge=0),
    size: int = Query(10, ge=1),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)
):
    verificar_informe(db, contexto.usuario.id_usuario, contexto.id_emp, "REP_VENCIMIENTOS.VER")
    return repository_monitor.get_vencimientos_data(db, contexto.id_emp, bodega, negocio, categoria, subcategoria, page, size, articulos)


@router.get("/vencimientos/export")
def exportar_vencimientos(
    bodega: int,
    negocio: int,
    categoria: int,
    subcategoria: int,
    articulos: List[int] = Query([]),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)
):
    verificar_informe(db, contexto.usuario.id_usuario, contexto.id_emp, "REP_VENCIMIENTOS.EXPORTAR")
    filas = repository_monitor.get_vencimientos_export_data(db, contexto.id_emp, bodega, negocio, categoria, subcategoria, articulos)
    buffer = repository_monitor.generar_excel_vencimientos(filas)
    return Response(
        content=buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="vencimientos.xlsx"'}
    )
