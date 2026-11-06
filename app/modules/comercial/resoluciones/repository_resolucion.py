from datetime import date, datetime
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import desc, or_, text
from sqlalchemy.orm import Session, joinedload

from app.modules.core.sucursales.model_sucursal import Sucursal
from . import model_resolucion as models, schema_resolucion as schemas

MAX_LOGS_AUDITORIA = 10
RANGO_MAXIMO = 2147483647

# Una resolucion con documentos emitidos solo admite activar/desactivar: estos campos
# definen la autorizacion y no se pueden tocar despues de usarla.
CAMPOS_BLOQUEADOS_SI_USADA = (
    "id_sucursal", "clase_docum", "prefijo", "nro_resolucion", "fecha_resolucion",
    "vigencia_desde", "vigencia_hasta", "rango_desde", "rango_hasta",
)

# La fecha de vigencia se evalua en la BD con la zona horaria del negocio, no con la del servidor.
HOY_BOGOTA_SQL = "(now() AT TIME ZONE 'America/Bogota')::date"


def _limitar_logs(logs: list) -> list:
    return logs[-MAX_LOGS_AUDITORIA:] if logs else logs


def _fmt(fecha: date) -> str:
    return fecha.strftime("%d/%m/%Y")


def _hoy(db: Session) -> date:
    return db.execute(text(f"SELECT {HOY_BOGOTA_SQL}")).scalar()


def _motivo_bloqueo(res: models.Resolucion, hoy: date) -> Optional[str]:
    """Por que hoy no se puede emitir con esta resolucion (None si se puede)."""
    if not res.activo:
        return f"La resolución {res.prefijo} está inactiva."
    if res.vigencia_desde and hoy < res.vigencia_desde:
        return f"La resolución {res.prefijo} aún no está vigente (desde el {_fmt(res.vigencia_desde)})."
    if res.vigencia_hasta and hoy > res.vigencia_hasta:
        return f"La resolución {res.prefijo} venció el {_fmt(res.vigencia_hasta)}."
    if res.rango_hasta is not None and res.ultimo_numero >= res.rango_hasta:
        return f"La resolución {res.prefijo} se agotó (rango autorizado hasta {res.rango_hasta})."
    return None


def get_resolucion_by_id(db: Session, id_resolucion: int, id_emp: int):
    return db.query(models.Resolucion)\
        .options(joinedload(models.Resolucion.sucursal))\
        .filter(models.Resolucion.id == id_resolucion, models.Resolucion.id_emp == id_emp)\
        .first()


def get_resoluciones_paginated(db: Session, page: int, size: int, id_emp: int, texto: str = None):
    query = db.query(models.Resolucion).filter(models.Resolucion.id_emp == id_emp)

    if texto:
        patron = f"%{texto}%"
        query = query.filter(or_(
            models.Resolucion.prefijo.ilike(patron),
            models.Resolucion.nro_resolucion.ilike(patron)))

    total_records = query.count()
    items = query\
        .options(joinedload(models.Resolucion.sucursal))\
        .order_by(desc(models.Resolucion.activo), models.Resolucion.clase_docum, models.Resolucion.prefijo)\
        .offset(page * size)\
        .limit(size)\
        .all()

    return {
        "content": items,
        "totalElements": total_records,
        "totalPages": (total_records + size - 1) // size,
        "number": page,
        "size": size
    }


def get_resoluciones_combo(db: Session, id_emp: int, clase: str, id_sucursal: Optional[int] = None):
    """Resoluciones activas de una clase, de toda la empresa o de la sucursal indicada."""
    query = db.query(models.Resolucion).filter(
        models.Resolucion.id_emp == id_emp,
        models.Resolucion.clase_docum == clase,
        models.Resolucion.activo.is_(True))
    if id_sucursal is not None:
        query = query.filter(or_(
            models.Resolucion.id_sucursal.is_(None),
            models.Resolucion.id_sucursal == id_sucursal))
    return query.order_by(models.Resolucion.prefijo).all()


def es_usada(db: Session, id_resolucion: int) -> bool:
    """True si ya hay documentos emitidos con esta resolucion."""
    return bool(db.execute(text("""
        SELECT EXISTS (SELECT 1 FROM t_facturas WHERE id_resolucion = :id)
            OR EXISTS (SELECT 1 FROM t_notafactura WHERE id_resolucion = :id)
    """), {"id": id_resolucion}).scalar())


def _tiene_documentos_venta(db: Session, id_resolucion: int) -> bool:
    return bool(db.execute(
        text("SELECT EXISTS (SELECT 1 FROM m_documventas WHERE id_resolucion = :id)"),
        {"id": id_resolucion}).scalar())


def _validar_sucursal(db: Session, id_emp: int, id_sucursal: Optional[int]) -> None:
    if id_sucursal is None:
        return
    existe = db.query(Sucursal.id).filter(Sucursal.id == id_sucursal, Sucursal.id_emp == id_emp).first()
    if not existe:
        raise HTTPException(status_code=400, detail="La sucursal seleccionada no pertenece a la empresa activa.")


def _validar_solape(db: Session, id_emp: int, obj: schemas.ResolucionCreate, id_excluir: Optional[int]) -> None:
    """No pueden coexistir dos resoluciones activas de la misma empresa y clase con el
    mismo prefijo y rangos que se solapen (sin rango = sin tope). El numero
    prefijo+consecutivo es unico por empresa, sin importar la sucursal."""
    if not obj.activo:
        return
    desde = obj.rango_desde if obj.rango_desde is not None else 1
    hasta = obj.rango_hasta if obj.rango_hasta is not None else RANGO_MAXIMO

    otras = db.query(models.Resolucion).filter(
        models.Resolucion.id_emp == id_emp,
        models.Resolucion.clase_docum == obj.clase_docum,
        models.Resolucion.prefijo == obj.prefijo,
        models.Resolucion.activo.is_(True))
    if id_excluir is not None:
        otras = otras.filter(models.Resolucion.id != id_excluir)

    for otra in otras.all():
        otra_desde = otra.rango_desde if otra.rango_desde is not None else 1
        otra_hasta = otra.rango_hasta if otra.rango_hasta is not None else RANGO_MAXIMO
        if desde <= otra_hasta and otra_desde <= hasta:
            raise HTTPException(
                status_code=400,
                detail=f"Ya existe una resolución activa con el prefijo '{obj.prefijo}' "
                       f"cuyo rango se solapa. Desactívala o ajusta el rango.")


def create_resolucion(db: Session, obj: schemas.ResolucionCreate, id_emp: int):
    _validar_sucursal(db, id_emp, obj.id_sucursal)
    _validar_solape(db, id_emp, obj, None)

    # "Siguiente numero" solo se define al crear: por defecto el inicio del rango (o 1).
    siguiente = obj.siguiente_numero if obj.siguiente_numero is not None else (obj.rango_desde or 1)
    if siguiente < 1:
        raise HTTPException(status_code=400, detail="El siguiente número debe ser mayor o igual a 1.")
    if obj.rango_desde is not None and not (obj.rango_desde <= siguiente <= obj.rango_hasta):
        raise HTTPException(
            status_code=400,
            detail=f"El siguiente número debe estar dentro del rango autorizado "
                   f"({obj.rango_desde} a {obj.rango_hasta}).")

    db_resolucion = models.Resolucion(
        id_emp=id_emp,
        id_sucursal=obj.id_sucursal,
        clase_docum=obj.clase_docum,
        prefijo=obj.prefijo,
        nro_resolucion=obj.nro_resolucion,
        fecha_resolucion=obj.fecha_resolucion,
        vigencia_desde=obj.vigencia_desde,
        vigencia_hasta=obj.vigencia_hasta,
        rango_desde=obj.rango_desde,
        rango_hasta=obj.rango_hasta,
        ultimo_numero=siguiente - 1,
        id_externo=obj.id_externo,
        activo=obj.activo,
        logs=_limitar_logs([log.model_dump() for log in obj.logs]),
        fecha_mod=obj.fecha_mod or datetime.utcnow()
    )
    db.add(db_resolucion)
    db.commit()
    db.refresh(db_resolucion)
    return db_resolucion


def update_resolucion(db: Session, db_resolucion: models.Resolucion, obj: schemas.ResolucionCreate):
    if es_usada(db, db_resolucion.id):
        cambios = [c for c in CAMPOS_BLOQUEADOS_SI_USADA if getattr(db_resolucion, c) != getattr(obj, c)]
        if cambios:
            raise HTTPException(
                status_code=400,
                detail="La resolución ya tiene documentos emitidos: solo se puede activar o desactivar.")
    else:
        _validar_sucursal(db, db_resolucion.id_emp, obj.id_sucursal)
        if (obj.clase_docum != db_resolucion.clase_docum or obj.id_sucursal != db_resolucion.id_sucursal) \
                and _tiene_documentos_venta(db, db_resolucion.id):
            raise HTTPException(
                status_code=400,
                detail="Hay documentos de venta configurados con esta resolución: "
                       "no se puede cambiar su clase ni su sucursal.")
        # El consecutivo no se edita: el nuevo rango debe seguir conteniendo el siguiente numero.
        if obj.rango_desde is not None and not (
                obj.rango_desde - 1 <= db_resolucion.ultimo_numero <= obj.rango_hasta):
            raise HTTPException(
                status_code=400,
                detail=f"El rango no incluye el siguiente número actual ({db_resolucion.siguiente_numero}). "
                       f"El consecutivo solo se define al crear la resolución.")
        db_resolucion.id_sucursal = obj.id_sucursal
        db_resolucion.clase_docum = obj.clase_docum
        db_resolucion.prefijo = obj.prefijo
        db_resolucion.nro_resolucion = obj.nro_resolucion
        db_resolucion.fecha_resolucion = obj.fecha_resolucion
        db_resolucion.vigencia_desde = obj.vigencia_desde
        db_resolucion.vigencia_hasta = obj.vigencia_hasta
        db_resolucion.rango_desde = obj.rango_desde
        db_resolucion.rango_hasta = obj.rango_hasta
        # La serie de los documentos de venta es el prefijo de su resolucion
        db.execute(
            text("UPDATE m_documventas SET serie_docum = :prefijo WHERE id_resolucion = :id"),
            {"prefijo": obj.prefijo, "id": db_resolucion.id})

    _validar_solape(db, db_resolucion.id_emp, obj, db_resolucion.id)
    # El enlace con el proveedor se puede cambiar siempre (no define la autorizacion).
    db_resolucion.id_externo = obj.id_externo
    db_resolucion.activo = obj.activo
    db_resolucion.logs = _limitar_logs([log.model_dump() for log in obj.logs])
    db_resolucion.fecha_mod = obj.fecha_mod or datetime.utcnow()

    db.commit()
    db.refresh(db_resolucion)
    return db_resolucion


def delete_resolucion(db: Session, db_resolucion: models.Resolucion):
    if es_usada(db, db_resolucion.id):
        raise HTTPException(
            status_code=400, detail="No se puede eliminar: la resolución ya tiene documentos emitidos.")
    if _tiene_documentos_venta(db, db_resolucion.id):
        raise HTTPException(
            status_code=400,
            detail="No se puede eliminar: hay documentos de venta configurados con esta resolución.")
    db.delete(db_resolucion)
    db.commit()


def previsualizar_numero(db: Session, id_resolucion: int, id_emp: int) -> schemas.ResolucionPreview:
    """Siguiente numero tentativo, SIN consumirlo (otra venta puede tomarlo antes de guardar)."""
    res = get_resolucion_by_id(db, id_resolucion, id_emp)
    if res is None:
        raise HTTPException(status_code=400, detail="La resolución no existe para esta empresa.")
    motivo = _motivo_bloqueo(res, _hoy(db))
    return schemas.ResolucionPreview(
        id=res.id, prefijo=res.prefijo, siguiente_numero=res.siguiente_numero,
        restantes=res.restantes, disponible=motivo is None, motivo=motivo)


def tomar_numero(db: Session, id_resolucion: int, id_emp: int) -> tuple[str, int]:
    """Toma el siguiente consecutivo de la resolucion y devuelve (prefijo, numero).

    NO hace commit: el UPDATE queda dentro de la transaccion del documento que lo
    pidio, asi que si el guardado falla el rollback devuelve el contador y no queda
    hueco en la numeracion. El UPDATE bloquea solo la fila de esta resolucion hasta
    el commit/rollback, por lo que dos documentos de la misma resolucion se esperan
    entre si (por diseño) y resoluciones distintas no se bloquean."""
    fila = db.execute(text(f"""
        UPDATE m_resoluciones SET ultimo_numero = ultimo_numero + 1
        WHERE id = :id AND id_emp = :id_emp AND activo
          AND (rango_hasta IS NULL OR ultimo_numero < rango_hasta)
          AND (vigencia_desde IS NULL OR vigencia_desde <= {HOY_BOGOTA_SQL})
          AND (vigencia_hasta IS NULL OR vigencia_hasta >= {HOY_BOGOTA_SQL})
        RETURNING prefijo, ultimo_numero
    """), {"id": id_resolucion, "id_emp": id_emp}).first()
    if fila:
        return fila.prefijo, fila.ultimo_numero

    # No se pudo: se averigua por que para dar un mensaje especifico.
    res = db.query(models.Resolucion).filter(
        models.Resolucion.id == id_resolucion, models.Resolucion.id_emp == id_emp).first()
    if res is None:
        raise HTTPException(status_code=400, detail="La resolución no existe para esta empresa.")
    raise HTTPException(
        status_code=400,
        detail=_motivo_bloqueo(res, _hoy(db)) or "No se pudo tomar el número de la resolución.")
