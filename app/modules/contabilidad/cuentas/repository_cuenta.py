from sqlalchemy import or_
from sqlalchemy.orm import Session
from app.modules.contabilidad.common import limitar_logs, ahora, recalcular_niveles
from app.modules.contabilidad.auxiliares import model_auxiliar
from app.modules.contabilidad.common import validar_padre, error_validacion, obtener_en_empresa, tiene_hijos
from app.modules.contabilidad.auxiliares import model_auxiliar
from app.modules.contabilidad.rubros import model_rubro
from app.modules.contabilidad.confcontable.model_confcontable import ConfContable
from . import model_cuenta, schema_cuenta

Modelo = model_cuenta.CuentaContable


def _validar(db: Session, obj: schema_cuenta.CuentaContableCreate, id_emp: int, id_actual: int = None) -> dict:
    """Reglas de negocio del catalogo. Devuelve valores derivados (ej. nivel) para guardar."""
    padre = validar_padre(db, model_cuenta.CuentaContable, id_emp, obj.id_padre, id_actual, "La cuenta padre")
    if padre is not None:
        if padre.imputable:
            raise error_validacion("La cuenta padre es imputable: una cuenta que recibe movimiento no puede tener subcuentas.")
        if obj.codigo == padre.codigo or not obj.codigo.startswith(padre.codigo):
            raise error_validacion(f"El codigo debe comenzar por el codigo de la cuenta padre ({padre.codigo}).")
    if obj.imputable:
        if obj.id_auxiliar is None:
            raise error_validacion("Una cuenta imputable debe tener auxiliar.")
        obtener_en_empresa(db, model_auxiliar.AuxiliarContable, id_emp, obj.id_auxiliar, "El auxiliar", solo_activos=True)
    else:
        if obj.id_auxiliar is not None:
            raise error_validacion("Una cuenta agrupadora no lleva auxiliar.")
        obj.exige_centro_costo = None
        obj.exige_negocio = None
    obtener_en_empresa(db, model_rubro.Rubro, id_emp, obj.id_rubro, "El rubro")
    if id_actual is not None:
        actual = db.query(model_cuenta.CuentaContable).filter(
            model_cuenta.CuentaContable.id == id_actual, model_cuenta.CuentaContable.id_emp == id_emp).first()
        if tiene_hijos(db, model_cuenta.CuentaContable, id_emp, id_actual):
            if obj.imputable:
                raise error_validacion("Una cuenta con subcuentas no puede ser imputable.")
            if actual is not None and actual.codigo != obj.codigo:
                raise error_validacion("No se puede cambiar el codigo de una cuenta que tiene subcuentas.")
    return {"nivel": (padre.nivel + 1) if padre is not None else 1}


def get_paginated(db: Session, page: int, size: int, id_emp: int, texto: str = None):
    query = db.query(Modelo).filter(Modelo.id_emp == id_emp)
    if texto:
        patron = f"%{texto}%"
        query = query.filter(or_(Modelo.codigo.ilike(patron), Modelo.nombre.ilike(patron)))
    total = query.count()
    items = query.order_by(Modelo.codigo).offset(page * size).limit(size).all()

    # Codigo del auxiliar de cada cuenta de la pagina (una sola consulta, sin N+1)
    ids_aux = {i.id_auxiliar for i in items if i.id_auxiliar}
    codigos = {}
    if ids_aux:
        codigos = {a.id: a.codigo for a in db.query(model_auxiliar.AuxiliarContable).filter(
            model_auxiliar.AuxiliarContable.id_emp == id_emp,
            model_auxiliar.AuxiliarContable.id.in_(ids_aux)).all()}
    for item in items:
        item.cod_auxiliar = codigos.get(item.id_auxiliar)

    return {
        "content": items,
        "totalElements": total,
        "totalPages": (total + size - 1) // size,
        "number": page,
        "size": size
    }


def get_one(db: Session, id_registro: int, id_emp: int):
    return db.query(Modelo).filter(Modelo.id == id_registro, Modelo.id_emp == id_emp).first()


def get_combo(db: Session, id_emp: int, solo_imputables: bool = False):
    query = db.query(Modelo).filter(Modelo.id_emp == id_emp, Modelo.activo == True)
    if solo_imputables:
        query = query.filter(model_cuenta.CuentaContable.imputable == True)
    items = query.order_by(Modelo.codigo).all()

    # Contexto de cada cuenta (auxiliar y rubro) en dos consultas, sin N+1
    auxiliares = {a.id: a for a in db.query(model_auxiliar.AuxiliarContable).filter(
        model_auxiliar.AuxiliarContable.id_emp == id_emp).all()}
    rubros = {r.id: r.nombre for r in db.query(model_rubro.Rubro).filter(model_rubro.Rubro.id_emp == id_emp).all()}
    conf = db.query(ConfContable).filter(ConfContable.id_emp == id_emp).first()
    usa_cc = bool(conf and conf.usa_centro_costo)
    usa_neg = bool(conf and conf.usa_negocio)
    for item in items:
        aux = auxiliares.get(item.id_auxiliar)
        item.cod_auxiliar = aux.codigo if aux else None
        item.nom_auxiliar = aux.nombre if aux else None
        item.tipo_auxiliar = aux.tipo if aux else None
        item.es_disponible = bool(aux.es_disponible) if aux else False
        item.es_conciliable = bool(aux.es_conciliable) if aux else False
        item.nom_rubro = rubros.get(item.id_rubro)
        # Exigencias efectivas (spec comprobante-manual 4.4): la cuenta solo sobreescribe CC y negocio
        item.exige_tercero = bool(aux and aux.analiza_titular)
        item.tipo_titular = aux.tipo_titular if aux and aux.analiza_titular else None
        item.exige_documento = bool(aux and aux.analiza_documento)
        item.exige_vencimiento = bool(aux and aux.analiza_vencimiento)
        # Atributos con otro nombre: exige_centro_costo / exige_negocio son columnas mapeadas de la cuenta
        # (nullable = "hereda del auxiliar") y no deben tocarse aqui
        item.requiere_centro_costo = usa_cc and bool(
            item.exige_centro_costo if item.exige_centro_costo is not None else (aux.exige_centro_costo if aux else False))
        item.requiere_negocio = usa_neg and bool(
            item.exige_negocio if item.exige_negocio is not None else (aux.exige_negocio if aux else False))
    return items


def create(db: Session, obj: schema_cuenta.CuentaContableCreate, id_emp: int):
    derivados = _validar(db, obj, id_emp)
    db_obj = Modelo(
        id_emp=id_emp,
        codigo=obj.codigo,
        nombre=obj.nombre,
        id_padre=obj.id_padre,
        tipo=obj.tipo,
        naturaleza=obj.naturaleza,
        imputable=obj.imputable,
        id_auxiliar=obj.id_auxiliar,
        exige_centro_costo=obj.exige_centro_costo,
        exige_negocio=obj.exige_negocio,
        id_rubro=obj.id_rubro,
        cod_niif=obj.cod_niif,
        activo=obj.activo,
        logs=limitar_logs([log.model_dump() for log in obj.logs]),
        fecha_mod=obj.fecha_mod or ahora(),
        **derivados
    )
    db.add(db_obj)
    db.commit()
    db.refresh(db_obj)
    return db_obj


def update(db: Session, id_registro: int, id_emp: int, obj: schema_cuenta.CuentaContableCreate):
    db_obj = get_one(db, id_registro, id_emp)
    if db_obj is None:
        return None
    derivados = _validar(db, obj, id_emp, id_actual=id_registro)
    db_obj.codigo = obj.codigo
    db_obj.nombre = obj.nombre
    db_obj.id_padre = obj.id_padre
    db_obj.tipo = obj.tipo
    db_obj.naturaleza = obj.naturaleza
    db_obj.imputable = obj.imputable
    db_obj.id_auxiliar = obj.id_auxiliar
    db_obj.exige_centro_costo = obj.exige_centro_costo
    db_obj.exige_negocio = obj.exige_negocio
    db_obj.id_rubro = obj.id_rubro
    db_obj.cod_niif = obj.cod_niif
    db_obj.activo = obj.activo
    db_obj.logs = limitar_logs([log.model_dump() for log in obj.logs])
    db_obj.fecha_mod = obj.fecha_mod or ahora()
    for campo, valor in derivados.items():
        setattr(db_obj, campo, valor)

    # Si cambio el padre, los descendientes cambian de nivel
    recalcular_niveles(db, model_cuenta.CuentaContable, id_emp, db_obj.id, db_obj.nivel)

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
