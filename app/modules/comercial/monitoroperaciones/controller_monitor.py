from datetime import date

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session
from typing import List, Optional
from app.database import get_db
from . import repository_monitor, schema_monitor
from app.modules.core.usuarios import model_usuario
from app.core.auth import security
from app.modules.core.informes.repository_informe import verificar_informe
from app.core.auth.permisos import verificar_permiso

router = APIRouter(
    prefix="/comercial/monitoroperaciones",
    tags=["comercial - Monitor Operaciones"])


@router.get("/filtros", response_model=schema_monitor.filtrosgenerales)
def filtros(
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)
):
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, "VEN_MON", "VER")
    data = repository_monitor.get_filtros(db, contexto.id_emp)

    if not data:
        return []

    return data


@router.get("/ventasrealizadas", response_model=schema_monitor.MonitorVentasRealizadas)
def get_ventasrealizadas(
    fechainicial: date,
    fechafinal: date,
    id_sucursal: Optional[int] = 0,
    id_caja: Optional[int] = 0,
    tipos_documento: List[str] = Query([]),
    solo_con_descuento: bool = False,
    clientes: List[int] = Query([]),
    articulos: List[int] = Query([]),
    estado_dian: Optional[str] = Query(None, pattern="^(VALIDADA|PENDIENTE|ERROR_DATOS|RECHAZADA|SIN_FE|POR_ATENDER)?$"),
    page: int = Query(0, ge=0),
    size: int = Query(10, ge=1),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)
):
    verificar_informe(db, contexto.usuario.id_usuario, contexto.id_emp, "REP_VENTAS.VER")
    return repository_monitor.get_ventasrealizadas_data(
        db, contexto.id_emp, fechainicial, fechafinal, id_sucursal, id_caja, page, size,
        tipos_documento, solo_con_descuento, clientes, articulos, estado_dian
    )


@router.get("/ventasrealizadas/export")
def exportar_ventasrealizadas(
    fechainicial: date,
    fechafinal: date,
    id_sucursal: Optional[int] = 0,
    id_caja: Optional[int] = 0,
    tipos_documento: List[str] = Query([]),
    solo_con_descuento: bool = False,
    clientes: List[int] = Query([]),
    articulos: List[int] = Query([]),
    estado_dian: Optional[str] = Query(None, pattern="^(VALIDADA|PENDIENTE|ERROR_DATOS|RECHAZADA|SIN_FE|POR_ATENDER)?$"),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)
):
    verificar_informe(db, contexto.usuario.id_usuario, contexto.id_emp, "REP_VENTAS.EXPORTAR")
    filas = repository_monitor.get_ventasrealizadas_export_data(
        db, contexto.id_emp, fechainicial, fechafinal, id_sucursal or 0, id_caja or 0,
        tipos_documento, solo_con_descuento, clientes, articulos, estado_dian
    )
    buffer = repository_monitor.generar_excel_ventasrealizadas(filas)
    return Response(
        content=buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="ventas_realizadas.xlsx"'}
    )


# Reporte de turnos: tablero del dia (turnos de hoy + abiertos de dias anteriores), siempre de la
# empresa del token. No lleva fechas: el "hoy" lo decide el servidor (America/Bogota).
@router.get("/turnos", response_model=schema_monitor.MonitorTurnos)
def get_turnos(
    id_sucursal: Optional[int] = 0,
    turnos: List[int] = Query([]),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)
):
    verificar_informe(db, contexto.usuario.id_usuario, contexto.id_emp, "REP_TURNOS.VER")
    return repository_monitor.get_turnos_tablero(db, contexto.id_emp, id_sucursal or 0, turnos)


@router.get("/turnos/{id_turno}/facturas", response_model=schema_monitor.MonitorVentasRealizadas)
def get_facturas_turno(
    id_turno: int,
    page: int = Query(0, ge=0),
    size: int = Query(50, ge=1),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)
):
    verificar_informe(db, contexto.usuario.id_usuario, contexto.id_emp, "REP_TURNOS.VER_FACTURAS")
    return repository_monitor.get_facturas_turno(db, contexto.id_emp, id_turno, page, size)


@router.get("/precios", response_model=schema_monitor.MonitorPrecio)
def get_precios(
    lista: int,
    negocio: int,
    categoria: int,
    subcategoria: int,
    articulos: List[int] = Query([]),
    page: int = Query(0, ge=0),
    size: int = Query(10, ge=1),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)
):
    verificar_informe(db, contexto.usuario.id_usuario, contexto.id_emp, "REP_PRECIOS.VER")
    return repository_monitor.get_precios(db, contexto.id_emp, lista, negocio, categoria, subcategoria, page, size, articulos)


@router.get("/precios/export")
def exportar_precios(
    lista: int,
    negocio: int,
    categoria: int,
    subcategoria: int,
    articulos: List[int] = Query([]),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)
):
    verificar_informe(db, contexto.usuario.id_usuario, contexto.id_emp, "REP_PRECIOS.EXPORTAR")
    filas = repository_monitor.get_precios_export_data(db, contexto.id_emp, lista, negocio, categoria, subcategoria, articulos)
    buffer = repository_monitor.generar_excel_precios(filas)
    return Response(
        content=buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="precios.xlsx"'}
    )


@router.get("/precios/historial", response_model=List[schema_monitor.PrecioHistorialLinea])
def get_precios_historial(
    id_articulo: int,
    id_lista: int,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)
):
    verificar_informe(db, contexto.usuario.id_usuario, contexto.id_emp, "REP_PRECIOS.HISTORIAL", "REP_VALORACION.HISTORIAL_PRECIO")
    return repository_monitor.get_precio_historial(db, contexto.id_emp, id_articulo, id_lista)
