from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy import Date, String, cast, desc, exists, or_, text, true
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session , joinedload
from . import model_turno, squema_turno
from app.core.numeradores import repository_numerador
from app.modules.comercial.cajas import model_cajas
from app.modules.comercial.clientes import model_cliente
from app.modules.comercial.mediopago import model_medio


def _siguiente_id_turno(db: Session) -> int:
    """El id del turno sale de UNA secuencia para toda la tabla (t_abrirturno_id_seq):
    t_abrirturno.id es la PK global, asi que un numerador por empresa chocaba entre
    empresas (la empresa 8 empezaba en 1 y repetia ids de la empresa 1)."""
    return db.execute(text("SELECT nextval('public.t_abrirturno_id_seq')")).scalar()


#Paginacion
def get_turnos_paginated(db: Session, page: int, size: int, idempresa: int, usuario: str, texto: str = None):
    # Lista solo los turnos ABIERTOS del usuario logueado (no el historico completo).
    # TODO: cuando se implementen roles, si el usuario_autenticado es administrador
    # este filtro por "usuario" debe omitirse para que vea el listado completo.
    query = db.query(model_turno.TAbrirTurno)\
        .join(model_turno.TAbrirTurno.caja)\
        .filter(
            model_cajas.MCaja.id_emp == idempresa,
            model_turno.TAbrirTurno.usuario == usuario,
            model_turno.TAbrirTurno.status == True
        )

    if texto:
        patron = f"%{texto}%"
        query = query.filter(
            or_(
                cast(model_turno.TAbrirTurno.id, String).ilike(patron),
                model_turno.TAbrirTurno.usuario.ilike(patron)
            )
        )

    total_records = query.count()

    offset = page * size
    items = query\
        .options(joinedload(model_turno.TAbrirTurno.caja))\
        .order_by(desc(model_turno.TAbrirTurno.fecha_mod))\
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

# Obtener un turno por ID (solo si es de la empresa indicada)
def get_turno_by_id(db: Session, id: int, id_emp: int):
    return db.query(model_turno.TAbrirTurno).filter(
        model_turno.TAbrirTurno.id == id,
        model_turno.TAbrirTurno.id_emp == id_emp
    ).options(joinedload(model_turno.TAbrirTurno.caja)).first()

# Actualizar turno. No incluye "cerrar turno" (cambio de status abierto/cerrado):
# eso queda fuera de alcance por ahora (ver project_data_comercial_module), esto
# solo permite corregir los datos de un turno ya abierto.
def update_turno(db: Session, id: int, obj: squema_turno.TurnoCreate, id_emp: int):
    try:
        db_turno = db.query(model_turno.TAbrirTurno).filter(
            model_turno.TAbrirTurno.id == id,
            model_turno.TAbrirTurno.id_emp == id_emp
        ).first()
        if not db_turno:
            raise HTTPException(status_code=404, detail="Turno no encontrado")

        # La caja a la que se cambia el turno tambien debe ser de la empresa activa.
        if not db.query(model_cajas.MCaja.id).filter(
                model_cajas.MCaja.id == obj.id_caja, model_cajas.MCaja.id_emp == id_emp).first():
            raise HTTPException(status_code=404, detail="Caja no encontrada")

        db_turno.id_caja = obj.id_caja
        db_turno.fec_doc = obj.fec_doc
        db_turno.imp_base = obj.imp_base
        db_turno.observacion = obj.observacion
        db_turno.usuario = obj.usuario
        db_turno.logs = [log.model_dump() for log in obj.logs]
        db_turno.fecha_mod = obj.fecha_mod

        db.commit()
        db.refresh(db_turno)
        return db_turno

    except HTTPException:
        raise
    except (IntegrityError, DataError):
        db.rollback()
        raise

def create_turno(db: Session, obj: squema_turno.TurnoCreate, id_emp: int, id_usuario: int, es_superadmin: bool):

    # La caja debe ser de la empresa activa (el id_caja viene del cliente).
    caja = db.query(model_cajas.MCaja).filter(
        model_cajas.MCaja.id == obj.id_caja, model_cajas.MCaja.id_emp == id_emp).first()
    if not caja:
        raise HTTPException(status_code=404, detail="Caja no encontrada")
    if not caja.cajapos:
        raise HTTPException(status_code=400, detail="Solo se puede abrir turno en una caja POS")

    # Solo puede abrir turno quien tenga la caja asignada (m_cajasxuser); el
    # superadmin es el unico rol que puede abrirlo en cualquier caja POS sin estar asociado.
    if not es_superadmin:
        asignada = db.query(model_cajas.MCajasXUser.id).filter(
            model_cajas.MCajasXUser.id_caja == obj.id_caja,
            model_cajas.MCajasXUser.id_usuario == id_usuario).first()
        if not asignada:
            raise HTTPException(status_code=403, detail="No tienes asignada esta caja para abrir turno")

    # Un turno abierto por usuario Y por empresa: cada empresa es un proceso
    # independiente (ver indice t_abrirturno_un_abierto_x_usuario_emp).
    turno_abierto = db.query(model_turno.TAbrirTurno).filter(
        model_turno.TAbrirTurno.usuario == obj.usuario,
        model_turno.TAbrirTurno.id_emp == id_emp,
        model_turno.TAbrirTurno.status == True
    ).first()
    if turno_abierto:
        raise HTTPException(
            status_code=400,
            detail=f"Ya tienes un turno abierto (Nro. {turno_abierto.id}). Debes cerrarlo antes de abrir uno nuevo."
        )

    # No se abre un turno con fecha anterior a hoy. La comparacion se hace en la BD
    # (misma zona horaria de sesion con la que se guarda fec_doc, America/Bogota)
    # y no con date.today() de Python: el cliente manda la fecha como ISO en UTC y,
    # pasadas las 7pm hora Colombia, su fecha UTC ya es la del dia siguiente.
    fecha_turno, hoy = db.execute(
        text("SELECT CAST(:fec AS timestamptz)::date, current_date"), {"fec": obj.fec_doc}
    ).one()
    if fecha_turno < hoy:
        raise HTTPException(
            status_code=400,
            detail=f"No se puede abrir un turno con fecha anterior a hoy ({hoy.strftime('%d/%m/%Y')})."
        )

    id_turno = _siguiente_id_turno(db)
    # Convertimos la lista de objetos LogEntry a una lista de diccionarios
    logs_dict = [log.model_dump() for log in obj.logs]
    # 1. Crear el objeto principal
    db_turno = model_turno.TAbrirTurno(
        id=id_turno,
        id_emp=id_emp,
        id_caja=obj.id_caja,
        fec_doc=obj.fec_doc,
        # Se fija aca, server-side, en el momento real de creacion - no se toma del
        # payload del cliente (evita depender del reloj del navegador) y nunca se
        # vuelve a tocar despues (ver update_turno).
        fecha_apertura=datetime.utcnow(),
        imp_base=obj.imp_base,
        observacion=obj.observacion,
        status=obj.status,
        usuario=obj.usuario,
        logs=logs_dict,
        fecha_mod=obj.fecha_mod
    )
    db.add(db_turno)
   
    db.commit()
    db.refresh(db_turno)
    return db_turno

MENSAJE_TURNO_EN_CIERRE_PROPIO = (
    "Tu turno está en proceso de cierre: no puedes registrar ni modificar facturas POS, notas crédito "
    "ni movimientos de caja. Termina el cierre del turno.")


def validar_operacion_turno(db: Session, id_emp: int, usuario: str, ids_turno: list[int | None]) -> None:
    """Control de caja de factura POS, nota credito y movimiento de caja (venta directa NO pasa por aqui).
    Un turno esta "en cierre" desde que se registra el arqueo ("Comparar"): sigue abierto pero con imp_arqueo.
      1. Quien tiene su turno en cierre no puede operar (la nota credito no se liga a ningun turno).
      2. Nadie puede operar sobre un turno cerrado o en cierre (ids_turno: el actual y el nuevo; None se ignora).
    Debe llamarse DENTRO de la transaccion que graba: FOR SHARE retiene la fila del turno hasta el commit, asi
    un "Comparar" simultaneo espera a que la operacion termine (y queda incluida en el cuadre) o, si el arqueo
    entro primero, aqui ya se lee y se rechaza. Varias ventas a la vez no se bloquean entre si."""
    propio = db.execute(text("""
        SELECT imp_arqueo FROM t_abrirturno
        WHERE id_emp = :id_emp AND usuario = :usuario AND status = true
        FOR SHARE
    """), {"id_emp": id_emp, "usuario": usuario}).first()
    if propio is not None and propio.imp_arqueo is not None:
        raise HTTPException(status_code=400, detail=MENSAJE_TURNO_EN_CIERRE_PROPIO)

    for id_turno in sorted({i for i in ids_turno if i}):
        turno = db.execute(text("""
            SELECT status, imp_arqueo FROM t_abrirturno
            WHERE id = :id_turno AND id_emp = :id_emp
            FOR SHARE
        """), {"id_turno": id_turno, "id_emp": id_emp}).first()
        if turno is None:
            raise HTTPException(status_code=404, detail="Turno no encontrado")
        if not turno.status:
            raise HTTPException(
                status_code=400,
                detail="Este turno ya está cerrado: no se pueden registrar ni modificar operaciones en él.")
        if turno.imp_arqueo is not None:
            raise HTTPException(
                status_code=400,
                detail="Ese turno está en proceso de cierre: no se pueden registrar ni modificar operaciones en él.")


def validar_turnoxusuario(db: Session, usuario: str, id_emp: int):
    # 1. Buscamos directamente el registro del turno abierto del usuario EN LA
    # EMPRESA ACTIVA (un turno abierto en otra empresa no cuenta ni se mezcla).
    turno = db.query(model_turno.TAbrirTurno).filter(
            model_turno.TAbrirTurno.status == True,
            model_turno.TAbrirTurno.id_emp == id_emp,
            model_turno.TAbrirTurno.usuario == usuario).options(
                joinedload(model_turno.TAbrirTurno.caja)).first()
    
    mediopago = db.query(model_medio.MedioPago)\
        .filter(model_medio.MedioPago.id_emp == id_emp, model_medio.MedioPago.es_credito.is_(False))\
        .order_by(model_medio.MedioPago.orden).all()

    # 2. Si el turno existe, preparamos la respuesta con sus datos
    if turno:
        cliente= db.query(model_cliente.Cliente).filter(model_cliente.Cliente.id_cliente == turno.caja.id_cliente).first();

        # Turno vencido: sigue abierto (status=true) pero supero las horas
        # permitidas para la caja (m_cajas.horas_turno, sin limite si es null o si
        # fecha_apertura nunca se registro - ej. turnos historicos previos a este
        # campo). El llamador (venta-directa/venta-pos) decide que hacer con esto;
        # el formulario de cierre ignora este flag a proposito.
        horas_transcurridas = None
        turno_vencido = False
        if turno.fecha_apertura:
            horas_transcurridas = (datetime.utcnow() - turno.fecha_apertura).total_seconds() / 3600
            if turno.caja.horas_turno is not None and horas_transcurridas > turno.caja.horas_turno:
                turno_vencido = True

        return {
            "tieneturno": True,
            "idTurno": turno.id,      # Cambia 'id' por el nombre exacto de tu columna (ej: id_caja) si aplica
            "fec_doc": turno.fec_doc,
              # Datos que vienen desde la relación 'caja'
            "idSucursal" : turno.caja.id_sucursal_emp,
            "idBodega": turno.caja.id_bodega,
            "idEstado": turno.caja.id_estado,
            "documento": turno.caja.documento,
            "nomCaja":turno.caja.nom_caja,
            "cliente" : {
                 "idCliente": cliente.id_cliente,
                 "idPersona": cliente.id_persona,
                 "codTit": cliente.cod_tit,
                 "nombreCompleto": cliente.nom_cliente
                },
            "mediopago":mediopago,
            "turnoVencido": turno_vencido,
            # Ya se registro el arqueo ("Comparar"): no admite mas facturas POS, notas ni movimientos
            "enCierre": turno.imp_arqueo is not None,
            "horasTranscurridas": round(horas_transcurridas, 1) if horas_transcurridas is not None else None,
            "horasLimite": turno.caja.horas_turno
        }
    else:
        # 3. Si no existe, retornamos valores por defecto seguros
        return {
            "tieneturno": False,
            "idTurno": 0,
            "fec_doc": "1990-01-01",
            # Datos que vienen desde la relación 'caja'
            "idSucursal" : 0,
            "idBodega": 0,
            "idEstado": 0,
            "documento": "",
            "nomCaja":"",
            "cliente" : {
                    "idCliente": 0,
                    "idPersona": 0,
                    "codTit": "",
                    "nombreCompleto": ""
                    },
            "mediopago":mediopago
        }

def validar_ultimaCaja(db: Session, usuario: str, id_emp: int):
    """Ultimo turno del usuario EN LA EMPRESA ACTIVA: el abierto si lo hay
    ('Abierta'), si no el ultimo cerrado ('Cerrada'), y si nunca ha abierto uno
    ('SinCaja', fecha de hoy). Reemplaza a la funcion SQL comercial_turnos_UltimaCaja,
    que solo filtraba por usuario."""
    base = db.query(model_turno.TAbrirTurno).filter(
        model_turno.TAbrirTurno.usuario == usuario,
        model_turno.TAbrirTurno.id_emp == id_emp)

    turno = base.filter(model_turno.TAbrirTurno.status == True).first()
    estado = "Abierta"
    if turno is None:
        turno = base.order_by(model_turno.TAbrirTurno.id.desc()).first()
        estado = "Cerrada"

    hoy = db.execute(text("SELECT current_date")).scalar()
    if turno is None:
        return {"idturno": 0, "fecha": hoy, "estado": "SinCaja"}
    return {"idturno": turno.id, "fecha": turno.fec_doc or hoy, "estado": estado}
