from sqlalchemy import or_
from sqlalchemy.orm import Session
from app.modules.contabilidad.common import limitar_logs, ahora
from app.modules.contabilidad.common import validar_padre, error_validacion
from . import model_rubro, schema_rubro

Modelo = model_rubro.Rubro


def _validar(db: Session, obj: schema_rubro.RubroCreate, id_emp: int, id_actual: int = None) -> dict:
    """Reglas de negocio del catalogo. Devuelve valores derivados (ej. nivel) para guardar."""
    padre = validar_padre(db, model_rubro.Rubro, id_emp, obj.id_padre, id_actual, "El rubro padre")
    if padre is not None and padre.estado != obj.estado:
        raise error_validacion("El rubro y su padre deben ser del mismo estado financiero (balance o resultados).")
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


def create(db: Session, obj: schema_rubro.RubroCreate, id_emp: int):
    derivados = _validar(db, obj, id_emp)
    db_obj = Modelo(
        id_emp=id_emp,
        codigo=obj.codigo,
        nombre=obj.nombre,
        id_padre=obj.id_padre,
        estado=obj.estado,
        orden=obj.orden,
        signo_presentacion=obj.signo_presentacion,
        activo=obj.activo,
        logs=limitar_logs([log.model_dump() for log in obj.logs]),
        fecha_mod=obj.fecha_mod or ahora(),
        **derivados
    )
    db.add(db_obj)
    db.commit()
    db.refresh(db_obj)
    return db_obj


def update(db: Session, id_registro: int, id_emp: int, obj: schema_rubro.RubroCreate):
    db_obj = get_one(db, id_registro, id_emp)
    if db_obj is None:
        return None
    derivados = _validar(db, obj, id_emp, id_actual=id_registro)
    db_obj.codigo = obj.codigo
    db_obj.nombre = obj.nombre
    db_obj.id_padre = obj.id_padre
    db_obj.estado = obj.estado
    db_obj.orden = obj.orden
    db_obj.signo_presentacion = obj.signo_presentacion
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
