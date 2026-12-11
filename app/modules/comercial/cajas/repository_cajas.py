from app.modules.contabilidad.common import validar_cuenta_imputable
from fastapi import HTTPException
from sqlalchemy import String, cast, desc, or_, text
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session , joinedload
from app.exceptions import TransaccionValidationError
from app.core.numeradores import repository_numerador
from . import model_cajas, schema_cajas

MAX_LOGS_AUDITORIA = 10

# Codigo del numerador (por empresa) que identifica el consecutivo de cod_caja
CODIGO_NUMERADOR_CAJA = "CAJA"

def _limitar_logs(logs: list) -> list:
    return logs[-MAX_LOGS_AUDITORIA:]

def _obtener_cod_caja(db: Session, id_emp: int, cod_caja_manual: str | None) -> str | None:
    """
    Asigna el codCaja desde el numerador de la empresa (2 digitos, ver
    docs/tecnica/specs/core/autonumeracion-catalogos.md). Si la empresa tiene
    "requiere_consecutivo" en False, respeta lo que haya enviado el formulario
    (modo manual) - mismo criterio que _obtener_cod_bodega.
    """
    siguiente = repository_numerador.siguiente_numerador(db, id_emp, CODIGO_NUMERADOR_CAJA)
    if siguiente is None:
        return cod_caja_manual

    return repository_numerador.formatear_numerador(siguiente, longitud=2)

def _validar_estado_venta(db: Session, id_emp: int, cajapos: bool, id_estado: int) -> None:
    """
    Una caja POS vende siempre desde un unico estado, y ese estado debe sumar en
    el tipo de disponibilidad VENTAS (ver docs/tecnica/specs/stock/
    disponibilidad-y-valoracion-por-estado.md). Solo aplica con POS activo: en
    una caja sin POS el estado no se usa (puede venir en 0).
    """
    if not cajapos:
        return
    suma = db.execute(
        text("SELECT public.stock_estado_suma_en_tipo(:id_emp, :id_estado, 'VENTAS')"),
        {"id_emp": id_emp, "id_estado": id_estado}
    ).scalar()
    if not suma:
        raise TransaccionValidationError(
            "ERR_VAL: El estado de la caja POS debe ser un estado disponible para ventas."
        )


#Paginacion
def get_cajas_paginated(db: Session, page: int, size: int, idempresa: int, texto: str = None):
    query = db.query(model_cajas.MCaja).filter(model_cajas.MCaja.id_emp == idempresa)

    if texto:
        patron = f"%{texto}%"
        query = query.filter(
            or_(
                model_cajas.MCaja.cod_caja.ilike(patron),
                model_cajas.MCaja.nom_caja.ilike(patron)
            )
        )

    total_records = query.count()

    offset = page * size
    items = query\
        .options(joinedload(model_cajas.MCaja.sucursal))\
        .order_by(desc(model_cajas.MCaja.fecha_mod))\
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

# Cajas asociadas a un usuario (m_cajasxuser) - para venta-directa cuando el
# usuario no tiene un turno/caja POS abierto (escenario "administrador").
# Solo cajas NO POS: si el usuario tuviera una caja POS realmente activa, ya
# habria un turno abierto y el formulario habria tomado el Escenario A (turno)
# en vez de este picker manual - una caja POS nunca debe elegirse aca.
def get_cajas_por_usuario(db: Session, id_usuario: int, idempresa: int):
    return db.query(model_cajas.MCaja)\
        .join(model_cajas.MCajasXUser, model_cajas.MCajasXUser.id_caja == model_cajas.MCaja.id)\
        .filter(
            model_cajas.MCajasXUser.id_usuario == id_usuario,
            model_cajas.MCaja.id_emp == idempresa,
            model_cajas.MCaja.cajapos == False
        )\
        .order_by(model_cajas.MCaja.nom_caja)\
        .all()

# Obtener una caja por ID
def get_caja_by_id(db: Session, id: int):
    return db.query(model_cajas.MCaja).filter(model_cajas.MCaja.id == id).options(
        joinedload(model_cajas.MCaja.sucursal),
        joinedload(model_cajas.MCaja.cliente),
        joinedload(model_cajas.MCaja.usuarios).joinedload(model_cajas.MCajasXUser.usuario)
    ).first()

# Actualizar caja
def update_caja(db: Session, id: int, obj: schema_cajas.CajaCreate):
    validar_cuenta_imputable(db, obj.id_emp, obj.id_cuenta, "La cuenta contable de la caja")
    try:
        db_caja = db.query(model_cajas.MCaja).filter(model_cajas.MCaja.id == id).first()
        if not db_caja:
            raise HTTPException(status_code=404, detail="Caja no encontrada")

        _validar_estado_venta(db, db_caja.id_emp, obj.cajapos, obj.id_estado)

        # cod_caja no se toca: se asigna al crear y no cambia
        db_caja.id_sucursal_emp = obj.id_sucursal_emp
        db_caja.nom_caja = obj.nom_caja
        db_caja.cajapos = obj.cajapos
        db_caja.horas_turno = obj.horas_turno
        db_caja.imp_base_sugerida = obj.imp_base_sugerida
        db_caja.status = obj.status
        db_caja.id_cliente = obj.id_cliente
        db_caja.id_bodega = obj.id_bodega
        db_caja.id_estado = obj.id_estado
        db_caja.documento = obj.documento
        db_caja.id_cuenta = obj.id_cuenta
        db_caja.logs = _limitar_logs([log.model_dump() for log in obj.logs])
        db_caja.fecha_mod = obj.fecha_mod

        # Reemplazar usuarios asignados (borrar e reinsertar, igual que el detalle de un documento)
        db.query(model_cajas.MCajasXUser).filter(model_cajas.MCajasXUser.id_caja == id).delete()
        db.flush()
        for usuario in obj.usuarios:
            db.add(model_cajas.MCajasXUser(id_caja=id, id_usuario=usuario.id_usuario))

        db.commit()
        db.refresh(db_caja)
        return db_caja

    except HTTPException:
        raise
    except (IntegrityError, DataError):
        db.rollback()
        raise

# Eliminar una caja (no tiene impacto en stock/costos, es dato maestro simple).
# Si tiene turnos asociados, la FK de t_abrirturno rechaza el delete y el
# manejador global de IntegrityError ya devuelve un mensaje amigable.
def delete_caja(db: Session, id: int):
    db_caja = db.query(model_cajas.MCaja).filter(model_cajas.MCaja.id == id).first()
    if not db_caja:
        return None

    db.delete(db_caja)  # cascade borra m_cajasxuser
    db.commit()
    return db_caja


def create_caja(db: Session, obj: schema_cajas.CajaCreate):

    # Convertimos la lista de objetos LogEntry a una lista de diccionarios
    logs_dict = _limitar_logs([log.model_dump() for log in obj.logs])
    _validar_estado_venta(db, obj.id_emp, obj.cajapos, obj.id_estado)
    validar_cuenta_imputable(db, obj.id_emp, obj.id_cuenta, "La cuenta contable de la caja")
    # El numerador confirma su propio commit: se pide despues de validar (para no
    # gastar numeros) y antes de agregar nada a la sesion.
    cod_caja = _obtener_cod_caja(db, obj.id_emp, obj.cod_caja)
    # 1. Crear el objeto principal
    db_caja = model_cajas.MCaja(
        id_emp=obj.id_emp,
        id_sucursal_emp=obj.id_sucursal_emp,
        cod_caja=cod_caja,
        nom_caja=obj.nom_caja,
        cajapos=obj.cajapos,
        horas_turno=obj.horas_turno,
        imp_base_sugerida=obj.imp_base_sugerida,
        id_cliente=obj.id_cliente,
        id_bodega=obj.id_bodega,
        id_estado=obj.id_estado,
        documento=obj.documento,
        id_cuenta=obj.id_cuenta,
        status=obj.status,
        logs=logs_dict,
        fecha_mod=obj.fecha_mod
    )
    db.add(db_caja)
    db.flush() # Envio a base de datos

    # 2. Crear las subcategorías vinculadas
    for usuarios in obj.usuarios:
        db_usuarios = model_cajas.MCajasXUser(
            id_caja=db_caja.id,
            id_usuario=usuarios.id_usuario
        )
        db.add(db_usuarios)

    db.commit()
    db.refresh(db_caja)
    return db_caja
