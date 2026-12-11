"""Monitor de facturacion electronica del ADMINISTRADOR: auditoria de las facturas y su ciclo de vida con la DIAN
(lista, salud del sistema, detalle con lo enviado/recibido y la linea de tiempo, y acciones manuales). El monitor del
usuario (estado DIAN y «Reenviar» en Operaciones > Ventas realizadas) es otro y vive en monitoroperaciones."""
from datetime import date
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.auth import security
from app.core.auth.permisos import verificar_permiso
from app.database import get_db
from . import emision, proveedores, repository_facturacionelectronica as repo, repository_monitorfe, schema_monitorfe
from .proveedor_base import ErrorProveedor

# Codigo del formulario en md_menu (matriz de permisos): VER para consultar, EDITAR para las acciones
MENU_CODIGO = "VEN_FEMON"

router = APIRouter(
    prefix="/comercial/facturacionelectronica/monitor",
    tags=["Comercial - Monitor de facturacion electronica"])


@router.get("", response_model=schema_monitorfe.PaginaMonitorFE)
def listar(
        estado: Optional[str] = Query(None, pattern="^(VALIDADA|PENDIENTE|ERROR_DATOS|RECHAZADA|POR_ATENDER|REVISION|ATRASADAS)?$"),
        texto: Optional[str] = Query(None, max_length=80),
        desde: Optional[date] = None,
        hasta: Optional[date] = None,
        page: int = Query(0, ge=0),
        size: int = Query(20, ge=1, le=200),
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Facturas electronicas de la empresa, de la mas reciente a la mas antigua, con su estado y filtros."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "VER")
    return repository_monitorfe.get_pagina(db, contexto.id_emp, page, size, estado, texto, desde, hasta)


@router.get("/salud", response_model=schema_monitorfe.SaludFE)
def salud(
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Salud del sistema de facturacion electronica: worker, facturas por estado, atrasadas y estado de la cuenta.
    Solo lee de la base: no llama al proveedor (para eso esta «Probar conexion»)."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "VER")
    return repository_monitorfe.get_salud(db, contexto.id_emp)


@router.post("/probar-conexion", response_model=schema_monitorfe.ResultadoConexionFE)
def probar_conexion(
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Autentica con el proveedor y devuelve los rangos de numeracion y la cuota del paquete de documentos. SI llama al
    proveedor (por eso es una accion explicita y no parte de la salud)."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "EDITAR")
    adaptador, cx, _ = proveedores.conexion_de_empresa(db, contexto.id_emp)
    db.close()
    try:
        estado = adaptador.probar_conexion(cx)
    except ErrorProveedor as e:
        return schema_monitorfe.ResultadoConexionFE(autenticado=False, detalle=f"No se pudo consultar al proveedor: {e.detalle}")
    return schema_monitorfe.ResultadoConexionFE(
        autenticado=estado.autenticado, detalle=estado.detalle, suscripciones=estado.suscripciones,
        rangos=[schema_monitorfe.RangoConexion(
            idExterno=r.id_externo, prefijo=r.prefijo, desde=r.desde, hasta=r.hasta, actual=r.actual, resolucion=r.resolucion,
            vigenteHasta=r.vigente_hasta.isoformat() if r.vigente_hasta else None, vencido=r.vencido) for r in estado.rangos])


@router.get("/{id_trans}", response_model=schema_monitorfe.DetalleFE)
def detalle(
        id_trans: int,
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Una factura electronica completa: estado, datos fiscales, lo que se envio, lo que respondio el proveedor, los
    avisos de la DIAN y su linea de tiempo."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "VER")
    datos = repository_monitorfe.get_detalle(db, contexto.id_emp, id_trans)
    if datos is None:
        raise HTTPException(status_code=404, detail="Esta venta no tiene factura electrónica.")
    return datos


@router.post("/{id_trans}/reenviar")
def reenviar(
        id_trans: int,
        tareas: BackgroundTasks,
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Pide un reintento de la factura (mismas reglas que «Reenviar» del monitor de ventas, pero para el administrador:
    no exige el permiso de editar la venta)."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "EDITAR")
    repo.reencolar(db, contexto.id_emp, id_trans, contexto.usuario.usuario)
    db.commit()
    tareas.add_task(emision.intentar_ahora, contexto.id_emp, id_trans, "monitor")
    return {"status": "success", "message": "La factura se está reenviando.", "data": None}


@router.post("/{id_trans}/eliminar-en-proveedor")
def eliminar_en_proveedor(
        id_trans: int,
        tareas: BackgroundTasks,
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Resuelve el caso «el proveedor tiene una factura pendiente de enviar a la DIAN con esa referencia» (409): elimina
    en el proveedor la factura SIN validar y la reenvia. Nunca se hace sola. No se sabe si el proveedor reutiliza el
    consecutivo de una factura eliminada sin validar."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "EDITAR")
    repo.exigir_facturacion_activa(db, contexto.id_emp)
    fila = repo.get_cola(db, contexto.id_emp, id_trans)
    if fila is None:
        raise HTTPException(status_code=404, detail="Esta venta no tiene factura electrónica.")
    if fila.estado == "VALIDADA":
        raise HTTPException(status_code=400, detail="La factura ya fue aceptada por la DIAN: no se puede eliminar en el proveedor.")
    if fila.estado == "ENVIANDO":
        raise HTTPException(status_code=400, detail="La factura se está enviando en este momento. Espera unos segundos.")
    referencia = fila.reference_code
    adaptador, cx, _ = proveedores.conexion_de_empresa(db, contexto.id_emp)
    db.close()                      # no se retiene la conexion mientras se espera al proveedor
    try:
        eliminada = adaptador.eliminar_no_validada(cx, referencia)
    except ErrorProveedor as e:
        raise HTTPException(status_code=502, detail=f"No se pudo eliminar en el proveedor: {e.detalle}")
    repo.registrar_evento(
        db, contexto.id_emp, id_trans, fila.id, "ELIMINACION", estado=fila.estado, codigo=fila.codigo_error, origen="MONITOR",
        usuario=contexto.usuario.usuario, detalle={"eliminada_en_proveedor": bool(eliminada)},
        mensaje=("Se eliminó la factura sin validar en el proveedor." if eliminada
                 else "El proveedor no tenía una factura sin validar con esa referencia."))
    repo.reencolar(db, contexto.id_emp, id_trans, contexto.usuario.usuario)
    db.commit()
    tareas.add_task(emision.intentar_ahora, contexto.id_emp, id_trans, "monitor")
    return {"status": "success", "data": {"eliminada": bool(eliminada)},
            "message": "Se eliminó en el proveedor y se está reenviando." if eliminada
            else "El proveedor no tenía esa factura sin validar; se está reenviando."}
