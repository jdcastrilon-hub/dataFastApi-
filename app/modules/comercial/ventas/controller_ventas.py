from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status,Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from typing import List
from app.database import get_db
from . import repositoty_ventas, schema_ventas
from app.core.Facturaelectronica import emision
from app.core.numeradores import repository_numerador
from app.modules.comercial.confcomercial import repository_confcomercial
from app.modules.core.usuarios import model_usuario
from app.core.auth import security

router = APIRouter(
    prefix="/comercial/ventas",
    tags=["Comercial - Facturacion"])

#Buscar venta por ID
@router.get("/search", response_model=schema_ventas.VentaBase)
def obtener_venta(id_trans: int, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Busca una venta específica x ID. Solo de la empresa activa (la del token)."""
    bd_venta = repositoty_ventas.get_venta_by_id(db, id_trans=id_trans, id_emp=contexto.id_emp)
    if bd_venta is None:
        raise HTTPException(status_code=404, detail="Venta no encontrada")
    # La pantalla decide con esto si abre la venta para editar o solo para verla (factura ya aceptada o por confirmar).
    bd_venta.factura_electronica = emision.resumen(db, bd_venta.id_emp, bd_venta.id_trans)
    return bd_venta

@router.get("/impresion/{id_trans}", response_model=schema_ventas.VentaImpresion)
def obtener_datos_impresion(
        id_trans: int,
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """La venta lista para imprimir (tirilla / carta) con el estado de su factura electronica. Solo lee de la
    base de datos: no llama al proveedor. La empresa sale del token."""
    datos = repositoty_ventas.get_datos_impresion(db, contexto.id_emp, id_trans)
    if datos is None:
        raise HTTPException(status_code=404, detail="Venta no encontrada")
    datos["factura_electronica"] = emision.resumen(db, contexto.id_emp, id_trans)
    return datos

@router.get("/stock-precio-masivo", response_model=List[schema_ventas.VentaActualizacionDatos])
def get_stock_precio_masivo(cadena: str, id_bodega: int, id_estado: int, id_lista: int = 0, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Recalcula stock y precio de varios articulos en una sola consulta - usado
    cuando cambia bodega/estado/lista de precios con lineas ya cargadas en la grilla.
    La bodega debe ser de la empresa activa."""
    repositoty_ventas.validar_bodega_de_empresa(db, id_bodega, contexto.id_emp)
    return repositoty_ventas.consultar_stock_precio_lote(db, cadena, id_bodega, id_estado, id_lista)


@router.get("/pagination", response_model=schema_ventas.PaginatedVentaResponse)
def list_ventas_paginacion(
    page: int = Query(0, ge=0),
    size: int = Query(10, ge=1),
    texto: str = Query(None),
    vista: str = Query(None),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    # La empresa y el usuario salen del token (el listado POS se limita al turno abierto de ese usuario).
    return repositoty_ventas.get_ventas_paginated(
        db, page, size, contexto.id_emp, contexto.usuario.usuario, texto, vista)

@router.get("/nuevo-codigo", response_model=schema_ventas.CodigoUnico)
def nuevo_codigo(
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Emite el codigo unico de la venta que el usuario esta por armar (contador global de la
    empresa). La pantalla lo pide al abrirse y despues de cada venta guardada, y lo envia al
    guardar: si el mismo codigo llega dos veces (doble clic, reenvio) se devuelve la venta ya
    creada en vez de duplicarla. No es el numero de factura y puede tener huecos."""
    return schema_ventas.CodigoUnico(codigoUnico=repository_numerador.siguiente_codigo_unico(db, contexto.id_emp))


@router.post("/save")
def create_venta_directa(bd_factura: schema_ventas.ventaCreate, tareas: BackgroundTasks, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Crea una nueva venta directa y retorna el objeto con su ID generado.
    La empresa sale del token y el numero (serie + consecutivo) lo toma create_venta
    de la resolucion del documento, dentro de la misma transaccion de la venta:
    lo que el cliente mande como serie/nroDocum/secuencia se ignora."""
    bd_factura.id_emp = contexto.id_emp

    # Descuento maximo del rol del usuario (m_confcomercial_dctoxrol), encabezado y lineas -
    # mismo control que /savepos.
    repository_confcomercial.validar_descuento_venta(
        db, contexto.usuario.id_usuario, contexto.id_emp,
        bd_factura.porc_dcto, [d.porc_dcto for d in bd_factura.detalles])
    repository_confcomercial.validar_precios_venta(db, contexto.usuario.id_usuario, contexto.id_emp, bd_factura)

    venta, repetida = repositoty_ventas.create_venta(
        db=db, obj=bd_factura,
        usuario_pos=contexto.usuario.usuario if bd_factura.vista == "VentaPOS" else None)
    # Se devuelve el numero real asignado, no el tentativo que vio el cajero (None si lo asigna el proveedor).
    bd_factura.id_trans = venta.id_trans
    bd_factura.nro_docum = venta.nro_docum
    bd_factura.serie_docum = venta.serie_docum
    fe = emision.resumen(db, contexto.id_emp, venta.id_trans)
    db.close()  # la venta ya esta guardada: no se retiene la conexion mientras se envia
    # Facturacion electronica: el primer intento corre DESPUES de responder (el worker es el respaldo)
    if fe is not None:
        tareas.add_task(emision.intentar_ahora, contexto.id_emp, bd_factura.id_trans, "directa")
    return {
            "status": "success",
            "message": "La factura ya estaba registrada" if repetida else "Factura creada exitosamente",
            "repetida": repetida,
            "facturaElectronica": fe,
            "data": bd_factura  # Omites el objeto completo para ahorrar recursos
    }

@router.put("/edit/{id_trans}")
def actualizar_venta(id_trans: int, bd_factura: schema_ventas.ventaCreate, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Editar una venta (ver nota en repositoty_ventas.update_venta sobre el alcance/limitacion conocida).
    Mismas reglas que al crear: la empresa sale del token y se respeta el descuento maximo del rol."""
    bd_factura.id_emp = contexto.id_emp
    repository_confcomercial.validar_descuento_venta(
        db, contexto.usuario.id_usuario, contexto.id_emp,
        bd_factura.porc_dcto, [d.porc_dcto for d in bd_factura.detalles])
    repository_confcomercial.validar_precios_venta(db, contexto.usuario.id_usuario, contexto.id_emp, bd_factura)
    repositoty_ventas.update_venta(db=db, id_trans=id_trans, id_emp=contexto.id_emp, obj=bd_factura,
                                   usuario=contexto.usuario.usuario)
    return {
        "status": "success",
        "message": "Venta editada exitosamente",
        "data": None
    }

@router.post("/savepos")
def create_venta_pos(bd_factura: schema_ventas.ventaCreate, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Crea una venta/factura actualizando serie y secuencia desde el documento."""

    # La empresa de la venta sale del token, no del payload (el cliente mandaba idEmp=1
    # fijo y el documento de otra empresa no se encontraba).
    bd_factura.id_emp = contexto.id_emp

    # Descuento maximo del rol del usuario (m_confcomercial_dctoxrol), encabezado y lineas.
    repository_confcomercial.validar_descuento_venta(
        db, contexto.usuario.id_usuario, contexto.id_emp,
        bd_factura.porc_dcto, [d.porc_dcto for d in bd_factura.detalles])
    repository_confcomercial.validar_precios_venta(db, contexto.usuario.id_usuario, contexto.id_emp, bd_factura)
    
    # El documento (y su resolucion) se resuelven y el numero se toma dentro de
    # create_venta, en la misma transaccion de la venta.
    venta, repetida = repositoty_ventas.create_venta(db=db, obj=bd_factura, usuario_pos=contexto.usuario.usuario)
    bd_factura.id_trans = venta.id_trans
    bd_factura.serie_docum = venta.serie_docum
    bd_factura.nro_docum = venta.nro_docum
    tiene_cola = emision.resumen(db, contexto.id_emp, venta.id_trans) is not None
    # create_venta termino con un refresh, que abrio una transaccion: se cierra la sesion ANTES de esperar al
    # proveedor para no llevarse una conexion del pool durante el intento (puede durar hasta timeout_pos_seg)
    db.close()

    # Facturacion electronica: intento inmediato para imprimir el ticket oficial si responde a tiempo; si no,
    # la factura queda pendiente y el ticket sale provisional (el worker la retoma). Nunca falla la venta.
    fe = emision.intentar_ahora(contexto.id_emp, bd_factura.id_trans, "pos") if tiene_cola else None
    if fe and fe.get("numero") is not None:
        bd_factura.serie_docum, bd_factura.nro_docum = fe["prefijo"], fe["numero"]

    return {
        "status": "success",
        "message": "La factura ya estaba registrada" if repetida else "Factura creada exitosamente",
        "repetida": repetida,
        "facturaElectronica": fe,
        "data": bd_factura  # Omites el objeto completo para ahorrar recursos
    }