from datetime import date
from decimal import Decimal
from typing import Dict, List, Optional

from sqlalchemy import String, cast, desc, func, or_, text
from sqlalchemy.orm import Session

from app.core.numeradores import repository_numerador
from app.modules.contabilidad.common import error_validacion, limitar_logs, obtener_en_empresa
from app.modules.contabilidad.confcontable.model_confcontable import ConfContable
from app.modules.contabilidad.tiposcomprobante.model_tipocomprobante import TipoComprobante
from . import model_comprobante, schema_comprobante

Modelo = model_comprobante.ComprobanteContable
Linea = model_comprobante.DetalleComprobanteContable

MAX_LINEAS = 200
TOPE_IMPORTE = Decimal("1000000000000")  # menor a 1 billon


def _codigo_numerador(tipo: str) -> str:
    return f"COMP_{tipo}"


def _cerrado_hasta(db: Session, id_emp: int) -> Optional[date]:
    return db.query(ConfContable.cerrado_hasta).filter(ConfContable.id_emp == id_emp).scalar()


def _tipo_manual(db: Session, id_emp: int, id_tipo: int) -> TipoComprobante:
    tipo = obtener_en_empresa(db, TipoComprobante, id_emp, id_tipo, "El tipo de comprobante", solo_activos=True)
    if not tipo.permite_manual:
        raise error_validacion("Este tipo de comprobante no permite asientos manuales.")
    return tipo


def _validar_lineas(obj: schema_comprobante.ComprobanteCreate) -> Decimal:
    """Reglas que no necesitan la base. Devuelve el total de debitos. El cuadre, el periodo y las exigencias de
    cada cuenta las vuelve a validar sp_contable_comprobante."""
    if not obj.detalles:
        raise error_validacion("El comprobante no tiene líneas.")
    if len(obj.detalles) > MAX_LINEAS:
        raise error_validacion(f"Un comprobante admite máximo {MAX_LINEAS} líneas.")
    total = Decimal("0")
    for i, d in enumerate(obj.detalles, start=1):
        if d.debito > 0 and d.credito > 0:
            raise error_validacion(f"La línea {i} tiene débito y crédito a la vez.")
        if d.debito == 0 and d.credito == 0:
            raise error_validacion(f"La línea {i} no tiene valor.")
        if d.debito >= TOPE_IMPORTE or d.credito >= TOPE_IMPORTE:
            raise error_validacion(f"El valor de la línea {i} es demasiado grande.")
        total += d.debito
    return total


def _agregar_lineas(db: Session, cab: Modelo, obj: schema_comprobante.ComprobanteCreate) -> None:
    for i, d in enumerate(obj.detalles, start=1):
        db.add(Linea(
            id_trans=cab.id_trans, linea=i, id_emp=cab.id_emp, id_cuenta=d.id_cuenta,
            id_persona=d.id_persona, id_centro_costo=d.id_centro_costo, id_negocio=d.id_negocio,
            documento=d.documento, nro_docum=d.nro_docum, serie_docum=d.serie_docum,
            documento_ref=d.documento_ref, nro_ref=d.nro_ref, serie_ref=d.serie_ref,
            fec_venc=d.fec_venc, detalle=d.detalle, debito=d.debito, credito=d.credito))


def _llamar_sp(db: Session, operacion: str, id_trans: int, usuario: str) -> None:
    db.execute(text("CALL public.sp_contable_comprobante(:operacion, :parm_trans, :usuario)"),
               {"operacion": operacion, "parm_trans": id_trans, "usuario": usuario})


def get_cabecera(db: Session, id_trans: int, id_emp: int) -> Optional[Modelo]:
    return db.query(Modelo).filter(Modelo.id_trans == id_trans, Modelo.id_emp == id_emp).first()


def _referencias(db: Session, id_emp: int, ids: List[int]) -> Dict[int, schema_comprobante.ReversaRef]:
    """Datos basicos de los comprobantes `ids` de la empresa, para armar los vinculos de reversa."""
    if not ids:
        return {}
    filas = db.query(Modelo).filter(Modelo.id_emp == id_emp, Modelo.id_trans.in_(ids)).all()
    return {f.id_trans: schema_comprobante.ReversaRef.model_validate(f) for f in filas}


def _texto_ref(ref: Optional[schema_comprobante.ReversaRef]) -> Optional[str]:
    return f"{ref.tipo_comprobante} {ref.nro_comprobante}" if ref else None


def get_paginated(db: Session, page: int, size: int, id_emp: int, texto: Optional[str] = None,
                  id_tipo: Optional[int] = None, desde: Optional[date] = None, hasta: Optional[date] = None):
    query = db.query(Modelo).filter(Modelo.id_emp == id_emp)
    if texto:
        patron = f"%{texto}%"
        query = query.filter(or_(
            Modelo.referencia.ilike(patron),
            cast(Modelo.nro_comprobante, String).ilike(patron),
            (Modelo.tipo_comprobante + " " + cast(Modelo.nro_comprobante, String)).ilike(patron)))
    if id_tipo:
        query = query.filter(Modelo.id_tipocomprobante == id_tipo)
    if desde:
        query = query.filter(Modelo.fec_doc >= desde)
    if hasta:
        query = query.filter(Modelo.fec_doc <= hasta)

    total = query.count()
    items = (query.order_by(desc(Modelo.fec_doc), desc(Modelo.nro_comprobante))
             .offset(page * size).limit(size).all())

    # Vinculos de reversa de la pagina, en dos consultas (sin N+1)
    ids = [i.id_trans for i in items]
    reversas = {}
    if ids:
        for r in db.query(Modelo).filter(Modelo.id_emp == id_emp, Modelo.id_trans_reversado.in_(ids)).all():
            reversas[r.id_trans_reversado] = f"{r.tipo_comprobante} {r.nro_comprobante}"
    originales = _referencias(db, id_emp, [i.id_trans_reversado for i in items if i.id_trans_reversado])
    cerrado = _cerrado_hasta(db, id_emp)
    for item in items:
        item.periodo_cerrado = bool(cerrado and item.fec_doc <= cerrado)
        item.reversado_por = reversas.get(item.id_trans)
        item.reversa_de = _texto_ref(originales.get(item.id_trans_reversado))

    return {
        "content": items,
        "totalElements": total,
        "totalPages": (total + size - 1) // size,
        "number": page,
        "size": size
    }


def get_one(db: Session, id_trans: int, id_emp: int) -> Optional[Modelo]:
    """Un comprobante con sus lineas y con lo que la pantalla necesita para mostrarlo."""
    cab = get_cabecera(db, id_trans, id_emp)
    if cab is None:
        return None

    cerrado = _cerrado_hasta(db, id_emp)
    cab.periodo_cerrado = bool(cerrado and cab.fec_doc <= cerrado)

    reversa = db.query(Modelo).filter(Modelo.id_emp == id_emp, Modelo.id_trans_reversado == id_trans).first()
    cab.reversado_por = schema_comprobante.ReversaRef.model_validate(reversa) if reversa else None
    original = _referencias(db, id_emp, [cab.id_trans_reversado] if cab.id_trans_reversado else [])
    cab.reversa_de = original.get(cab.id_trans_reversado)

    ids_persona = sorted({d.id_persona for d in cab.detalles if d.id_persona})
    personas = {}
    if ids_persona:
        filas = db.execute(text("""
            SELECT id_persona, nombre_completo, cod_tit FROM public.m_personas
            WHERE id_emp = :e AND id_persona = ANY(:ids)"""), {"e": id_emp, "ids": ids_persona})
        personas = {f.id_persona: f for f in filas}
    for d in cab.detalles:
        p = personas.get(d.id_persona)
        d.nom_persona = p.nombre_completo if p else None
        d.cod_persona = p.cod_tit if p else None
    return cab


def get_tipos_manuales(db: Session, id_emp: int):
    return (db.query(TipoComprobante)
            .filter(TipoComprobante.id_emp == id_emp, TipoComprobante.activo == True,
                    TipoComprobante.permite_manual == True)
            .order_by(TipoComprobante.codigo).all())


def create(db: Session, obj: schema_comprobante.ComprobanteCreate, id_emp: int, usuario: str) -> Modelo:
    """Crea y contabiliza el comprobante en UNA transaccion: numero, cabecera, lineas y ledger. Si algo falla
    (incluidas las validaciones del procedimiento) no se guarda nada ni se consume el numero."""
    tipo = _tipo_manual(db, id_emp, obj.id_tipocomprobante)
    total = _validar_lineas(obj)
    numero = repository_numerador.siguiente_numerador_en_transaccion(db, id_emp, _codigo_numerador(tipo.codigo))

    cab = Modelo(
        id_emp=id_emp, id_tipocomprobante=tipo.id, tipo_comprobante=tipo.codigo, nro_comprobante=numero,
        fec_doc=obj.fec_doc, referencia=obj.referencia, total=total,
        usuario_registro=usuario, usuario_mod=usuario,
        logs=limitar_logs([log.model_dump() for log in obj.logs]))
    db.add(cab)
    db.flush()
    _agregar_lineas(db, cab, obj)
    db.flush()
    _llamar_sp(db, "N", cab.id_trans, usuario)
    db.commit()
    return get_one(db, cab.id_trans, id_emp)


def update(db: Session, id_trans: int, id_emp: int, obj: schema_comprobante.ComprobanteCreate,
           usuario: str) -> Optional[Modelo]:
    """Edita un comprobante de un periodo abierto: reemplaza sus lineas y vuelve a escribir el ledger.
    Conserva el numero, el tipo y la fecha de registro."""
    cab = get_cabecera(db, id_trans, id_emp)
    if cab is None:
        return None
    if cab.id_tipocomprobante != obj.id_tipocomprobante:
        raise error_validacion("No se puede cambiar el tipo de un comprobante existente.")
    cerrado = _cerrado_hasta(db, id_emp)
    if cerrado and cab.fec_doc <= cerrado:
        raise error_validacion("El período del comprobante está cerrado: no se puede editar. "
                               "Anúlalo desde «Anulación de comprobante».")
    total = _validar_lineas(obj)

    cab.fec_doc = obj.fec_doc
    cab.referencia = obj.referencia
    cab.total = total
    cab.usuario_mod = usuario
    cab.fecha_mod = func.now()
    cab.logs = limitar_logs([log.model_dump() for log in obj.logs])
    db.query(Linea).filter(Linea.id_trans == id_trans).delete(synchronize_session=False)
    db.expire(cab, ["detalles"])
    db.flush()
    _agregar_lineas(db, cab, obj)
    db.flush()
    _llamar_sp(db, "E", id_trans, usuario)
    db.commit()
    return get_one(db, id_trans, id_emp)


def delete(db: Session, id_trans: int, id_emp: int, motivo: str, usuario: str) -> Optional[Modelo]:
    """Elimina un comprobante de un periodo abierto. Deja constancia (con copia de las lineas) ANTES de borrar:
    el numero queda como hueco en el consecutivo y la constancia lo explica."""
    cab = get_cabecera(db, id_trans, id_emp)
    if cab is None:
        return None
    cerrado = _cerrado_hasta(db, id_emp)
    if cerrado and cab.fec_doc <= cerrado:
        raise error_validacion("El período del comprobante está cerrado: no se puede eliminar. "
                               "Anúlalo desde «Anulación de comprobante».")
    if db.query(Modelo.id_trans).filter(Modelo.id_emp == id_emp, Modelo.id_trans_reversado == id_trans).first():
        raise error_validacion("Este comprobante ya tiene una anulación: elimina primero la anulación.")

    lineas = [{
        "linea": d.linea, "idCuenta": d.id_cuenta, "idPersona": d.id_persona,
        "idCentroCosto": d.id_centro_costo, "idNegocio": d.id_negocio,
        "documento": d.documento, "nroDocum": d.nro_docum, "serieDocum": d.serie_docum,
        "documentoRef": d.documento_ref, "nroRef": d.nro_ref, "serieRef": d.serie_ref,
        "fecVenc": d.fec_venc.isoformat() if d.fec_venc else None, "detalle": d.detalle,
        "debito": str(d.debito), "credito": str(d.credito)} for d in cab.detalles]
    db.add(model_comprobante.ComprobanteEliminado(
        id_emp=id_emp, id_trans=cab.id_trans, tipo_comprobante=cab.tipo_comprobante,
        nro_comprobante=cab.nro_comprobante, fec_doc=cab.fec_doc, referencia=cab.referencia, total=cab.total,
        fecha_registro=cab.fecha_registro, usuario_registro=cab.usuario_registro,
        usuario_eliminacion=usuario, motivo=motivo, lineas=lineas))
    db.flush()
    _llamar_sp(db, "B", id_trans, usuario)
    db.delete(cab)
    db.commit()
    return cab


def get_impresion(db: Session, id_trans: int, id_emp: int) -> Optional[schema_comprobante.ComprobanteImpresion]:
    """El comprobante con todo resuelto para imprimirlo: nombres de cuentas, terceros, centros de costo y negocios,
    los vinculos de anulacion y los totales. Solo lectura; de otra empresa devuelve None."""
    cab = get_one(db, id_trans, id_emp)
    if cab is None:
        return None

    tipo = db.query(TipoComprobante).filter(
        TipoComprobante.id_emp == id_emp, TipoComprobante.id == cab.id_tipocomprobante).first()

    def nombres(sql: str, ids: List[int]) -> Dict[int, str]:
        if not ids:
            return {}
        return {f[0]: f[1] for f in db.execute(text(sql), {"e": id_emp, "ids": ids})}

    cuentas = {f[0]: (f[1], f[2]) for f in db.execute(text(
        "SELECT id, codigo, nombre FROM public.m_cuentacontable WHERE id_emp = :e AND id = ANY(:ids)"),
        {"e": id_emp, "ids": sorted({d.id_cuenta for d in cab.detalles})})}
    centros = nombres("SELECT id, codigo || ' - ' || nombre FROM public.m_centrocosto WHERE id_emp = :e AND id = ANY(:ids)",
                      sorted({d.id_centro_costo for d in cab.detalles if d.id_centro_costo}))
    negocios = nombres("SELECT id, cod_negocio || ' - ' || nom_negocio FROM public.m_negocios WHERE id_emp = :e AND id = ANY(:ids)",
                       sorted({d.id_negocio for d in cab.detalles if d.id_negocio}))

    lineas = [schema_comprobante.LineaImpresion(
        linea=d.linea, cod_cuenta=cuentas[d.id_cuenta][0], nom_cuenta=cuentas[d.id_cuenta][1],
        cod_tercero=d.cod_persona, nom_tercero=d.nom_persona,
        centro_costo=centros.get(d.id_centro_costo), negocio=negocios.get(d.id_negocio),
        documento=d.documento, nro_docum=d.nro_docum, serie_docum=d.serie_docum, fec_venc=d.fec_venc,
        detalle=d.detalle, debito=d.debito, credito=d.credito) for d in cab.detalles]

    return schema_comprobante.ComprobanteImpresion(
        id_trans=cab.id_trans, tipo_comprobante=cab.tipo_comprobante, nom_tipo=tipo.nombre if tipo else cab.tipo_comprobante,
        nro_comprobante=cab.nro_comprobante, fec_doc=cab.fec_doc, id_periodo=cab.fec_doc.year * 100 + cab.fec_doc.month,
        referencia=cab.referencia, reversado_por=cab.reversado_por, reversa_de=cab.reversa_de,
        usuario_registro=cab.usuario_registro, fecha_registro=cab.fecha_registro,
        total_debito=sum((d.debito for d in cab.detalles), Decimal("0")),
        total_credito=sum((d.credito for d in cab.detalles), Decimal("0")), lineas=lineas)
