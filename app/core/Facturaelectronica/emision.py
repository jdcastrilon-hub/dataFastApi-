"""Orquestador del envio de facturas electronicas.

Un envio son TRES transacciones cortas y la espera al proveedor ocurre entre la segunda y la tercera,
SIN sesion ni conexion de BD retenida (si no, cada POS esperando a la DIAN se llevaria una conexion del pool):

  1. reclamar  : la fila PENDIENTE pasa a ENVIANDO (FOR UPDATE SKIP LOCKED) y se hace commit.
  2. enviar    : se arma el documento, se llama al proveedor. Sin conexion retenida.
  3. guardar   : con una sesion nueva se escribe el resultado.

Quienes envian (los tres usan estas mismas funciones):
  - `intentar_ahora`: el POS (con la espera maxima de su configuracion) y la venta directa (en segundo plano).
  - `ejecutar_ciclo`: el worker, que reintenta lo pendiente y recupera lo que quedo atascado.

La politica de errores esta aqui; el adaptador solo los clasifica (proveedor_base).
"""
import logging
import time
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy import func, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import SessionLocal
from . import constructor_documento, proveedores, repository_facturacionelectronica as repo
from .model_facturacionelectronica import FacturaElectronica, FacturacionElectronicaConf
from .proveedor_base import (
    ErrorConflicto, ErrorCredenciales, ErrorDatos, ErrorPaquete, ErrorProveedor, ErrorTransitorio,
    ResultadoEmision)

log = logging.getLogger("facturaelectronica.emision")

# --- Politica de tiempos (segundos)
ESPERA_BASE_SEG = 30                    # reintento transitorio: 30 s, 60 s, 120 s... hasta el tope
ESPERA_MAX_SEG = 30 * 60
ESPERA_CREDENCIALES_SEG = 15 * 60       # credenciales o configuracion invalidas: no se arregla reintentando
ESPERA_PAQUETE_SEG = 30 * 60            # paquete de documentos agotado
ESPERA_EN_DIAN_SEG = 120                # el proveedor la tiene pendiente de validar en la DIAN (primer intento)
# Esperas crecientes cuando el proveedor la tiene pendiente (o hay otro documento pendiente que la bloquea): reintentar cada
# 2 minutos no la destraba, solo gasta llamadas. Intento n usa el elemento n-1; el ultimo se repite.
ESPERAS_EN_DIAN_SEG = (120, 120, 300, 300, 600, 900, 1800)
MAX_INTENTOS = repo.MAX_INTENTOS_AUTOMATICOS
# Estos codigos no son fallas de la factura (credenciales, configuracion, paquete): no consumen intentos, para que
# al corregirlos el worker retome todo solo.
CODIGOS_SIN_TOPE = frozenset({"CREDENCIALES", "CONFIGURACION", "PAQUETE_AGOTADO"})
TOPE_EN_DIAN_HORAS = 2                  # pasado este tiempo se marca para revision (sigue reintentando despacio)
RECUPERAR_ENVIANDO_MIN = 10             # una fila ENVIANDO mas de esto se asume atascada
TIMEOUT_DIRECTA_SEG = 30.0
LOTE = 20
PAUSA_ENTRE_ENVIOS_SEG = 1.0            # ~60 por minuto: bajo el limite de 80/min por NIT del proveedor

# Si la fila quedo en uno de estos codigos, antes de enviar se CONSULTA al proveedor: la factura pudo haber
# quedado creada (timeout al emitir) o estar pendiente en la DIAN.
CODIGOS_A_RECONCILIAR = frozenset({"INCIERTO", "EN_DIAN", "REQUIERE_REVISION"})


def _espera_en_dian(intentos: int) -> int:
    return ESPERAS_EN_DIAN_SEG[min(max(intentos, 1), len(ESPERAS_EN_DIAN_SEG)) - 1]


def _backoff(intentos: int) -> int:
    return min(ESPERA_MAX_SEG, ESPERA_BASE_SEG * 2 ** max(0, intentos - 1))


@dataclass
class _Tarea:
    id: int
    id_emp: int
    id_trans: int
    reference_code: str
    codigo_error: Optional[str]
    intentos: int
    origen: str = "WORKER"                        # quien lo envia: WORKER, POS, DIRECTA, MONITOR (solo para la historia)


@dataclass
class _Desenlace:
    estado: str                                   # VALIDADA / PENDIENTE / ERROR_DATOS / RECHAZADA
    codigo: Optional[str] = None
    detalle: Optional[str] = None
    espera_seg: Optional[int] = None
    exito: Optional[ResultadoEmision] = None
    payload: Dict[str, Any] = field(default_factory=dict)
    respuesta: Optional[Any] = None
    total_nekoor: Optional[Decimal] = None
    http: Optional[int] = None                    # estado HTTP de la respuesta del proveedor, si hubo
    via: Optional[str] = None                     # "RECONCILIADA": el proveedor ya la tenia, se registro sin reenviar
    duracion_ms: Optional[int] = None


# ----------------------------------------------------------------------------- 1. reclamar
def _a_tarea(fila: FacturaElectronica) -> _Tarea:
    return _Tarea(fila.id, fila.id_emp, fila.id_trans, fila.reference_code, fila.codigo_error, fila.intentos)


def _marcar_enviando(s: Session, filas: List[FacturaElectronica]) -> List[_Tarea]:
    tareas = []
    for fila in filas:
        fila.estado = "ENVIANDO"
        fila.enviando_desde = func.now()
        fila.intentos = (fila.intentos or 0) + 1
        fila.fecha_mod = func.now()
        tareas.append(_a_tarea(fila))
    s.commit()                                    # ya no se retiene nada mientras se espera al proveedor
    return tareas


def _reclamar_una(id_emp: int, id_trans: int, origen: str = "DIRECTA") -> Optional[_Tarea]:
    with SessionLocal() as s:
        fila = s.query(FacturaElectronica).join(
            FacturacionElectronicaConf, FacturacionElectronicaConf.id_emp == FacturaElectronica.id_emp).filter(
            FacturacionElectronicaConf.activo.is_(True),
            FacturaElectronica.id_emp == id_emp, FacturaElectronica.id_trans == id_trans,
            FacturaElectronica.estado == "PENDIENTE", FacturaElectronica.intentos < MAX_INTENTOS).with_for_update(
            of=FacturaElectronica, skip_locked=True).first()
        tarea = _marcar_enviando(s, [fila])[0] if fila else None
        if tarea is not None:
            tarea.origen = origen
        return tarea


def _reclamar_lote(lote: int) -> List[_Tarea]:
    """Las pendientes vencidas de empresas con la facturacion electronica ACTIVA, las mas antiguas primero."""
    with SessionLocal() as s:
        filas = s.query(FacturaElectronica).join(
            FacturacionElectronicaConf, FacturacionElectronicaConf.id_emp == FacturaElectronica.id_emp).filter(
            FacturacionElectronicaConf.activo.is_(True), FacturaElectronica.estado == "PENDIENTE",
            FacturaElectronica.intentos < MAX_INTENTOS, FacturaElectronica.proximo_intento <= func.now()).order_by(
            FacturaElectronica.proximo_intento).limit(lote).with_for_update(
            of=FacturaElectronica, skip_locked=True).all()
        return _marcar_enviando(s, filas) if filas else []


def _recuperar_enviando() -> int:
    """Filas que se quedaron en ENVIANDO (el proceso murio a mitad del envio): vuelven a PENDIENTE como
    INCIERTO, asi que antes de reenviar se consulta al proveedor. Cada una deja constancia en su historia."""
    with SessionLocal() as s:
        n = s.execute(text(f"""
            WITH r AS (
                UPDATE t_facturaelectronica
                SET estado = 'PENDIENTE', codigo_error = 'INCIERTO', enviando_desde = NULL,
                    proximo_intento = now(), fecha_mod = now()
                WHERE estado = 'ENVIANDO' AND enviando_desde < now() - interval '{RECUPERAR_ENVIANDO_MIN} minutes'
                RETURNING id, id_emp, id_trans, intentos
            )
            INSERT INTO t_fe_evento (id_emp, id_trans, id_factura_e, tipo, estado, codigo_error, origen, intento, mensaje)
            SELECT id_emp, id_trans, id, 'RECUPERADA', 'PENDIENTE', 'INCIERTO', 'WORKER', intentos,
                   'Quedó enviándose más de {RECUPERAR_ENVIANDO_MIN} minutos (el envío se interrumpió): se consultará al proveedor antes de reenviar.'
            FROM r
        """)).rowcount
        s.commit()
    if n:
        log.warning("Se recuperaron %s facturas atascadas en ENVIANDO", n)
    return n


# ------------------------------------------------------------------------------- 2. enviar
def _en_dian(detalle: Optional[str] = None, **extra) -> _Desenlace:
    return _Desenlace("PENDIENTE", "EN_DIAN", detalle or "El proveedor la tiene pendiente de validar en la DIAN.",
                      ESPERA_EN_DIAN_SEG, **extra)


def _trabajar(tarea: _Tarea, timeout_lectura: Optional[float]) -> _Desenlace:
    # Sesion corta SOLO para leer y armar el documento; se cierra antes de llamar al proveedor
    with SessionLocal() as s:
        construido = constructor_documento.construir_documento(s, tarea.id_emp, tarea.id_trans)
        if not construido.completo:
            return _Desenlace("ERROR_DATOS", "DATOS_INCOMPLETOS", "; ".join(construido.faltantes)[:2000])
        try:
            adaptador, cx, _ = proveedores.conexion_de_empresa(s, tarea.id_emp, timeout_lectura)
        except HTTPException as e:
            return _Desenlace("PENDIENTE", "CONFIGURACION", str(e.detail), ESPERA_CREDENCIALES_SEG)
    documento = construido.documento
    payload = adaptador.a_json(documento)
    base = dict(payload=payload, total_nekoor=documento.total)

    try:
        if tarea.codigo_error in CODIGOS_A_RECONCILIAR:
            existente = adaptador.consultar_por_referencia(cx, documento.referencia)
            if existente is not None:
                if existente.validada:
                    return _Desenlace("VALIDADA", exito=existente, via="RECONCILIADA", **base)
                return _en_dian(**base)
        resultado = adaptador.emitir(cx, documento, timeout_lectura)
        if not resultado.validada:
            return _en_dian(respuesta=resultado.respuesta, **base)
        return _Desenlace("VALIDADA", exito=resultado, **base)
    except ErrorConflicto as e:
        # El proveedor ya tiene una con esa referencia: si esta validada la registramos; si no, esperamos.
        # No se borra sola (no se sabe si eso consume el consecutivo): la elimina una persona desde el monitor.
        try:
            existente = adaptador.consultar_por_referencia(cx, documento.referencia)
        except ErrorProveedor:
            existente = None
        if existente is not None and existente.validada:
            return _Desenlace("VALIDADA", exito=existente, via="RECONCILIADA", **base)
        return _en_dian(e.detalle, respuesta=e.cuerpo, http=e.estado_http, **base)
    except ErrorDatos as e:
        return _Desenlace("RECHAZADA", "DATOS", e.detalle, respuesta=e.cuerpo, http=e.estado_http, **base)
    except ErrorCredenciales as e:
        return _Desenlace("PENDIENTE", "CREDENCIALES", e.detalle, ESPERA_CREDENCIALES_SEG, respuesta=e.cuerpo, http=e.estado_http, **base)
    except ErrorPaquete as e:
        return _Desenlace("PENDIENTE", "PAQUETE_AGOTADO", e.detalle, ESPERA_PAQUETE_SEG, respuesta=e.cuerpo, http=e.estado_http, **base)
    except ErrorTransitorio as e:
        espera = max(_backoff(tarea.intentos), e.reintentar_en_seg or 0)
        return _Desenlace("PENDIENTE", "INCIERTO" if e.incierto else "TRANSITORIO", e.detalle, espera,
                          respuesta=e.cuerpo, http=e.estado_http, **base)
    except ErrorProveedor as e:
        return _Desenlace("PENDIENTE", "PROVEEDOR", e.detalle, _backoff(tarea.intentos), respuesta=e.cuerpo, http=e.estado_http, **base)


# ------------------------------------------------------------------------------ 3. guardar
def _guardar(tarea: _Tarea, d: _Desenlace) -> None:
    with SessionLocal() as s:
        fila = s.query(FacturaElectronica).filter(FacturaElectronica.id == tarea.id).with_for_update().first()
        if fila is None or fila.estado != "ENVIANDO":
            # Otro proceso la recupero o la cambio mientras esperabamos: no se pisa su decision
            log.warning("La fila %s ya no estaba ENVIANDO al guardar el resultado; se descarta", tarea.id)
            return
        espera: Optional[int] = None          # segundos hasta el proximo intento (solo si queda pendiente)
        agotada = False                       # True si este intento fue el ultimo de los automaticos
        if d.payload:
            fila.payload = d.payload
        if d.respuesta is not None:
            fila.respuesta = d.respuesta if isinstance(d.respuesta, (dict, list)) else {"cuerpo": str(d.respuesta)}
        fila.enviando_desde = None
        fila.fecha_mod = func.now()

        if d.estado == "VALIDADA":
            r = d.exito
            fila.estado = "VALIDADA"
            fila.codigo_error = fila.ultimo_error = None
            fila.prefijo_fiscal, fila.numero_fiscal = r.prefijo, r.numero
            fila.cufe, fila.qr_url, fila.public_url = r.cufe, r.qr_url, r.public_url
            fila.validada_en = r.validada_en
            fila.resolucion_numero, fila.resolucion_fecha = r.resolucion_numero, r.resolucion_fecha
            fila.resolucion_vigencia_hasta = r.resolucion_vigencia_hasta
            fila.rango_desde, fila.rango_hasta = r.rango_desde, r.rango_hasta
            fila.errores_dian = r.errores or None
            fila.respuesta = r.respuesta or fila.respuesta
            if r.total is not None:
                fila.total_proveedor = r.total
                if d.total_nekoor is not None:
                    fila.diferencia_total = r.total - d.total_nekoor
            # El numero fiscal llega ahora: pasa a la cabecera (si no tenia uno de Nekoor)
            if r.prefijo and r.numero is not None:
                try:
                    with s.begin_nested():
                        s.execute(text("""
                            UPDATE t_facturas SET serie_docum = :serie, nro_docum = :numero
                            WHERE id_emp = :id_emp AND id_trans = :id_trans AND nro_docum IS NULL
                        """), {"serie": r.prefijo, "numero": r.numero, "id_emp": tarea.id_emp, "id_trans": tarea.id_trans})
                except IntegrityError:
                    # Esa serie y numero ya existian en la empresa: la factura sigue validada, se avisa
                    fila.codigo_error = "NUMERO_DUPLICADO"
                    log.error("Numero fiscal %s%s duplicado en la empresa %s", r.prefijo, r.numero, tarea.id_emp)
        else:
            fila.estado = d.estado
            fila.codigo_error = d.codigo
            fila.ultimo_error = (d.detalle or "")[:2000] or None
            codigo, espera = d.codigo, d.espera_seg
            if codigo == "EN_DIAN":
                espera = _espera_en_dian(tarea.intentos)
                vieja = s.execute(text(
                    f"SELECT creada_en < now() - interval '{TOPE_EN_DIAN_HORAS} hours' FROM t_facturaelectronica WHERE id = :i"),
                    {"i": tarea.id}).scalar()
                if vieja:
                    fila.codigo_error, espera = "REQUIERE_REVISION", ESPERA_MAX_SEG
            if d.estado == "PENDIENTE":
                if codigo in CODIGOS_SIN_TOPE:
                    fila.intentos = max(0, (fila.intentos or 1) - 1)      # no es culpa de la factura: no gasta intentos
                elif tarea.intentos >= MAX_INTENTOS:
                    # Se acabaron los intentos automaticos: el worker ya no la toma; solo «Reenviar» desde el monitor
                    agotada = True
                    fila.codigo_error = "REQUIERE_REVISION"
                fila.proximo_intento = func.now() + timedelta(seconds=espera or _backoff(tarea.intentos))
        detalle: Dict[str, Any] = {}
        if agotada:
            detalle["agotada"] = True
            detalle["max_intentos"] = MAX_INTENTOS
        if d.via:
            detalle["reconciliada"] = True
        if d.estado == "VALIDADA" and d.exito is not None:
            detalle["numero"] = d.exito.numero_texto
            if fila.diferencia_total is not None:
                detalle["diferencia_total"] = float(fila.diferencia_total)
        elif d.estado == "PENDIENTE" and fila.proximo_intento is not None and not agotada:
            detalle["espera_seg"] = espera or _backoff(tarea.intentos)
        repo.registrar_evento(
            s, tarea.id_emp, tarea.id_trans, tarea.id, "INTENTO", estado=fila.estado, codigo=fila.codigo_error,
            mensaje=((fila.ultimo_error or "") + f" · Se agotaron los {MAX_INTENTOS} intentos automáticos: requiere revisión y se reenvía a mano desde el monitor."
                     if agotada else None) or fila.ultimo_error or (f"Validada por la DIAN: {d.exito.numero_texto}" if d.estado == "VALIDADA" and d.exito else None),
            origen=tarea.origen, intento=tarea.intentos, duracion_ms=d.duracion_ms, http_estado=d.http, detalle=detalle or None)
        s.commit()
    log.info("factura electronica %s (%s) -> %s%s", tarea.reference_code, tarea.id, d.estado,
             f" [{d.codigo}]" if d.codigo else "")


def _procesar(tarea: _Tarea, timeout_lectura: Optional[float] = None) -> None:
    inicio = time.monotonic()
    try:
        desenlace = _trabajar(tarea, timeout_lectura)
    except Exception as e:  # un error nuestro no puede dejar la fila atascada en ENVIANDO
        log.exception("Error inesperado enviando la factura electronica %s", tarea.reference_code)
        desenlace = _Desenlace("PENDIENTE", "ERROR_INTERNO", f"{type(e).__name__}: {e}"[:500], _backoff(tarea.intentos))
    desenlace.duracion_ms = int((time.monotonic() - inicio) * 1000)
    _guardar(tarea, desenlace)


# --------------------------------------------------------------------------- puntos de entrada
def resumen(db: Session, id_emp: int, id_trans: int) -> Optional[Dict[str, Any]]:
    """Estado de la factura electronica de una venta para la pantalla (None si la venta no tiene cola)."""
    fila = db.query(FacturaElectronica).filter(
        FacturaElectronica.id_emp == id_emp, FacturaElectronica.id_trans == id_trans).first()
    if fila is None:
        return None
    return {
        "estado": fila.estado, "codigoError": fila.codigo_error, "mensaje": fila.ultimo_error,
        "referencia": fila.reference_code, "prefijo": fila.prefijo_fiscal, "numero": fila.numero_fiscal,
        "numeroTexto": f"{fila.prefijo_fiscal or ''}{fila.numero_fiscal}" if fila.numero_fiscal is not None else None,
        "cufe": fila.cufe, "qrUrl": fila.qr_url, "publicUrl": fila.public_url,
        "motivoNoEditable": (motivo := repo.motivo_no_editable(fila.estado, fila.codigo_error)),
        "editable": motivo is None,
        # Para la representacion grafica (tirilla / carta): cuando se valido y con que resolucion
        "validadaEn": fila.validada_en.isoformat() if fila.validada_en else None,
        "resolucion": {
            "numero": fila.resolucion_numero,
            "fecha": fila.resolucion_fecha.isoformat() if fila.resolucion_fecha else None,
            "vigenciaHasta": fila.resolucion_vigencia_hasta.isoformat() if fila.resolucion_vigencia_hasta else None,
            "prefijo": fila.prefijo_fiscal, "desde": fila.rango_desde, "hasta": fila.rango_hasta,
        } if fila.resolucion_numero else None,
    }


def intentar_ahora(id_emp: int, id_trans: int, origen: str = "directa") -> Optional[Dict[str, Any]]:
    """Intenta enviar ESTA factura ahora. `origen`: "pos" espera lo que diga la configuracion de la empresa
    (si no responde a tiempo el ticket sale provisional y el worker la retoma); "directa" espera lo normal y
    se llama en segundo plano. NUNCA lanza: la venta ya esta guardada y esto no puede romperla."""
    try:
        timeout = None
        if origen == "pos":
            with SessionLocal() as s:
                conf = repo.get_conf(s, id_emp)
                timeout = float(conf.timeout_pos_seg) if conf else None
        tarea = _reclamar_una(id_emp, id_trans, {"pos": "POS", "monitor": "MONITOR"}.get(origen, "DIRECTA"))
        if tarea is not None:
            _procesar(tarea, timeout or TIMEOUT_DIRECTA_SEG)
        with SessionLocal() as s:
            return resumen(s, id_emp, id_trans)
    except Exception:
        log.exception("Fallo el intento inmediato de la factura electronica %s-%s", id_emp, id_trans)
        return None


def ejecutar_ciclo(lote: int = LOTE) -> int:
    """Un ciclo del worker: recupera lo atascado y envia el lote de pendientes vencidas. Devuelve cuantas envio."""
    _recuperar_enviando()
    tareas = _reclamar_lote(lote)
    for tarea in tareas:
        inicio = time.monotonic()
        _procesar(tarea, TIMEOUT_DIRECTA_SEG)
        sobra = PAUSA_ENTRE_ENVIOS_SEG - (time.monotonic() - inicio)
        if sobra > 0:
            time.sleep(sobra)
    return len(tareas)
