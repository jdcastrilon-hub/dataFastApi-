from sqlalchemy import or_
from sqlalchemy.orm import Session
from app.modules.contabilidad.common import limitar_logs, ahora
from app.modules.contabilidad.common import error_validacion, obtener_en_empresa
from app.modules.contabilidad.cuentas import model_cuenta
from . import model_grupocontable, schema_grupocontable

Modelo = model_grupocontable.GrupoContable


def _validar(db: Session, obj: schema_grupocontable.GrupoContableCreate, id_emp: int, id_actual: int = None) -> dict:
    """Reglas de negocio del catalogo. Devuelve valores derivados (ej. nivel) para guardar."""
    for campo, etiqueta in (
            ("id_cuenta_inventario", "La cuenta de inventario"), ("id_cuenta_ingreso", "La cuenta de ingreso"),
            ("id_cuenta_costo", "La cuenta de costo"), ("id_cuenta_devolucion_venta", "La cuenta de devolucion en ventas"),
            ("id_cuenta_gasto", "La cuenta de gasto")):
        cuenta = obtener_en_empresa(db, model_cuenta.CuentaContable, id_emp, getattr(obj, campo), etiqueta, solo_activos=True)
        if cuenta is not None and not cuenta.imputable:
            raise error_validacion(f"{etiqueta} debe ser imputable (una cuenta que reciba movimiento).")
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


def create(db: Session, obj: schema_grupocontable.GrupoContableCreate, id_emp: int):
    derivados = _validar(db, obj, id_emp)
    db_obj = Modelo(
        id_emp=id_emp,
        codigo=obj.codigo,
        nombre=obj.nombre,
        id_cuenta_inventario=obj.id_cuenta_inventario,
        id_cuenta_ingreso=obj.id_cuenta_ingreso,
        id_cuenta_costo=obj.id_cuenta_costo,
        id_cuenta_devolucion_venta=obj.id_cuenta_devolucion_venta,
        id_cuenta_gasto=obj.id_cuenta_gasto,
        activo=obj.activo,
        logs=limitar_logs([log.model_dump() for log in obj.logs]),
        fecha_mod=obj.fecha_mod or ahora(),
        **derivados
    )
    db.add(db_obj)
    db.commit()
    db.refresh(db_obj)
    return db_obj


def update(db: Session, id_registro: int, id_emp: int, obj: schema_grupocontable.GrupoContableCreate):
    db_obj = get_one(db, id_registro, id_emp)
    if db_obj is None:
        return None
    derivados = _validar(db, obj, id_emp, id_actual=id_registro)
    db_obj.codigo = obj.codigo
    db_obj.nombre = obj.nombre
    db_obj.id_cuenta_inventario = obj.id_cuenta_inventario
    db_obj.id_cuenta_ingreso = obj.id_cuenta_ingreso
    db_obj.id_cuenta_costo = obj.id_cuenta_costo
    db_obj.id_cuenta_devolucion_venta = obj.id_cuenta_devolucion_venta
    db_obj.id_cuenta_gasto = obj.id_cuenta_gasto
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
