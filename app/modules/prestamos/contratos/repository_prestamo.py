from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import String, cast, desc, or_, text
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.exceptions import TransaccionValidationError
from app.core.numeradores import repository_numerador
from app.modules.comercial.clientes.model_cliente import Cliente
from app.modules.comercial.mediopago.model_medio import MedioPago
from app.modules.prestamos.catalogos.periodicidad.model_periodicidad import Periodicidad
from app.modules.prestamos.catalogos.formulaprestamo.model_formulaprestamo import FormulaPrestamo
from app.modules.prestamos.catalogos.moneda.model_moneda import Moneda
from . import models, schema_prestamo

# Codigo del numerador (por empresa) que identifica el consecutivo de nro_docum
CODIGO_NUMERADOR_PRESTAMO = "PRESTAMO"


def _siguiente_nro_docum(db: Session, id_emp: int) -> int:
    siguiente = repository_numerador.siguiente_numerador(db, id_emp, CODIGO_NUMERADOR_PRESTAMO)
    # A diferencia de compras/ventas, Prestamos no tiene modo manual: el
    # numerador siempre gobierna (nro_docum ni se pide en el formulario, ver
    # spec). Si la empresa tuviera "requiere_consecutivo" en False, esto
    # revienta con None -> NOT NULL, senal clara de que hay que revisar esa
    # config antes que un problema silencioso de numeracion duplicada.
    return siguiente


# Fase 1 (2026-09-17): unica formula implementada, coincide con la sembrada
# en m_formulaprestamo (FIJO_CAPITAL_ORIGINAL). Ramifica sobre `codigo` a
# proposito (ver spec: "el catalogo debe quedar realmente conectado a la
# funcion que calcula valor_cuota", a diferencia de m_costeo).
def _calcular_valor_cuota(codigo_formula: str, capital: Decimal, num_cuotas: int, tasa_pct: Decimal) -> Decimal:
    if codigo_formula == "FIJO_CAPITAL_ORIGINAL":
        return (capital / num_cuotas) + (capital * (tasa_pct / Decimal("100")))
    raise HTTPException(status_code=400, detail=f"Formula de prestamo '{codigo_formula}' no tiene calculo implementado todavia.")


def _calcular_fec_fin(fec_desembolso: date, num_cuotas: int, dias_periodicidad: int) -> date:
    return fec_desembolso + timedelta(days=dias_periodicidad * num_cuotas)


def _generar_cronograma(id_emp: int, fec_desembolso: date, num_cuotas: int, dias_periodicidad: int, valor_cuota: Decimal):
    cuotas = []
    for n in range(1, num_cuotas + 1):
        cuotas.append(models.CuotaPrestamo(
            linea=n,
            num_cuota=n,
            id_emp=id_emp,
            valor_cuota=valor_cuota,
            fec_venc=fec_desembolso + timedelta(days=dias_periodicidad * n),
            # Nace igual a valor_cuota (nada abonado todavia) - no hay tabla
            # de amortizacion real que calcular, la formula no declina con
            # el saldo (ver "Reglas de negocio" en la spec).
            saldo_cuota=valor_cuota,
        ))
    return cuotas


# De donde sale el dinero no lo decide un radio "Tipo Cuenta" separado, ni se
# confia en lo que el cliente mande como id_banco: se deriva SIEMPRE del medio
# de pago elegido (mismo criterio que "nunca se confia en un signo del
# cliente" de movimientocaja/repository_movcaja.py). Un medio de pago con
# id_banco cargado (Transferencia/Tarjeta) resuelve el banco solo; uno sin
# banco (Efectivo) exige que el formulario haya mandado id_caja.
def _resolver_caja_banco(db: Session, id_emp: int, id_mediopago: int, id_caja: int | None) -> tuple[int | None, int | None]:
    mediopago = db.query(MedioPago).filter(MedioPago.id == id_mediopago, MedioPago.id_emp == id_emp).first()
    if not mediopago:
        raise HTTPException(status_code=404, detail="Medio de pago no encontrado")

    if mediopago.id_banco is not None:
        return None, mediopago.id_banco

    if id_caja is None:
        raise HTTPException(status_code=400, detail="Selecciona la caja de la que sale el dinero.")
    return id_caja, None


def _resolver_id_moneda(db: Session, id_emp: int, id_moneda: int | None) -> int | None:
    if id_moneda is not None:
        return id_moneda
    # Autoseleccion: si la empresa tiene exactamente 1 moneda activa, se usa
    # sin pedirla en el formulario (mismo criterio que id_formula).
    monedas = db.query(Moneda.id).filter(Moneda.id_emp == id_emp, Moneda.activo == True).all()
    return monedas[0][0] if len(monedas) == 1 else None


# Crear un prestamo (originar): t_prestamos + td_prestamos via ORM, y en el
# mismo commit un CALL a sp_prestamo_desembolso que hace los 2 impactos de
# ledger (p_carteraclientes + p_movimientocajas) - ningun INSERT directo a
# esas tablas desde Python (ver feedback_data_ledger_tables_sp_only). No se
# atrapa IntegrityError/DataError aparte: se dejan pasar al manejador global,
# igual que create_compra.
def create_prestamo(db: Session, id_emp: int, obj: schema_prestamo.PrestamoCreate) -> models.Prestamo:
    periodicidad = db.query(Periodicidad).filter(Periodicidad.id == obj.id_periodicidad).first()
    if not periodicidad:
        raise HTTPException(status_code=404, detail="Periodicidad no encontrada")

    formula = db.query(FormulaPrestamo).filter(FormulaPrestamo.id == obj.id_formula).first()
    if not formula:
        raise HTTPException(status_code=404, detail="Formula de prestamo no encontrada")

    valor_cuota = _calcular_valor_cuota(formula.codigo, obj.capital, obj.num_cuotas, obj.tasa_pct)
    fec_fin = _calcular_fec_fin(obj.fec_desembolso, obj.num_cuotas, periodicidad.dias)
    id_caja, id_banco = _resolver_caja_banco(db, id_emp, obj.id_mediopago, obj.id_caja)
    nro_docum = _siguiente_nro_docum(db, id_emp)
    logs_dict = [log.model_dump() for log in obj.logs]

    bd_prestamo = models.Prestamo(
        id_emp=id_emp,
        id_cliente=obj.id_cliente,
        documento="PRESTAMO",
        nro_docum=nro_docum,
        fec_desembolso=obj.fec_desembolso,
        fec_fin=fec_fin,
        capital=obj.capital,
        num_cuotas=obj.num_cuotas,
        tasa_pct=obj.tasa_pct,
        valor_cuota=valor_cuota,
        id_caja=id_caja,
        id_banco=id_banco,
        id_mediopago=obj.id_mediopago,
        id_periodicidad=obj.id_periodicidad,
        id_formula=obj.id_formula,
        id_cobrador=obj.id_cobrador,
        id_moneda=_resolver_id_moneda(db, id_emp, obj.id_moneda),
        id_estado="ACTIVO",
        observacion=obj.observacion,
        logs=logs_dict,
        fecha_mod=obj.fecha_mod,
    )

    try:
        db.add(bd_prestamo)
        db.flush()  # asigna id_trans (nextval id_transaccion)

        for cuota in _generar_cronograma(id_emp, obj.fec_desembolso, obj.num_cuotas, periodicidad.dias, valor_cuota):
            cuota.id_trans = bd_prestamo.id_trans
            db.add(cuota)
        db.flush()

        usuario_mod = logs_dict[-1].get('usuario_mod') if logs_dict else None
        db.execute(
            text("CALL public.sp_prestamo_desembolso(:operacion, :parm_trans, :usuario)"),
            {"operacion": "N", "parm_trans": bd_prestamo.id_trans, "usuario": usuario_mod}
        )

        db.commit()
        db.refresh(bd_prestamo)
        return bd_prestamo

    except (IntegrityError, DataError):
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise TransaccionValidationError(str(e.orig) if hasattr(e, "orig") else str(e))


def _anotar_cliente_nombre(db: Session, prestamos: list):
    if not prestamos:
        return
    ids = {p.id_cliente for p in prestamos}
    nombres = dict(db.query(Cliente.id_cliente, Cliente.nom_cliente).filter(Cliente.id_cliente.in_(ids)).all())
    for p in prestamos:
        p.cliente_nombre = nombres.get(p.id_cliente)


def get_prestamo_by_id(db: Session, id_trans: int):
    prestamo = db.query(models.Prestamo).filter(models.Prestamo.id_trans == id_trans).options(
        joinedload(models.Prestamo.cuotas),
        joinedload(models.Prestamo.caja),
        joinedload(models.Prestamo.banco),
        joinedload(models.Prestamo.mediopago),
        joinedload(models.Prestamo.periodicidad),
        joinedload(models.Prestamo.formula),
        joinedload(models.Prestamo.cobrador),
        joinedload(models.Prestamo.moneda),
    ).first()
    if prestamo:
        _anotar_cliente_nombre(db, [prestamo])
    return prestamo


def get_prestamos_paginated(db: Session, page: int, size: int, id_emp: int, texto: str = None):
    query = db.query(models.Prestamo).filter(models.Prestamo.id_emp == id_emp)

    if texto:
        patron = f"%{texto}%"
        query = query \
            .join(Cliente, Cliente.id_cliente == models.Prestamo.id_cliente) \
            .filter(
                or_(
                    cast(models.Prestamo.nro_docum, String).ilike(patron),
                    Cliente.nom_cliente.ilike(patron)
                )
            )

    total_records = query.count()

    offset = page * size
    items = query.order_by(desc(models.Prestamo.fecha_mod)).offset(offset).limit(size).all()
    _anotar_cliente_nombre(db, items)

    total_pages = (total_records + size - 1) // size

    return {
        "content": items,
        "totalElements": total_records,
        "totalPages": total_pages,
        "number": page,
        "size": size
    }
