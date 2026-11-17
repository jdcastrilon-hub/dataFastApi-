import calendar
import json
import os
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from app.modules.contabilidad.common import (
    error_validacion, limitar_logs, obtener_en_empresa, ahora)
from app.modules.contabilidad.auxiliares.model_auxiliar import AuxiliarContable
from app.modules.contabilidad.rubros.model_rubro import Rubro
from app.modules.contabilidad.cuentas.model_cuenta import CuentaContable
from app.modules.contabilidad.tiposcomprobante.model_tipocomprobante import TipoComprobante
from app.modules.contabilidad.gruposcontables.model_grupocontable import GrupoContable
from . import model_confcontable, schema_confcontable

DIR_PLANTILLAS = os.path.join(os.path.dirname(__file__), "plantillas")
PLANTILLAS = {"COMERCIO": "comercio.json"}


def _fin_de_mes(fecha: date) -> date:
    return date(fecha.year, fecha.month, calendar.monthrange(fecha.year, fecha.month)[1])


def tiene_catalogos(db: Session, id_emp: int) -> bool:
    """True si la empresa ya tiene algun catalogo contable (impide aplicar plantilla)."""
    for modelo in (CuentaContable, AuxiliarContable, Rubro, TipoComprobante, GrupoContable):
        if db.query(modelo.id).filter(modelo.id_emp == id_emp).first() is not None:
            return True
    return False


def get_conf(db: Session, id_emp: int) -> schema_confcontable.ConfContableBase:
    fila = db.query(model_confcontable.ConfContable).filter(
        model_confcontable.ConfContable.id_emp == id_emp).first()
    if fila is None:
        data = schema_confcontable.ConfContableBase(idEmp=id_emp)
    else:
        data = schema_confcontable.ConfContableBase.model_validate(fila)
    data.tiene_catalogos = tiene_catalogos(db, id_emp)
    return data


def cambia_cierre(db: Session, id_emp: int, obj: schema_confcontable.ConfContableBase) -> bool:
    """True si la peticion cambia `cerrado_hasta` respecto de lo guardado (cerrar o reabrir)."""
    fila = db.query(model_confcontable.ConfContable).filter(
        model_confcontable.ConfContable.id_emp == id_emp).first()
    actual = fila.cerrado_hasta if fila else None
    nuevo = _fin_de_mes(obj.cerrado_hasta) if obj.cerrado_hasta else None
    return actual != nuevo


def _validar_cuenta(db: Session, id_emp: int, id_cuenta: Optional[int], etiqueta: str) -> None:
    cuenta = obtener_en_empresa(db, CuentaContable, id_emp, id_cuenta, etiqueta, solo_activos=True)
    if cuenta is not None and not cuenta.imputable:
        raise error_validacion(f"{etiqueta} debe ser imputable (una cuenta que reciba movimiento).")


def upsert_conf(db: Session, id_emp: int, obj: schema_confcontable.ConfContableBase):
    _validar_cuenta(db, id_emp, obj.id_cuenta_redondeo, "La cuenta de redondeo")
    _validar_cuenta(db, id_emp, obj.id_cuenta_resultado, "La cuenta de resultado del ejercicio")
    _validar_cuenta(db, id_emp, obj.id_cuenta_utilidades, "La cuenta de utilidades acumuladas")
    if obj.cerrado_hasta and obj.cerrado_hasta > date.today():
        raise error_validacion("La fecha de cierre contable no puede ser futura.")
    if obj.fecha_inicio and obj.cerrado_hasta and obj.cerrado_hasta < obj.fecha_inicio:
        raise error_validacion("La fecha de cierre no puede ser anterior al inicio de la contabilidad.")

    fila = db.query(model_confcontable.ConfContable).filter(
        model_confcontable.ConfContable.id_emp == id_emp).first()
    if fila is None:
        fila = model_confcontable.ConfContable(id_emp=id_emp)
        db.add(fila)

    fila.nivel_uso = obj.nivel_uso
    fila.usa_centro_costo = obj.usa_centro_costo
    fila.usa_negocio = obj.usa_negocio
    fila.usa_sucursal = obj.usa_sucursal
    fila.fecha_inicio = obj.fecha_inicio
    fila.cerrado_hasta = _fin_de_mes(obj.cerrado_hasta) if obj.cerrado_hasta else None
    fila.id_cuenta_redondeo = obj.id_cuenta_redondeo
    fila.tolerancia_redondeo = obj.tolerancia_redondeo
    fila.id_cuenta_resultado = obj.id_cuenta_resultado
    fila.id_cuenta_utilidades = obj.id_cuenta_utilidades
    # plantilla_aplicada NO se toma del cliente: solo la fija aplicar_plantilla
    fila.logs = limitar_logs([log.model_dump() for log in obj.logs])
    fila.fecha_mod = ahora()
    db.commit()
    db.refresh(fila)
    return fila


def aplicar_plantilla(db: Session, id_emp: int, nombre: str, usuario: str) -> dict:
    """Carga la plantilla en una sola transaccion (todo o nada)."""
    archivo = PLANTILLAS.get((nombre or "").upper())
    if archivo is None:
        raise error_validacion(f"La plantilla '{nombre}' no existe. Disponibles: {', '.join(PLANTILLAS)}.")
    if tiene_catalogos(db, id_emp):
        raise error_validacion(
            "La plantilla solo se puede aplicar a una empresa sin catalogos contables "
            "(cuentas, auxiliares, rubros, tipos de comprobante o grupos).")

    with open(os.path.join(DIR_PLANTILLAS, archivo), encoding="utf-8") as fh:
        p = json.load(fh)

    stamp = datetime.utcnow()
    log = [{"operacion": f"Plantilla {p['plantilla']}", "usuario_mod": usuario or "-", "fecha_mod": stamp.isoformat()}]

    aux_fila = {}
    for a in p["auxiliares"]:
        fila = AuxiliarContable(id_emp=id_emp, codigo=a["codigo"], nombre=a["nombre"], tipo=a["tipo"],
                                analiza_titular=a["analiza_titular"], tipo_titular=a["tipo_titular"],
                                analiza_documento=a["analiza_documento"], analiza_vencimiento=a["analiza_vencimiento"],
                                signo=a["signo"], es_disponible=a["es_disponible"], es_conciliable=a["es_conciliable"],
                                exige_centro_costo=a["exige_centro_costo"], exige_negocio=a["exige_negocio"],
                                activo=True, logs=log, fecha_mod=stamp)
        db.add(fila)
        aux_fila[a["codigo"]] = fila
    rubro_fila = {}
    for r in p["rubros"]:
        fila = Rubro(id_emp=id_emp, codigo=r["codigo"], nombre=r["nombre"], estado=r["estado"], orden=r["orden"],
                     signo_presentacion=r["signo_presentacion"], activo=True, logs=log, fecha_mod=stamp)
        db.add(fila)
        rubro_fila[r["codigo"]] = fila
    db.flush()

    # Cuentas ordenadas por longitud de codigo: el padre siempre existe antes que el hijo
    cuenta_fila = {}
    for c in sorted(p["cuentas"], key=lambda x: (len(x["codigo"]), x["codigo"])):
        padre = cuenta_fila.get(c["padre"]) if c["padre"] else None
        fila = CuentaContable(
            id_emp=id_emp, codigo=c["codigo"], nombre=c["nombre"], id_padre=padre.id if padre else None,
            nivel=(padre.nivel + 1) if padre else 1, tipo=c["tipo"], naturaleza=c["naturaleza"],
            imputable=c["imputable"], id_auxiliar=aux_fila[c["auxiliar"]].id if c["auxiliar"] else None,
            id_rubro=rubro_fila[c["rubro"]].id if c["rubro"] else None,
            activo=True, logs=log, fecha_mod=stamp)
        db.add(fila)
        db.flush()
        cuenta_fila[c["codigo"]] = fila

    for t in p["tipos_comprobante"]:
        db.add(TipoComprobante(id_emp=id_emp, codigo=t["codigo"], nombre=t["nombre"], origen=t["origen"],
                               documento_sistema=t["documento_sistema"], permite_manual=t["permite_manual"],
                               activo=True, logs=log, fecha_mod=stamp))

    def _id(codigo):
        return cuenta_fila[codigo].id if codigo else None

    for g in p["grupos"]:
        db.add(GrupoContable(id_emp=id_emp, codigo=g["codigo"], nombre=g["nombre"],
                             id_cuenta_inventario=_id(g["cuenta_inventario"]), id_cuenta_ingreso=_id(g["cuenta_ingreso"]),
                             id_cuenta_costo=_id(g["cuenta_costo"]), id_cuenta_devolucion_venta=_id(g["cuenta_devolucion_venta"]),
                             id_cuenta_gasto=_id(g["cuenta_gasto"]), activo=True, logs=log, fecha_mod=stamp))

    cfg = p["configuracion"]
    conf = db.query(model_confcontable.ConfContable).filter(model_confcontable.ConfContable.id_emp == id_emp).first()
    if conf is None:
        conf = model_confcontable.ConfContable(id_emp=id_emp)
        db.add(conf)
    conf.nivel_uso = cfg["nivel_uso"]
    conf.id_cuenta_redondeo = _id(cfg["cuenta_redondeo"])
    conf.tolerancia_redondeo = Decimal(str(cfg["tolerancia_redondeo"]))
    conf.id_cuenta_resultado = _id(cfg["cuenta_resultado"])
    conf.id_cuenta_utilidades = _id(cfg["cuenta_utilidades"])
    conf.plantilla_aplicada = p["plantilla"]
    conf.fecha_mod = stamp
    db.commit()

    return {"plantilla": p["plantilla"], "auxiliares": len(p["auxiliares"]), "rubros": len(p["rubros"]),
            "cuentas": len(p["cuentas"]), "tiposComprobante": len(p["tipos_comprobante"]), "grupos": len(p["grupos"])}
