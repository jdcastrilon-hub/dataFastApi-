from datetime import datetime, timedelta
from typing import Any, Dict, Optional

from fastapi import HTTPException
from sqlalchemy import func, text
from sqlalchemy.orm import Session, joinedload

from app.core.cifrado import cifrar_json, descifrar_json
from . import capacidades, model_facturacionelectronica as models, schema_facturacionelectronica as schemas

MAX_LOGS_AUDITORIA = 10


def _limitar_logs(logs: list) -> list:
    return logs[-MAX_LOGS_AUDITORIA:] if logs else logs


def get_proveedores(db: Session):
    return db.query(models.ProveedorFE).filter(models.ProveedorFE.activo.is_(True)).order_by(models.ProveedorFE.nombre).all()


def get_conf(db: Session, id_emp: int) -> Optional[models.FacturacionElectronicaConf]:
    return db.query(models.FacturacionElectronicaConf)\
        .options(joinedload(models.FacturacionElectronicaConf.proveedor))\
        .filter(models.FacturacionElectronicaConf.id_emp == id_emp)\
        .first()


# Una factura que quiza la DIAN ya acepto no se edita: ni la enviada/validada, ni la pendiente de confirmar
# (su envio pudo haberse perdido pero haber llegado). Lo que fallo y nunca se acepto (datos incompletos,
# rechazo, reintento transitorio) si se corrige editando la venta.
# Intentos automaticos por factura: pasado este numero el worker deja de tomarla y queda para revision manual
# (el boton «Reenviar» del monitor reinicia el contador). Reintentar sin limite gasta llamadas al proveedor y no arregla nada.
MAX_INTENTOS_AUTOMATICOS = 10
CODIGOS_PENDIENTE_DE_CONFIRMAR = ("INCIERTO", "EN_DIAN", "REQUIERE_REVISION")


def exigir_facturacion_activa(db: Session, id_emp: int) -> None:
    """Con el interruptor apagado la empresa no envia nada a la DIAN, tampoco reenvios de documentos
    que quedaron sin resolver (se conservan y se pueden enviar al volver a activarla)."""
    from fastapi import HTTPException

    conf = get_conf(db, id_emp)
    if conf is None or not conf.activo:
        raise HTTPException(
            status_code=400,
            detail="La facturación electrónica está desactivada en esta empresa: actívala para enviar facturas.")


def motivo_no_editable(estado: Optional[str], codigo_error: Optional[str]) -> Optional[str]:
    """None si la venta se puede editar; si no, el motivo en lenguaje del usuario."""
    if estado in ("ENVIANDO", "VALIDADA"):
        return ("La factura electrónica ya fue enviada (o se está enviando): no se puede editar. "
                "Corrígela con una nota crédito.")
    if estado == "PENDIENTE" and codigo_error in CODIGOS_PENDIENTE_DE_CONFIRMAR:
        return ("La factura electrónica está pendiente de confirmar con la DIAN y podría estar ya aceptada: "
                "no se puede editar hasta que se confirme su estado.")
    return None


def registrar_evento(db: Session, id_emp: int, id_trans: int, id_factura_e: int, tipo: str, *, estado: Optional[str] = None,
                     codigo: Optional[str] = None, mensaje: Optional[str] = None, origen: Optional[str] = None,
                     intento: Optional[int] = None, duracion_ms: Optional[int] = None, http_estado: Optional[int] = None,
                     usuario: Optional[str] = None, detalle: Optional[Dict[str, Any]] = None) -> None:
    """Agrega un hecho a la historia de la factura electronica. NO hace commit: va en la misma transaccion que el cambio
    de estado que describe, de modo que o quedan los dos o ninguno."""
    db.add(models.FacturaElectronicaEvento(
        id_emp=id_emp, id_trans=id_trans, id_factura_e=id_factura_e, tipo=tipo, estado=estado, codigo_error=codigo,
        mensaje=(mensaje or None) and mensaje[:2000], origen=origen, intento=intento, duracion_ms=duracion_ms,
        http_estado=http_estado, usuario=(usuario or None) and usuario[:50], detalle=detalle))


def get_cola(db: Session, id_emp: int, id_trans: int) -> Optional[models.FacturaElectronica]:
    return db.query(models.FacturaElectronica).filter(
        models.FacturaElectronica.id_emp == id_emp, models.FacturaElectronica.id_trans == id_trans).first()


def get_eventos(db: Session, id_emp: int, id_trans: int, limite: int = 500) -> List[models.FacturaElectronicaEvento]:
    return (db.query(models.FacturaElectronicaEvento)
            .filter(models.FacturaElectronicaEvento.id_emp == id_emp, models.FacturaElectronicaEvento.id_trans == id_trans)
            .order_by(models.FacturaElectronicaEvento.fecha, models.FacturaElectronicaEvento.id).limit(limite).all())


def proveedor_asigna_numero(db: Session, id_emp: int, clase: str) -> bool:
    """True si el documento de esta `clase` debe quedar con el numero fiscal pendiente porque lo asigna el
    proveedor al validar (ver capacidades.py): la empresa tiene la facturacion electronica activa con un
    proveedor que asigna numero Y esa clase se emite electronicamente. Hoy solo las facturas; las notas
    credito/debito siguen numerandose en Nekoor hasta que existan electronicas. En ese caso el documento
    se guarda con serie y numero pendientes y NO se toma el consecutivo de la resolucion."""
    if clase not in capacidades.CLASES_ELECTRONICAS:
        return False
    conf = get_conf(db, id_emp)
    return bool(conf and conf.activo and conf.proveedor.codigo in capacidades.PROVEEDORES_QUE_ASIGNAN_NUMERO)


def referencia_de(id_emp: int, id_trans: int, codigo_unico: Optional[int]) -> str:
    """`reference_code` del documento: `{id_emp}-{codigo_unico}`, la llave de idempotencia ante el
    proveedor (el mismo codigo que evita guardar la venta dos veces). Una venta historica, sin codigo
    unico, usa `{id_emp}-H{id_trans}`."""
    return f"{id_emp}-{codigo_unico}" if codigo_unico is not None else f"{id_emp}-H{id_trans}"


# El primer intento lo hace quien guarda la venta (POS o tarea en segundo plano): la fila nace con el
# proximo intento unos segundos adelante para que el worker no se le adelante.
RETRASO_PRIMER_INTENTO_SEG = 15


def encolar_factura(db: Session, id_emp: int, id_trans: int, codigo_unico: Optional[int]) -> Optional[models.FacturaElectronica]:
    """Inserta la fila PENDIENTE de la factura en la cola de envio. Debe llamarse DENTRO de la
    transaccion de la venta, despues de que sus procedimientos terminaron bien y justo antes del
    commit: si la venta hace rollback, no queda fila. No hace nada (devuelve None) si la empresa no
    tiene la facturacion electronica activa con un proveedor que asigna el numero fiscal (si el numero
    ya lo puso Nekoor, el proveedor lo renumeraria). No envia nada ni hace commit."""
    if not proveedor_asigna_numero(db, id_emp, "Factura"):
        return None
    conf = get_conf(db, id_emp)
    fila = models.FacturaElectronica(
        id_emp=id_emp, id_trans=id_trans, id_proveedor=conf.id_proveedor,
        reference_code=referencia_de(id_emp, id_trans, codigo_unico), estado="PENDIENTE",
        proximo_intento=func.now() + timedelta(seconds=RETRASO_PRIMER_INTENTO_SEG))
    db.add(fila)
    db.flush()
    registrar_evento(db, id_emp, id_trans, fila.id, "CREADA", estado="PENDIENTE", origen="VENTA",
                     mensaje="La venta se registró y la factura electrónica quedó en cola.")
    return fila


def get_credenciales(db: Session, id_emp: int) -> Optional[Dict[str, Any]]:
    """Credenciales descifradas de la empresa, SOLO para uso interno del adaptador del
    proveedor (nunca se devuelven por la API). None si no hay."""
    conf = get_conf(db, id_emp)
    if conf is None or not conf.credenciales:
        return None
    return descifrar_json(conf.credenciales)


def respuesta_conf(db: Session, id_emp: int) -> schemas.ConfFERespuesta:
    """Arma lo que ve el frontend. Sin configuracion guardada devuelve los valores
    por defecto (inactiva, sandbox, primer proveedor) en vez de un 404."""
    conf = get_conf(db, id_emp)
    if conf is None:
        proveedores = get_proveedores(db)
        primero = proveedores[0] if proveedores else None
        return schemas.ConfFERespuesta(
            idEmp=id_emp,
            idProveedor=primero.id if primero else None,
            proveedor=schemas.ProveedorFECombo.model_validate(primero) if primero else None)

    respuesta = schemas.ConfFERespuesta.model_validate(conf)
    respuesta.credenciales_configuradas = conf.credenciales_configuradas
    respuesta.pendientes_envio = db.query(models.FacturaElectronica).filter(
        models.FacturaElectronica.id_emp == id_emp, models.FacturaElectronica.estado != "VALIDADA").count()
    if conf.credenciales_configuradas:
        try:
            respuesta.usuario_credencial = descifrar_json(conf.credenciales).get("usuario")
        except RuntimeError:
            # La llave cambio: se informa que hay que volver a digitarlas, sin romper la pantalla.
            respuesta.credenciales_configuradas = False
    return respuesta


def upsert_conf(db: Session, id_emp: int, obj: schemas.ConfFEGuardar) -> models.FacturacionElectronicaConf:
    proveedor = db.query(models.ProveedorFE).filter(
        models.ProveedorFE.id == obj.id_proveedor, models.ProveedorFE.activo.is_(True)).first()
    if proveedor is None:
        raise HTTPException(status_code=400, detail="El proveedor de facturación electrónica seleccionado no es válido.")

    existente = get_conf(db, id_emp)
    cambia_proveedor = existente is not None and existente.id_proveedor != obj.id_proveedor

    # Las facturas sin resolver (por enviar, enviandose o con datos por corregir) pertenecen al proveedor
    # que se les asigno y a sus credenciales, que se borran al cambiarlo: primero hay que resolverlas.
    if cambia_proveedor:
        sin_resolver = db.query(models.FacturaElectronica).filter(
            models.FacturaElectronica.id_emp == id_emp,
            models.FacturaElectronica.estado.in_(("PENDIENTE", "ENVIANDO", "ERROR_DATOS"))).count()
        if sin_resolver:
            raise HTTPException(
                status_code=400,
                detail=f"No se puede cambiar de proveedor: hay {sin_resolver} factura(s) electrónica(s) sin resolver "
                       f"con el proveedor actual. Envíalas o corrígelas primero.")

    # Las credenciales (y los rangos enlazados) pertenecen a un proveedor: al cambiarlo hay que
    # volver a digitarlas. Se valida antes de tocar nada.
    quedan_credenciales = obj.credenciales is not None or (
        existente is not None and existente.credenciales_configuradas and not cambia_proveedor)
    if obj.activo and not quedan_credenciales:
        raise HTTPException(
            status_code=400,
            detail="Para activar la facturación electrónica digita las credenciales del proveedor.")

    if existente is None:
        existente = models.FacturacionElectronicaConf(id_emp=id_emp)
        db.add(existente)

    if cambia_proveedor:
        existente.credenciales = None
        db.execute(
            text("UPDATE m_resoluciones SET id_externo = NULL WHERE id_emp = :id_emp"), {"id_emp": id_emp})

    if obj.credenciales is not None:
        existente.credenciales = cifrar_json(obj.credenciales.model_dump())

    existente.id_proveedor = obj.id_proveedor
    existente.activo = obj.activo
    existente.ambiente = obj.ambiente
    existente.enviar_email = obj.enviar_email
    existente.timeout_pos_seg = obj.timeout_pos_seg
    existente.logs = _limitar_logs([log.model_dump() for log in obj.logs])
    existente.fecha_mod = obj.fecha_mod or datetime.utcnow()

    db.commit()
    db.refresh(existente)
    return existente


def reencolar(db: Session, id_emp: int, id_trans: int, usuario: Optional[str] = None) -> models.FacturaElectronica:
    """Pide un reintento de la factura electronica de una venta (boton «Reenviar» del monitor). La deja PENDIENTE para
    enviarse ya. No hace commit.

    - Se puede desde ERROR_DATOS, RECHAZADA o PENDIENTE (reintentar sin esperar el tiempo de espera). No desde ENVIANDO
      (ya esta saliendo) ni VALIDADA (ya esta aceptada: se corrige con una nota credito).
    - ERROR_DATOS y RECHAZADA empiezan de cero (el dato se corrigio en la venta o en un maestro). Una pendiente conserva
      su codigo: si era INCIERTO / EN_DIAN se CONSULTA al proveedor antes de reenviar (nunca duplica)."""
    from fastapi import HTTPException

    exigir_facturacion_activa(db, id_emp)
    fila = db.query(models.FacturaElectronica).filter(
        models.FacturaElectronica.id_emp == id_emp, models.FacturaElectronica.id_trans == id_trans
    ).with_for_update().first()
    if fila is None:
        raise HTTPException(status_code=404, detail="Esta venta no tiene factura electrónica.")
    if fila.estado == "VALIDADA":
        raise HTTPException(status_code=400, detail="La factura ya fue aceptada por la DIAN: no se reenvía. "
                                                    "Si hay un error, se corrige con una nota crédito.")
    if fila.estado == "ENVIANDO":
        raise HTTPException(status_code=400, detail="La factura se está enviando en este momento. Espera unos segundos.")
    estado_anterior, codigo_anterior = fila.estado, fila.codigo_error
    if fila.estado in ("ERROR_DATOS", "RECHAZADA"):
        fila.intentos, fila.codigo_error, fila.ultimo_error = 0, None, None
    fila.intentos = 0                      # un reenvio manual reinicia el tope de intentos automaticos
    fila.estado = "PENDIENTE"
    fila.proximo_intento = func.now()
    fila.fecha_mod = func.now()
    db.flush()
    registrar_evento(db, id_emp, id_trans, fila.id, "REENVIO", estado="PENDIENTE", codigo=fila.codigo_error, origen="MONITOR",
                     usuario=usuario, mensaje="Reenvío pedido desde el monitor.",
                     detalle={"estado_anterior": estado_anterior, "codigo_anterior": codigo_anterior})
    return fila
