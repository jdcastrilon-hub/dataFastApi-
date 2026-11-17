from sqlalchemy import or_
from sqlalchemy.orm import Session
from app.modules.contabilidad.common import limitar_logs, ahora
from app.modules.contabilidad.common import error_validacion
from . import model_auxiliar, schema_auxiliar

Modelo = model_auxiliar.AuxiliarContable


def _validar(db: Session, obj: schema_auxiliar.AuxiliarContableCreate, id_emp: int, id_actual: int = None) -> dict:
    """Reglas de negocio del catalogo. Devuelve valores derivados (ej. nivel) para guardar."""
    if obj.analiza_vencimiento and not obj.analiza_documento:
        raise error_validacion("Si el auxiliar analiza vencimiento, debe analizar documento.")
    if obj.analiza_documento and not obj.analiza_titular:
        raise error_validacion("Si el auxiliar analiza documento, debe analizar titular.")
    if obj.analiza_titular and not obj.tipo_titular:
        raise error_validacion("Indica el tipo de titular que analiza el auxiliar.")
    if not obj.analiza_titular:
        obj.tipo_titular = None
    return {}


def get_paginated(db: Session, page: int, size: int, id_emp: int, texto: str = None):
    query = db.query(Modelo).filter(Modelo.id_emp == id_emp)
    if texto:
        patron = f"%{texto}%"
        query = query.filter(or_(Modelo.codigo.ilike(patron), Modelo.nombre.ilike(patron)))
    total = query.count()
    items = query.order_by(Modelo.codigo).offset(page * size).limit(size).all()

    return {
        "content": items,
        "totalElements": total,
        "totalPages": (total + size - 1) // size,
        "number": page,
        "size": size
    }


def get_one(db: Session, id_registro: int, id_emp: int):
    return db.query(Modelo).filter(Modelo.id == id_registro, Modelo.id_emp == id_emp).first()


def get_combo(db: Session, id_emp: int):
    query = db.query(Modelo).filter(Modelo.id_emp == id_emp, Modelo.activo == True)
    return query.order_by(Modelo.codigo).all()


def create(db: Session, obj: schema_auxiliar.AuxiliarContableCreate, id_emp: int):
    derivados = _validar(db, obj, id_emp)
    db_obj = Modelo(
        id_emp=id_emp,
        codigo=obj.codigo,
        nombre=obj.nombre,
        tipo=obj.tipo,
        analiza_titular=obj.analiza_titular,
        tipo_titular=obj.tipo_titular,
        analiza_documento=obj.analiza_documento,
        analiza_vencimiento=obj.analiza_vencimiento,
        signo=obj.signo,
        es_disponible=obj.es_disponible,
        es_conciliable=obj.es_conciliable,
        exige_centro_costo=obj.exige_centro_costo,
        exige_negocio=obj.exige_negocio,
        activo=obj.activo,
        logs=limitar_logs([log.model_dump() for log in obj.logs]),
        fecha_mod=obj.fecha_mod or ahora(),
        **derivados
    )
    db.add(db_obj)
    db.commit()
    db.refresh(db_obj)
    return db_obj


def update(db: Session, id_registro: int, id_emp: int, obj: schema_auxiliar.AuxiliarContableCreate):
    db_obj = get_one(db, id_registro, id_emp)
    if db_obj is None:
        return None
    derivados = _validar(db, obj, id_emp, id_actual=id_registro)
    db_obj.codigo = obj.codigo
    db_obj.nombre = obj.nombre
    db_obj.tipo = obj.tipo
    db_obj.analiza_titular = obj.analiza_titular
    db_obj.tipo_titular = obj.tipo_titular
    db_obj.analiza_documento = obj.analiza_documento
    db_obj.analiza_vencimiento = obj.analiza_vencimiento
    db_obj.signo = obj.signo
    db_obj.es_disponible = obj.es_disponible
    db_obj.es_conciliable = obj.es_conciliable
    db_obj.exige_centro_costo = obj.exige_centro_costo
    db_obj.exige_negocio = obj.exige_negocio
    db_obj.activo = obj.activo
    db_obj.logs = limitar_logs([log.model_dump() for log in obj.logs])
    db_obj.fecha_mod = obj.fecha_mod or ahora()
    for campo, valor in derivados.items():
        setattr(db_obj, campo, valor)

    db.commit()
    db.refresh(db_obj)
    return db_obj


def delete(db: Session, id_registro: int, id_emp: int):
    db_obj = get_one(db, id_registro, id_emp)
    if db_obj is None:
        return None
    db.delete(db_obj)
    db.commit()
    return db_obj
