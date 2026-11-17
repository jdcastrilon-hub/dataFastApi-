from sqlalchemy import or_
from sqlalchemy.orm import Session
from app.modules.contabilidad.common import limitar_logs, ahora, recalcular_niveles
from app.modules.contabilidad.common import validar_padre, error_validacion, obtener_en_empresa, tiene_hijos
from app.modules.core.sucursales.model_sucursal import Sucursal
from . import model_centrocosto, schema_centrocosto

Modelo = model_centrocosto.CentroCosto


def _validar(db: Session, obj: schema_centrocosto.CentroCostoCreate, id_emp: int, id_actual: int = None) -> dict:
    """Reglas de negocio del catalogo. Devuelve valores derivados (ej. nivel) para guardar."""
    padre = validar_padre(db, model_centrocosto.CentroCosto, id_emp, obj.id_padre, id_actual, "El centro de costo padre")
    if padre is not None and padre.imputable:
        raise error_validacion("El centro de costo padre es imputable: no puede tener subcentros.")
    if obj.id_sucursal is not None:
        obtener_en_empresa(db, Sucursal, id_emp, obj.id_sucursal, "La sucursal", solo_activos=True)
    if id_actual is not None and obj.imputable and tiene_hijos(db, model_centrocosto.CentroCosto, id_emp, id_actual):
        raise error_validacion("Un centro de costo con subcentros no puede ser imputable.")
    return {"nivel": (padre.nivel + 1) if padre is not None else 1}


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


def create(db: Session, obj: schema_centrocosto.CentroCostoCreate, id_emp: int):
    derivados = _validar(db, obj, id_emp)
    db_obj = Modelo(
        id_emp=id_emp,
        codigo=obj.codigo,
        nombre=obj.nombre,
        id_padre=obj.id_padre,
        imputable=obj.imputable,
        id_sucursal=obj.id_sucursal,
        activo=obj.activo,
        logs=limitar_logs([log.model_dump() for log in obj.logs]),
        fecha_mod=obj.fecha_mod or ahora(),
        **derivados
    )
    db.add(db_obj)
    db.commit()
    db.refresh(db_obj)
    return db_obj


def update(db: Session, id_registro: int, id_emp: int, obj: schema_centrocosto.CentroCostoCreate):
    db_obj = get_one(db, id_registro, id_emp)
    if db_obj is None:
        return None
    derivados = _validar(db, obj, id_emp, id_actual=id_registro)
    db_obj.codigo = obj.codigo
    db_obj.nombre = obj.nombre
    db_obj.id_padre = obj.id_padre
    db_obj.imputable = obj.imputable
    db_obj.id_sucursal = obj.id_sucursal
    db_obj.activo = obj.activo
    db_obj.logs = limitar_logs([log.model_dump() for log in obj.logs])
    db_obj.fecha_mod = obj.fecha_mod or ahora()
    for campo, valor in derivados.items():
        setattr(db_obj, campo, valor)

    # Si cambio el padre, los descendientes cambian de nivel
    recalcular_niveles(db, model_centrocosto.CentroCosto, id_emp, db_obj.id, db_obj.nivel)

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
