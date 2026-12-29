from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import String, cast, desc, false, func, or_, text
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session , joinedload

from app.core.Facturaelectronica import repository_facturacionelectronica
from app.core.Facturaelectronica.constructor_documento import DOCUMENTO_CREDITO
from app.core.Facturaelectronica.model_facturacionelectronica import FacturaElectronica
from app.core.numeradores import repository_numerador
from app.exceptions import TransaccionValidationError
from app.modules.comercial.clientes import model_cliente
from app.modules.comercial.documentos import repository_docum
from app.modules.comercial.mediopago import model_medio
from app.modules.comercial.turnos import model_turno, repository_turno
from app.modules.stock.articulos import repository_articulos
from . import models_ventas, schema_ventas


#Paginacion
def get_turno_abierto_usuario(db: Session, usuario: str, id_emp: int):
    """Turno abierto del usuario en la empresa activa (como maximo hay uno), con su caja; None si no tiene."""
    return db.query(model_turno.TAbrirTurno).options(joinedload(model_turno.TAbrirTurno.caja)).filter(
        model_turno.TAbrirTurno.status == True,
        model_turno.TAbrirTurno.id_emp == id_emp,
        model_turno.TAbrirTurno.usuario == usuario).first()


def get_ventas_paginated(db: Session, page: int, size: int, idempresa: int, usuario: str, texto: str = None, vista: str = None):
    query = db.query(models_ventas.Factura).filter(models_ventas.Factura.id_emp == idempresa)

    # venta-directa y venta-pos comparten tabla (t_facturas) pero son pantallas
    # distintas - se distinguen por el campo 'vista' ('VentaDirect'/'VentaPOS').
    turno = None
    if vista == "VentaDirect":
        query = query.filter(models_ventas.Factura.vista == vista)
    else:
        # Listado POS: cada usuario (sin excepciones) ve SOLO las facturas de su turno abierto; sin turno
        # no ve ninguna. Sin "vista" se trata igual, para que omitir el parametro no salte la regla.
        # El historico completo se consulta en los reportes de ventas.
        turno = get_turno_abierto_usuario(db, usuario, idempresa)
        query = query.filter(
            models_ventas.Factura.vista == "VentaPOS",
            models_ventas.Factura.id_turno == turno.id if turno else false())

    # Filtro de busqueda por nro. de documento o nombre del cliente
    if texto:
        patron = f"%{texto}%"
        query = query\
            .join(models_ventas.Factura.cliente)\
            .filter(
                or_(
                    cast(models_ventas.Factura.nro_docum, String).ilike(patron),
                    model_cliente.Cliente.nom_cliente.ilike(patron)
                )
            )

    total_records = query.count()

    offset = page * size
    items = query\
        .options(
            joinedload(models_ventas.Factura.cliente),
            joinedload(models_ventas.Factura.bodega))\
        .order_by(desc(models_ventas.Factura.fecha_mod))\
        .offset(offset)\
        .limit(size)\
        .all()

    total_pages = (total_records + size - 1) // size

    return {
        "content": items,
        "totalElements": total_records,
        "totalPages": total_pages,
        "number": page,
        "size": size,
        # Turno al que se limito el listado POS (None en venta directa o si el usuario no tiene turno)
        "turnoAbierto": {"idTurno": turno.id, "nomCaja": turno.caja.nom_caja, "fecDoc": turno.fec_doc,
                         "enCierre": turno.imp_arqueo is not None} if turno else None
    }

# Obtener una venta por ID
def get_venta_by_id(db: Session, id_trans: int, id_emp: int):
    venta = db.query(models_ventas.Factura).filter(
        models_ventas.Factura.id_trans == id_trans,
        models_ventas.Factura.id_emp == id_emp
    ).options(
        joinedload(models_ventas.Factura.cliente),
        joinedload(models_ventas.Factura.bodega),
        joinedload(models_ventas.Factura.detalles),
        joinedload(models_ventas.Factura.detalles_pago).joinedload(models_ventas.FacturaMedioPago.mediopago)
    ).first()
    if venta is not None and venta.detalles:
        # maneja_inventario = false marca las lineas de servicio: el formulario no les pide ni valida stock
        servicios = {r[0] for r in db.execute(text("""
            SELECT a.id_articulo FROM m_articulos a JOIN m_tiposervicio t ON t.id = a.id_tiposervicio
            WHERE a.id_articulo = ANY(:ids) AND NOT t.maneja_inventario"""),
            {"ids": [d.id_articulo for d in venta.detalles]})}
        for d in venta.detalles:
            d.maneja_inventario = d.id_articulo not in servicios
    return venta

def _es_venta_a_credito(documento: str, vista: str) -> bool:
    """Venta a credito de factura directa o de servicio. El POS no cambia: sigue cobrando en su turno."""
    return documento == DOCUMENTO_CREDITO and vista != "VentaPOS"


def _ajustar_pago(db: Session, obj: schema_ventas.ventaCreate, documento: str, vista: str) -> None:
    """A credito no hay dinero: se ignora lo que mande el cliente (medios, turno, caja, recibido y vuelto) y queda
    una sola linea con el medio «Credito» de la empresa (la factura electronica exige un medio de pago). La deuda
    la anota sp_comercial_ventapos. De contado, el medio «Credito» no se puede usar."""
    id_credito = db.query(model_medio.MedioPago.id).filter(
        model_medio.MedioPago.id_emp == obj.id_emp, model_medio.MedioPago.es_credito.is_(True)).scalar()

    if not _es_venta_a_credito(documento, vista):
        if any(d.id_mediopago == id_credito for d in obj.detalles_pago):
            raise HTTPException(status_code=400, detail="El medio de pago «Crédito» solo aplica a las ventas a crédito.")
        return

    if id_credito is None:
        raise HTTPException(status_code=400, detail="La empresa no tiene el medio de pago «Crédito». Avisa al administrador.")
    obj.id_turno = None
    obj.id_caja = None
    obj.imp_ingreso = Decimal("0")
    obj.imp_vuelto = Decimal("0")
    obj.detalles_pago = [schema_ventas.DetallePago(idMediopago=id_credito, importe=obj.imp_total)]


def _validar_detalles_pago(obj: schema_ventas.ventaCreate):
    """La suma de las lineas de pago (uno o varios medios) debe cuadrar
    exactamente con el total de la venta - sin esto se podria grabar una
    venta cuyo dinero registrado no coincide con lo realmente cobrado."""
    if not obj.detalles_pago:
        raise HTTPException(status_code=400, detail="Debe indicar al menos un medio de pago.")
    suma = sum((d.importe for d in obj.detalles_pago), Decimal("0"))
    if abs(suma - obj.imp_total) > Decimal("0.01"):
        raise HTTPException(
            status_code=400,
            detail=f"La suma de los medios de pago (${suma}) no coincide con el total de la venta (${obj.imp_total})."
        )
    # Las lineas son NETAS: si el cliente entrego de mas y hubo vuelto (p. ej. total 40, da 50
    # en efectivo + 10 por transferencia, vuelto 20 -> lineas 30 + 10), lo recibido menos el
    # vuelto debe dar el total. El vuelto solo existe cuando hay efectivo de por medio.
    if obj.imp_vuelto > Decimal("0") and abs(obj.imp_ingreso - obj.imp_vuelto - obj.imp_total) > Decimal("0.01"):
        raise HTTPException(
            status_code=400,
            detail=f"Lo recibido (${obj.imp_ingreso}) menos el vuelto (${obj.imp_vuelto}) no coincide con el total de la venta (${obj.imp_total})."
        )

def _validar_articulos_activos(db: Session, obj: schema_ventas.ventaCreate, id_trans: int | None = None) -> None:
    """No se vende un articulo marcado inactivo (m_articulos.activo_comercial = false, "Activo" en el maestro).
    La busqueda de venta ya no lo ofrece; esto no se puede saltar llamando la API. Al editar una venta
    (id_trans) se aceptan los articulos que ya estaban en ella, aunque hoy esten inactivos: no se bloquea
    corregir una venta antigua."""
    articulos = {d.id_articulo for d in obj.detalles}
    if id_trans is not None:
        articulos -= {r[0] for r in db.execute(
            text("SELECT id_articulo FROM td_facturas WHERE id_trans = :t"), {"t": id_trans})}
    if not articulos:
        return
    inactivos = [r.cod_articulo for r in db.execute(
        text("SELECT cod_articulo FROM m_articulos WHERE id_articulo = ANY(:ids) AND id_emp = :id_emp AND NOT activo_comercial ORDER BY cod_articulo"),
        {"ids": list(articulos), "id_emp": obj.id_emp}).all()]
    if inactivos:
        raise HTTPException(
            status_code=400,
            detail=f"El articulo {', '.join(inactivos)} esta inactivo y no se puede vender. Quitalo de la venta o activalo en el maestro.")


def _validar_lotes_venta(db: Session, obj: schema_ventas.ventaCreate, id_trans: int | None = None) -> None:
    """El control de stock general es por articulo/bodega, no por lote: sin esto se podia vender
    11 de un lote que tiene 10 (el articulo si alcanzaba) o vender un lote vencido. Se valida
    aca, con candado sobre el saldo del lote, para que no se pueda saltar llamando la API.
    id_trans: venta que se esta editando (sus unidades ya descargadas cuentan como disponibles)."""
    lineas = [d for d in obj.detalles if d.cantidad and d.cantidad > 0]
    if not lineas:
        return

    articulos = {d.id_articulo for d in lineas}
    maneja = {r.id_articulo: (r.maneja_lote, r.nom_articulo) for r in db.execute(
        text("SELECT id_articulo, maneja_lote, nom_articulo FROM m_articulos WHERE id_articulo = ANY(:ids) AND id_emp = :id_emp"),
        {"ids": list(articulos), "id_emp": obj.id_emp}).all()}

    pedido: dict[int, int] = {}      # id_lote -> cantidad total pedida (varias lineas pueden compartir lote)
    articulo_de_lote: dict[int, int] = {}
    for d in lineas:
        manejaLote, nombre = maneja.get(d.id_articulo, (False, str(d.id_articulo)))
        if d.id_lote and d.id_lote > 0:
            pedido[d.id_lote] = pedido.get(d.id_lote, 0) + d.cantidad
            articulo_de_lote[d.id_lote] = d.id_articulo
        elif manejaLote:
            raise HTTPException(status_code=400, detail=f"El artículo {nombre} maneja lote: selecciona el lote.")

    if not pedido:
        return

    lotes = {r.id: r for r in db.execute(
        text("SELECT id, id_articulo, codigo_lote, fec_vencimiento FROM m_lotes WHERE id = ANY(:ids)"),
        {"ids": list(pedido.keys())}).all()}
    fec_venta = obj.fec_doc.date() if hasattr(obj.fec_doc, "date") else obj.fec_doc

    for id_lote in pedido:
        lote = lotes.get(id_lote)
        if lote is None or lote.id_articulo != articulo_de_lote[id_lote]:
            raise HTTPException(status_code=400, detail="El lote seleccionado no corresponde al artículo.")
        if lote.fec_vencimiento < fec_venta:
            raise HTTPException(
                status_code=400,
                detail=f"El lote {lote.codigo_lote} está vencido ({lote.fec_vencimiento:%d/%m/%Y}) y no se puede vender.")

    saldos = repository_articulos.stock_por_lote(
        db, obj.id_emp, obj.id_bodega, obj.id_estado, list(pedido.keys()), id_trans, bloquear=True)
    for id_lote, cantidad in pedido.items():
        disponible = saldos.get(id_lote, 0)
        if cantidad > disponible:
            raise HTTPException(
                status_code=400,
                detail=f"El lote {lotes[id_lote].codigo_lote} solo tiene {disponible} unidades disponibles en la bodega "
                       f"(pediste {cantidad}). Agrega otra línea con otro lote.")


def _validar_turno_pos(db: Session, id_emp: int, usuario: str, ids_turno: list, id_turno_nuevo: int | None) -> None:
    if not id_turno_nuevo:
        raise HTTPException(status_code=400, detail="La factura POS necesita un turno abierto.")
    repository_turno.validar_operacion_turno(db, id_emp, usuario, ids_turno)


def _misma_venta(existente: models_ventas.Factura, obj: schema_ventas.ventaCreate) -> None:
    """El codigo ya pertenece a una venta: solo es un reenvio si es la MISMA venta. Si el
    contenido cambio (p. ej. el formulario no se reinicio tras guardar y se armo otra
    venta) se avisa en vez de devolver en silencio la anterior."""
    if existente.id_cliente != obj.id_cliente or existente.imp_total != obj.imp_total:
        raise HTTPException(
            status_code=409,
            detail=f"El código único ya fue usado por la factura {existente.serie_docum or ''}{existente.nro_docum or '(número pendiente)'} "
                   f"con otro contenido. Recarga la pantalla para registrar una venta nueva.")


#Crear venta. Devuelve (venta, repetida): repetida=True si el codigo unico ya tenia una venta
#(doble clic, reenvio tras perder la respuesta) y entonces NO se crea nada nuevo.
# usuario_pos: usuario del token cuando es una factura POS (aplica el control de turno); None en venta directa.
def create_venta(db: Session, obj: schema_ventas.ventaCreate, usuario_pos: str | None = None) :
    _ajustar_pago(db, obj, obj.documento, obj.vista)
    _validar_detalles_pago(obj)
    try:
        # Idempotencia: el codigo lo emitio el servidor al abrir la pantalla. El candado
        # serializa dos envios simultaneos del mismo codigo; el segundo ya ve la venta del primero.
        repository_numerador.validar_y_bloquear_codigo_unico(db, obj.id_emp, obj.codigo_unico)
        existente = db.query(models_ventas.Factura).filter(
            models_ventas.Factura.id_emp == obj.id_emp,
            models_ventas.Factura.codigo_unico == obj.codigo_unico).first()
        if existente is not None:
            _misma_venta(existente, obj)
            db.rollback()  # no hay nada que guardar: libera el candado de inmediato
            return existente, True

        # Despues de la idempotencia: reenviar una venta ya guardada la sigue devolviendo.
        if usuario_pos is not None:
            _validar_turno_pos(db, obj.id_emp, usuario_pos, [obj.id_turno], obj.id_turno)

        _validar_articulos_activos(db, obj)
        _validar_lotes_venta(db, obj)

        # Convertimos la lista de objetos LogEntry a una lista de diccionarios
        logs_dict = [log.model_dump() for log in obj.logs]
        # El numero sale de la resolucion del documento DENTRO de esta transaccion
        # (sin commit intermedio): si algo falla mas abajo el rollback devuelve el
        # consecutivo y no queda hueco en la numeracion.
        docum, serie_docum, nro_docum, id_resolucion = repository_docum.tomar_numero_documento(
            db, obj.id_emp, obj.id_sucursal_emp, obj.documento, "Factura")
        # 1. Crear el objeto principal
        bd_venta = models_ventas.Factura(
            id_emp=obj.id_emp,
            id_cliente=obj.id_cliente,
            id_sucursal_cliente=1,
            id_sucursal_emp=obj.id_sucursal_emp,
            id_bodega =obj.id_bodega,

            fec_doc =obj.fec_doc,
            documento=docum.documento,
            nro_docum=nro_docum,
            serie_docum=serie_docum,
            id_resolucion=id_resolucion,
            codigo_unico=obj.codigo_unico,

            documento_ref="",            
            nro_ref=0,            
            serie_ref="",              
            documento_remito="",            
            nro_remito=0,            
            serie_remito="", 
            id_turno=obj.id_turno,
            id_caja=obj.id_caja,
            id_lista=obj.id_lista,

            observacion = obj.observacion,
            imp_ingreso = obj.imp_ingreso,
            imp_vuelto = obj.imp_vuelto,
            fec_venc=obj.fec_venc,
            id_moneda=1,       
            id_estado =obj.id_estado,
            vista = obj.vista,
            signo=1,

            imp_neto =obj.imp_neto,
            tipo_dcto = obj.tipo_dcto,
            porc_dcto= obj.porc_dcto,
            imp_descuento =obj.imp_descuento,
            imp_total =obj.imp_total,
            
            impuesto1 = obj.impuesto1,
            valor_impuesto1 = obj.valor_impuesto1,
            impuesto2 = obj.impuesto2,
            valor_impuesto2 = obj.valor_impuesto2,
            impuesto3 = obj.impuesto3,
            valor_impuesto3 = obj.valor_impuesto3,
            
            logs=logs_dict,
            fecha_mod=obj.fecha_mod
        )
        db.add(bd_venta)
        db.flush() 

         # Insertar Detalles
        _procesar_detalles(db, bd_venta.id_trans,bd_venta.id_emp, obj)
        _procesar_detalles_pago(db, bd_venta.id_trans, bd_venta.id_emp, obj)
        db.flush() # Envio a base de datos

        usuario_mod = logs_dict[-1].get('usuario_mod') if logs_dict else None
        db.execute(
                text("CALL public.sp_comercial_ventapos(:operacion,:parm_trans,:usuario)"),
                {"operacion": "N", "parm_trans": bd_venta.id_trans, "usuario": usuario_mod}
            )

        #Control de transaccion
        db.execute(
                text("CALL public.sp_general_control_transacciones(:parm_trans)"), 
                {"parm_trans": bd_venta.id_trans}
            )     

        
        # Facturacion electronica: si la empresa la tiene activa, la factura entra a la cola de envio como
        # ULTIMO paso de la transaccion (si algo fallo antes, el rollback no deja fila). No envia nada aqui.
        repository_facturacionelectronica.encolar_factura(db, obj.id_emp, bd_venta.id_trans, obj.codigo_unico)

        db.commit()
        db.refresh(bd_venta)
        return bd_venta, False

    except HTTPException:
        # Resolucion vencida/agotada/inactiva o documento invalido: se devuelve el contador.
        db.rollback()
        raise
    except (IntegrityError, DataError):
        # No se envuelve: se deja que el manejador global responda con el mensaje
        # amigable especifico (mismo motivo que en repository_compras.create_compra).
        db.rollback()
        raise
    except Exception as e:
        # Errores de negocio lanzados por los SPs (ej. sp_general_control_stock),
        # no violaciones de integridad - esas ya se filtraron arriba.
        db.rollback() # ¡Fundamental! Deshace todo si algo falla
        raise TransaccionValidationError(str(e.orig))


# Actualizar venta (misma limitacion conocida que update_compra: no revierte el
# impacto en stock/costos de la version anterior antes de volver a llamar al SP,
# ver project_data_comercial_module / project_data_crud_template).
def update_venta(db: Session, id_trans: int, id_emp: int, obj: schema_ventas.ventaCreate, usuario: str):
    try:
        bd_venta = db.query(models_ventas.Factura).filter(
            models_ventas.Factura.id_trans == id_trans,
            models_ventas.Factura.id_emp == id_emp
        ).first()
        if not bd_venta:
            raise HTTPException(status_code=404, detail="Venta no encontrada")

        # El documento no cambia al editar: el guardado decide si la venta es a credito
        _ajustar_pago(db, obj, bd_venta.documento, bd_venta.vista)
        _validar_detalles_pago(obj)

        # La vista guardada (no la que mande el cliente) decide: en POS se validan el turno actual y el nuevo.
        if bd_venta.vista == "VentaPOS":
            _validar_turno_pos(db, id_emp, usuario, [bd_venta.id_turno, obj.id_turno], obj.id_turno)

        # Si la factura ya se envio (o se esta enviando) como factura electronica no se puede editar: la
        # correccion es una nota credito. El bloqueo de la fila evita que el envio la tome a mitad de la edicion.
        cola = db.query(FacturaElectronica).filter(
            FacturaElectronica.id_emp == id_emp, FacturaElectronica.id_trans == id_trans).with_for_update().first()
        motivo = repository_facturacionelectronica.motivo_no_editable(cola.estado, cola.codigo_error) if cola is not None else None
        if motivo:
            raise HTTPException(status_code=400, detail=motivo)

        _validar_articulos_activos(db, obj, id_trans)
        _validar_lotes_venta(db, obj, id_trans)

        bd_venta.id_cliente = obj.id_cliente
        bd_venta.id_sucursal_emp = obj.id_sucursal_emp
        bd_venta.id_bodega = obj.id_bodega
        bd_venta.fec_doc = obj.fec_doc
        bd_venta.fec_venc = obj.fec_venc
        bd_venta.id_turno = obj.id_turno
        bd_venta.id_caja = obj.id_caja
        bd_venta.id_lista = obj.id_lista
        bd_venta.observacion = obj.observacion
        bd_venta.imp_ingreso = obj.imp_ingreso
        bd_venta.imp_vuelto = obj.imp_vuelto
        bd_venta.id_estado = obj.id_estado
        bd_venta.imp_neto = obj.imp_neto
        bd_venta.tipo_dcto = obj.tipo_dcto
        bd_venta.porc_dcto = obj.porc_dcto
        bd_venta.imp_descuento = obj.imp_descuento
        bd_venta.imp_total = obj.imp_total
        bd_venta.impuesto1 = obj.impuesto1
        bd_venta.valor_impuesto1 = obj.valor_impuesto1
        bd_venta.impuesto2 = obj.impuesto2
        bd_venta.valor_impuesto2 = obj.valor_impuesto2
        bd_venta.impuesto3 = obj.impuesto3
        bd_venta.valor_impuesto3 = obj.valor_impuesto3

        bd_venta.logs = [log.model_dump() for log in obj.logs]
        bd_venta.fecha_mod = obj.fecha_mod

        # Borrar e reinsertar detalle (mismo patron que update_compra)
        db.query(models_ventas.FacturaDetalle).filter(
            models_ventas.FacturaDetalle.id_trans == id_trans,
            models_ventas.FacturaDetalle.id_emp == id_emp
        ).delete()
        db.flush()

        _procesar_detalles(db, id_trans, id_emp, obj)

        # Borrar e reinsertar lineas de pago (mismo patron)
        db.query(models_ventas.FacturaMedioPago).filter(
            models_ventas.FacturaMedioPago.id_trans == id_trans,
            models_ventas.FacturaMedioPago.id_emp == id_emp
        ).delete()
        db.flush()
        _procesar_detalles_pago(db, id_trans, id_emp, obj)
        db.flush()

        usuario_mod = bd_venta.logs[-1].get('usuario_mod') if bd_venta.logs else None
        db.execute(
            text("CALL public.sp_comercial_ventapos(:operacion,:parm_trans,:usuario)"),
            {"operacion": "N", "parm_trans": id_trans, "usuario": usuario_mod}
        )
        db.execute(
            text("CALL public.sp_general_control_transacciones(:parm_trans)"),
            {"parm_trans": id_trans}
        )

        # Editada la factura, vuelve a la cola desde cero (con ERROR_DATOS o RECHAZADA era justo lo que se arreglaba)
        if cola is not None:
            cola.estado, cola.intentos, cola.codigo_error, cola.ultimo_error = "PENDIENTE", 0, None, None
            cola.proximo_intento = func.now()
            repository_facturacionelectronica.registrar_evento(
                db, id_emp, id_trans, cola.id, "EDICION", estado="PENDIENTE", origen="VENTA",
                usuario=(obj.logs[-1].usuario_mod if obj.logs else None),
                mensaje="La venta se editó y la factura electrónica volvió a la cola.")

        db.commit()
        db.refresh(bd_venta)
        return bd_venta

    except HTTPException:
        raise
    except (IntegrityError, DataError):
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise TransaccionValidationError(str(e.orig))


def _procesar_detalles(db: Session, id_trans: int,id_emp: str, obj: schema_ventas.ventaCreate):
        """
        Método privado para procesar e insertar detalles de venta
        Reutilizado en Creación y Edición.
        """
        for i,det in enumerate(obj.detalles, start=1):
            de_detalles = models_ventas.FacturaDetalle(     
                id_emp = id_emp,       
                id_trans = id_trans,            
                linea=i, #Numerador de linea
                #campos
                id_articulo = det.id_articulo,
                id_codbarra  = det.id_codbarra,
                referencia = det.referencia,
                precio_unit = det.precio_unit,
                cantidad  = det.cantidad,
                id_lote = det.id_lote,
                tipo_vta = "V",
                stock = det.stock,
                porc_dcto = det.porc_dcto,
                imp_dcto = det.imp_dcto,
                impuesto1 = det.impuesto1,
                id_tasaimp1 = det.id_tasaimp1,
                valor_impuesto1 = det.valor_impuesto1,
                impuesto2 = det.impuesto2,
                id_tasaimp2 = det.id_tasaimp2,
                valor_impuesto2 = det.valor_impuesto2,
                impuesto3 = det.impuesto3,
                id_tasaimp3 = det.id_tasaimp3,
                valor_impuesto3 = det.valor_impuesto3,
                imp_neto=det.imp_neto,
                imp_total = det.imp_total
            )
            db.add(de_detalles)


def _procesar_detalles_pago(db: Session, id_trans: int, id_emp: str, obj: schema_ventas.ventaCreate):
    """Inserta las lineas de pago (uno o varios medios) - sp_comercial_ventapos
    lee de esta tabla en vez de un solo id_pago fijo en la cabecera."""
    for i, det in enumerate(obj.detalles_pago, start=1):
        db.add(models_ventas.FacturaMedioPago(
            id_emp=id_emp,
            id_trans=id_trans,
            linea=i,
            id_mediopago=det.id_mediopago,
            importe=det.importe
        ))


def validar_bodega_de_empresa(db: Session, id_bodega: int, id_emp: int) -> None:
    """404 si la bodega no pertenece a la empresa (bodega -> sucursal -> empresa)."""
    existe = db.execute(text("""
        SELECT 1 FROM m_bodegas b
        JOIN m_sucursales s ON s.id = b.id_sucursal
        WHERE b.id = :id_bodega AND s.id_emp = :id_emp
    """), {"id_bodega": id_bodega, "id_emp": id_emp}).first()
    if existe is None:
        raise HTTPException(status_code=404, detail="Bodega no encontrada")


def consultar_stock_precio_lote(db: Session, cadena: str, id_bodega: int, id_estado: int, id_lista: int):
    """Llama a ventas_obtener_stock_precio_masivo (mismo patron que
    compradirecta.consultar_stock_lote) para recalcular stock y precio de varios
    articulos en una sola consulta, usado cuando el usuario cambia bodega/estado/
    lista de precios con lineas ya cargadas en la grilla."""
    try:
        query = text("""
            SELECT idarticulo, idcodbarra, stock, precio, idimpuesto, porcentaje, maneja_inventario
            FROM public.ventas_obtener_stock_precio_masivo(:cadena, :bodega, :estado, :lista)
        """)

        result = db.execute(query, {
            "cadena": cadena,
            "bodega": id_bodega,
            "estado": id_estado,
            "lista": id_lista
        })

        return [
            {
                "idarticulo": row.idarticulo,
                "idcodbarra": row.idcodbarra,
                "stock": row.stock,
                "precio": float(row.precio),
                "idimpuesto": row.idimpuesto,
                "porcentaje": float(row.porcentaje),
                "maneja_inventario": row.maneja_inventario
            }
            for row in result
        ]

    except Exception as e:
        print(f"Error en consultar_stock_precio_lote: {str(e)}")
        return []


def get_datos_impresion(db: Session, id_emp: int, id_trans: int):
    """Venta lista para imprimir (ver schema_ventas.VentaImpresion): todo sale de la base, sin llamar al proveedor
    de facturacion electronica. None si la venta no existe en la empresa."""
    cab = db.execute(text("""
        SELECT f.id_trans, f.id_sucursal_emp AS id_sucursal, f.fec_doc, COALESCE(CASE WHEN f.logs::jsonb -> 0 ->> 'fecha_mod' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}' THEN (f.logs::jsonb -> 0 ->> 'fecha_mod')::timestamp END, f.fecha_mod, f.fec_doc::timestamp) AS fecha_hora, f.documento, f.serie_docum, f.nro_docum, f.fec_venc, f.observacion,
               f.imp_neto, f.imp_descuento, f.imp_total, f.imp_ingreso, f.imp_vuelto,
               cl.cod_tit AS cliente_identificacion, cl.nom_cliente AS cliente_nombre, td.cod_tipodoc AS cliente_tipo_documento,
               COALESCE(f.logs::jsonb -> 0 ->> 'usuario_mod', t.usuario) AS cajero, ca.nom_caja AS caja, d.clase_docum AS clase
        FROM t_facturas f
        JOIN m_clientes cl ON cl.id_cliente = f.id_cliente AND cl.id_emp = f.id_emp
        JOIN m_personas p ON p.id_persona = cl.id_persona AND p.id_emp = cl.id_emp
        JOIN m_tipodocumentos td ON td.id = p.id_tipodoc
        LEFT JOIN t_abrirturno t ON t.id = f.id_turno
        LEFT JOIN m_cajas ca ON ca.id = COALESCE(t.id_caja, f.id_caja)
        LEFT JOIN m_documventas d ON d.id_emp = f.id_emp AND d.id_sucursal_emp = f.id_sucursal_emp AND d.documento = f.documento
        WHERE f.id_emp = :id_emp AND f.id_trans = :id_trans
    """), {"id_emp": id_emp, "id_trans": id_trans}).mappings().first()
    if cab is None:
        return None

    lineas = db.execute(text("""
        SELECT a.cod_articulo AS codigo, COALESCE(NULLIF(d.referencia, ''), a.nom_articulo) AS descripcion, u.cod_unidad AS unidad,
               d.cantidad, d.precio_unit AS precio, d.porc_dcto, d.imp_dcto AS importe_dcto, d.imp_neto AS neto,
               d.valor_impuesto1, COALESCE(i.porc_tasa, 0) AS tarifa_iva,
               COALESCE(i.es_excluido, false) AS excluido, (COALESCE(i.es_exenta, 'N') IN ('S', 's', 'Y', 'true')) AS exento
        FROM td_facturas d
        JOIN m_articulos a ON a.id_articulo = d.id_articulo
        JOIN m_unidades u ON u.id = a.id_unidad
        LEFT JOIN m_impuesto i ON i.id = d.id_tasaimp1
        WHERE d.id_emp = :id_emp AND d.id_trans = :id_trans
        ORDER BY d.linea
    """), {"id_emp": id_emp, "id_trans": id_trans}).mappings().all()

    pagos = db.execute(text("""
        SELECT m.tipo AS medio, p.importe
        FROM td_facturas_mediopago p JOIN m_mediopagos m ON m.id = p.id_mediopago
        WHERE p.id_emp = :id_emp AND p.id_trans = :id_trans ORDER BY p.linea
    """), {"id_emp": id_emp, "id_trans": id_trans}).mappings().all()

    # IVA discriminado por tarifa (solo las > 0): base e impuesto de las lineas de esa tarifa
    por_tarifa: dict = {}
    for l in lineas:
        tarifa = Decimal(l["tarifa_iva"])
        if tarifa > 0:
            fila = por_tarifa.setdefault(tarifa, {"tarifa": tarifa, "base": Decimal(0), "impuesto": Decimal(0)})
            fila["base"] += Decimal(l["neto"])
            fila["impuesto"] += Decimal(l["valor_impuesto1"])

    return {
        "id_trans": cab["id_trans"], "id_sucursal": cab["id_sucursal"], "clase": cab["clase"], "documento": cab["documento"],
        "es_credito": cab["documento"] == "Credito",
        "numero": f"{cab['serie_docum'] or ''}{cab['nro_docum']}" if cab["nro_docum"] is not None else None,
        "fecha_hora": cab["fecha_hora"], "fecha_venc": cab["fec_venc"], "observacion": cab["observacion"],
        "cliente_nombre": cab["cliente_nombre"], "cliente_identificacion": cab["cliente_identificacion"],
        "cliente_tipo_documento": cab["cliente_tipo_documento"], "caja": cab["caja"], "cajero": cab["cajero"],
        "lineas": [dict(l) for l in lineas],
        "subtotal": cab["imp_neto"], "descuento": cab["imp_descuento"],
        "impuestos": list(por_tarifa.values()), "total": cab["imp_total"],
        "pagos": [dict(p) for p in pagos], "recibido": cab["imp_ingreso"], "vuelto": cab["imp_vuelto"],
    }
