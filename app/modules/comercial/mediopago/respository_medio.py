from app.modules.contabilidad.common import validar_cuenta_imputable
from sqlalchemy import desc, or_
from sqlalchemy.orm import Session, joinedload
from . import model_medio , schema_medio
from app.modules.comercial.mediopago import model_medio

MAX_LOGS_AUDITORIA = 10

def _limitar_logs(logs: list) -> list:
    return logs[-MAX_LOGS_AUDITORIA:] if logs else logs

# Obtener todas las bodegas ordenadas de mayor a menor
def get_medios_pago(db: Session, id_emp: int):
    return db.query(model_medio.MedioPago)\
        .filter(model_medio.MedioPago.id_emp == id_emp, model_medio.MedioPago.es_credito.is_(False))\
        .options(joinedload(model_medio.MedioPago.banco))\
        .order_by(model_medio.MedioPago.orden).all()

#Paginacion (filtrada por empresa, a diferencia del combo de arriba que es global)
def get_medios_pago_paginated(db: Session, page: int, size: int, idempresa: int, texto: str = None):
    query = db.query(model_medio.MedioPago).filter(model_medio.MedioPago.id_emp == idempresa)

    if texto:
        patron = f"%{texto}%"
        query = query.filter(model_medio.MedioPago.tipo.ilike(patron))

    total_records = query.count()

    offset = page * size
    items = query\
        .options(joinedload(model_medio.MedioPago.banco))\
        .order_by(desc(model_medio.MedioPago.fecha_mod))\
        .offset(offset)\
        .limit(size)\
        .all()

    total_pages = (total_records + size - 1) // size

    return {
        "content": items,
        "totalElements": total_records,
        "totalPages": total_pages,
        "number": page,
        "size": size
    }

# Obtener un medio de pago por ID
def get_medio_pago_by_id(db: Session, id: int):
    return db.query(model_medio.MedioPago).filter(model_medio.MedioPago.id == id).options(
        joinedload(model_medio.MedioPago.banco)
    ).first()

# Crear un medio de pago
def create_medio_pago(db: Session, obj: schema_medio.MedioPagoCreate):
    validar_cuenta_imputable(db, obj.id_emp, obj.id_cuenta, "La cuenta contable del medio de pago")
    db_medio = model_medio.MedioPago(
        id_emp=obj.id_emp,
        tipo=obj.tipo,
        orden=obj.orden,
        id_banco=obj.id_banco,
        cod_dian=obj.cod_dian,
        id_cuenta=obj.id_cuenta,
        logs=_limitar_logs([log.model_dump() for log in obj.logs] if obj.logs else []),
        fecha_mod=obj.fecha_mod
    )
    db.add(db_medio)
    db.commit()
    db.refresh(db_medio)
    return db_medio

# Actualizar un medio de pago
def update_medio_pago(db: Session, id: int, obj: schema_medio.MedioPagoCreate):
    validar_cuenta_imputable(db, obj.id_emp, obj.id_cuenta, "La cuenta contable del medio de pago")
    db_medio = db.query(model_medio.MedioPago).filter(model_medio.MedioPago.id == id).first()
    if not db_medio:
        return None

    db_medio.tipo = obj.tipo
    db_medio.orden = obj.orden
    # El medio de credito nunca liquida en un banco
    db_medio.id_banco = None if db_medio.es_credito else obj.id_banco
    db_medio.cod_dian = obj.cod_dian
    db_medio.id_cuenta = obj.id_cuenta
    db_medio.logs = _limitar_logs([log.model_dump() for log in obj.logs] if obj.logs else [])
    db_medio.fecha_mod = obj.fecha_mod

    db.commit()
    db.refresh(db_medio)
    return db_medio

# Eliminar un medio de pago
def delete_medio_pago(db: Session, id: int):
    db_medio = db.query(model_medio.MedioPago).filter(model_medio.MedioPago.id == id).first()
    if not db_medio:
        return None

    db.delete(db_medio)
    db.commit()
    return db_medio
