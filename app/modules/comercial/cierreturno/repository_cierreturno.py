from fastapi import HTTPException
from sqlalchemy import String, cast, desc, or_, text
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.exceptions import TransaccionValidationError
from app.modules.comercial.monitoroperaciones import repository_monitor
from app.modules.comercial.turnos import model_turno
from . import model_cierreturno, schema_cierreturno

MAX_LOGS_AUDITORIA = 10


def _limitar_logs(logs):
    return logs[-MAX_LOGS_AUDITORIA:] if logs else logs


def get_cierres_paginated(db: Session, page: int, size: int, idempresa: int, texto: str = None):
    query = db.query(model_cierreturno.TCierreTurno).filter(
        model_cierreturno.TCierreTurno.id_emp == idempresa
    )

    if texto:
        patron = f"%{texto}%"
        query = query.join(model_cierreturno.TCierreTurno.turno).filter(
            or_(
                cast(model_cierreturno.TCierreTurno.id_trans, String).ilike(patron),
                model_turno.TAbrirTurno.usuario.ilike(patron)
            )
        )

    total_records = query.count()

    offset = page * size
    items = query.options(
        joinedload(model_cierreturno.TCierreTurno.turno).joinedload(model_turno.TAbrirTurno.caja)
    ).order_by(desc(model_cierreturno.TCierreTurno.fecha_cierre)).offset(offset).limit(size).all()

    total_pages = (total_records + size - 1) // size

    return {
        "content": items,
        "totalElements": total_records,
        "totalPages": total_pages,
        "number": page,
        "size": size
    }


# Resumen agrupado de td_abrirturno para el turno - lo que el formulario de cierre
# usa para pre-llenar la grilla (importe_sistema por concepto/medio de pago/signo)
# antes de que el usuario ingrese lo realmente contado.
def get_resumen_cierre(db: Session, id_turno: int, id_emp: int):
    turno = db.query(model_turno.TAbrirTurno).filter(
        model_turno.TAbrirTurno.id == id_turno,
        model_turno.TAbrirTurno.id_emp == id_emp
    ).options(joinedload(model_turno.TAbrirTurno.caja)).first()

    if not turno:
        raise HTTPException(status_code=404, detail="Turno no encontrado")
    if not turno.status:
        raise HTTPException(status_code=400, detail="Este turno ya esta cerrado")

    # Arqueo ciego: sin conteo entregado no se devuelve ningun valor del sistema
    # (ni lineas, ni efectivo esperado) - no basta con ocultarlo en el frontend.
    if turno.imp_arqueo is None:
        return {
            "id_turno": id_turno,
            "imp_base": turno.imp_base or 0,
            "nom_caja": turno.caja.nom_caja if turno.caja else "",
            "arqueo_registrado": False,
            "imp_arqueo": None,
            "efectivo_sistema": None,
            "diferencia_arqueo": None,
            "lineas": []
        }

    query = text("""
        SELECT ta.concepto, ta.id_mediopago, mp.tipo AS nombre_mediopago, ta.signo,
               SUM(ta.importe) AS importe_sistema
        FROM td_abrirturno ta
        JOIN m_mediopagos mp ON mp.id = ta.id_mediopago
        WHERE ta.id_turno = :id_turno
        GROUP BY ta.concepto, ta.id_mediopago, mp.tipo, ta.signo
        ORDER BY ta.concepto, mp.tipo, ta.signo
    """)
    lineas = db.execute(query, {"id_turno": id_turno}).mappings().all()

    # Lo que deberia haber fisicamente en caja: base + todo lo que movio el
    # efectivo en el turno (los importes de td_abrirturno ya traen su signo).
    # "Efectivo" se identifica por el nombre del medio, igual que venta-pos.
    efectivo_sistema = (turno.imp_base or 0) + sum(
        (l["importe_sistema"] for l in lineas if l["nombre_mediopago"] == "Efectivo"), 0)

    return {
        "id_turno": id_turno,
        "imp_base": turno.imp_base or 0,
        "nom_caja": turno.caja.nom_caja if turno.caja else "",
        "arqueo_registrado": True,
        "imp_arqueo": turno.imp_arqueo,
        "efectivo_sistema": efectivo_sistema,
        "diferencia_arqueo": turno.imp_arqueo - efectivo_sistema,
        "lineas": lineas
    }


# Registra el arqueo ciego del turno (conteo de efectivo previo a ver el valor
# del sistema). Sin reconteo: el UPDATE solo aplica si imp_arqueo IS NULL, asi
# que dos clics o dos pestañas simultaneas no pueden sobreescribirlo. El turno
# debe ser de la empresa activa (m_cajas.id_emp) y seguir abierto.
def registrar_arqueo(db: Session, id_emp: int, usuario: str, obj: schema_cierreturno.ArqueoCreate):
    turno = db.query(model_turno.TAbrirTurno).filter(
        model_turno.TAbrirTurno.id == obj.id_turno,
        model_turno.TAbrirTurno.id_emp == id_emp
    ).first()

    if not turno:
        raise HTTPException(status_code=404, detail="Turno no encontrado")
    if not turno.status:
        raise HTTPException(status_code=400, detail="Este turno ya esta cerrado")

    registrado = db.execute(text("""
        UPDATE t_abrirturno
        SET imp_arqueo = :imp, fecha_arqueo = now(), usuario_arqueo = :usuario
        WHERE id = :id_turno AND imp_arqueo IS NULL AND status = true
    """), {"imp": obj.imp_arqueo, "usuario": usuario, "id_turno": obj.id_turno}).rowcount
    db.commit()

    if not registrado:
        raise HTTPException(status_code=400, detail="Este turno ya tiene un arqueo registrado")


# Nivel 2 del drill-down de cierre: facturas individuales detras de una fila
# agrupada de la grilla (mismo concepto/medio de pago/signo). id_referencia en
# td_abrirturno es el id_trans de la venta que origino ese movimiento - con pago
# mixto, una sola venta puede aportar mas de una linea aca (una por medio de
# pago usado), por eso se trae tambien el total real de la factura.
#
# 'IngresoCaja'/'GastoCaja' (movimientos de caja, ver sp_comercial_movcaja) no
# tienen factura/cliente - se reusa el mismo shape de respuesta (menos codigo
# nuevo en el frontend) pero id_referencia apunta a t_movcajas, no a t_facturas,
# asi que necesita su propio JOIN. "tipo" le dice al frontend cual es cual.
def get_detalle_concepto(db: Session, id_turno: int, concepto: str, id_mediopago: int, signo: int, id_emp: int):
    # Mismo criterio de arqueo ciego que get_resumen_cierre: un turno ABIERTO sin
    # arqueo no puede ver el detalle del sistema. Los turnos ya cerrados siguen
    # consultables (incluidos los anteriores al arqueo, que no tienen imp_arqueo).
    turno = db.query(model_turno.TAbrirTurno).filter(
        model_turno.TAbrirTurno.id == id_turno,
        model_turno.TAbrirTurno.id_emp == id_emp).first()
    if not turno:
        raise HTTPException(status_code=404, detail="Turno no encontrado")
    if turno.status and turno.imp_arqueo is None:
        raise HTTPException(status_code=400, detail="Primero debes registrar el arqueo del turno")

    if concepto in ("IngresoCaja", "GastoCaja"):
        query = text("""
            SELECT ta.fecha, ta.id_referencia AS id_trans, ta.importe,
                   mc.nom_concepto AS factura,
                   ta.importe AS importe_total_factura,
                   COALESCE(m.observacion, '') AS cliente,
                   'MovimientoCaja' AS tipo
            FROM td_abrirturno ta
            JOIN t_movcajas m ON m.id = ta.id_referencia
            JOIN m_conceptoscaja mc ON mc.id = m.id_concepto
            WHERE ta.id_turno = :id_turno AND ta.concepto = :concepto
              AND ta.id_mediopago = :id_mediopago AND ta.signo = :signo
            ORDER BY ta.fecha
        """)
    else:
        query = text("""
            SELECT ta.fecha, ta.id_referencia AS id_trans, ta.importe,
                   COALESCE(f.serie_docum || CAST(f.nro_docum AS varchar), 'Pendiente') AS factura,
                   f.imp_total AS importe_total_factura,
                   COALESCE(c.nom_cliente, '') AS cliente,
                   'Factura' AS tipo
            FROM td_abrirturno ta
            JOIN t_facturas f ON f.id_trans = ta.id_referencia
            LEFT JOIN m_clientes c ON c.id_cliente = f.id_cliente
            WHERE ta.id_turno = :id_turno AND ta.concepto = :concepto
              AND ta.id_mediopago = :id_mediopago AND ta.signo = :signo
            ORDER BY ta.fecha
        """)
    return db.execute(query, {
        "id_turno": id_turno,
        "concepto": concepto,
        "id_mediopago": id_mediopago,
        "signo": signo
    }).mappings().all()


def get_cierre_by_id(db: Session, id: int, id_emp: int):
    return db.query(model_cierreturno.TCierreTurno).filter(
        model_cierreturno.TCierreTurno.id_trans == id,
        model_cierreturno.TCierreTurno.id_emp == id_emp
    ).options(
        joinedload(model_cierreturno.TCierreTurno.detalles).joinedload(model_cierreturno.TDCierreTurno.mediopago),
        joinedload(model_cierreturno.TCierreTurno.turno).joinedload(model_turno.TAbrirTurno.caja)
    ).first()


def get_cierre_impresion(db: Session, id_emp: int, id_trans: int) -> dict:
    """Todo lo que lleva la tirilla del cierre, ya resuelto. Las cifras del turno son las mismas del
    Reporte de turnos; arqueo, descuadre y observacion son los guardados en el cierre."""
    cierre = get_cierre_by_id(db, id=id_trans, id_emp=id_emp)
    if cierre is None:
        raise HTTPException(status_code=404, detail="Cierre no encontrado")
    tarjeta = repository_monitor.get_tarjeta_turno(db, id_emp, cierre.id_turno)
    if tarjeta is None:
        raise HTTPException(status_code=404, detail="Turno no encontrado")

    # Detalle de "Movimientos de caja": las mismas filas que forman el neto de la tarjeta
    # (vista MovCaja en efectivo, con su signo), asi el detalle siempre suma ese valor.
    movimientos = db.execute(text("""
        SELECT COALESCE(mc.nom_concepto, td.concepto) AS concepto, td.importe, NULLIF(TRIM(m.observacion), '') AS observacion
        FROM td_abrirturno td
        JOIN m_mediopagos mp ON mp.id = td.id_mediopago
        LEFT JOIN t_movcajas m ON m.id = td.id_referencia AND m.id_turno = td.id_turno
        LEFT JOIN m_conceptoscaja mc ON mc.id = m.id_concepto
        WHERE td.id_turno = :id_turno AND td.vista = 'MovCaja' AND mp.tipo = 'Efectivo'
        ORDER BY td.fecha, td.id
    """), {"id_turno": cierre.id_turno}).mappings().all()

    return {
        "movimientos": [dict(m) for m in movimientos],
        "id_trans": cierre.id_trans, "id_turno": cierre.id_turno,
        "numero_turno": tarjeta["numero_turno"], "id_sucursal": tarjeta["id_sucursal"],
        "nom_caja": tarjeta["nom_caja"], "cajero": tarjeta["cajero"], "usuario": cierre.turno.usuario,
        "cerrado_por": cierre.logs[0].get("usuario_mod") if cierre.logs else None,
        "fecha_apertura": tarjeta["fecha_apertura"], "fecha_cierre": cierre.fecha_cierre,
        "observacion": cierre.observacion,
        "facturas": tarjeta["facturas"], "vendido": tarjeta["vendido"], "medios": tarjeta["medios"],
        "base_apertura": tarjeta["base_apertura"], "efectivo_ventas": tarjeta["efectivo_ventas"],
        "movimientos_caja": tarjeta["movimientos_caja"], "efectivo_sistema": tarjeta["total_final"],
        "efectivo_contado": cierre.imp_arqueo_ciego, "descuadre": cierre.imp_descuadre or 0,
        "devoluciones_valor": tarjeta["devoluciones_valor"],
        "devoluciones_cantidad": tarjeta["devoluciones_cantidad"],
    }


# Crea el cierre (cabecera + detalle agrupado) y llama sp_comercial_cierreturno, que traslada
# el dinero a p_movimientocajas y marca el turno como cerrado (t_abrirturno.status = false).
# Los valores NO se toman del cliente: lineas y total salen de get_resumen_cierre, y el
# descuadre es la diferencia del arqueo ciego (efectivo contado - efectivo del sistema),
# positivo = sobrante, negativo = faltante. Con descuadre la observacion es obligatoria.
# Cada linea se traslada por su valor del sistema (valor_usuario = importe_sistema).
def create_cierre(db: Session, obj: schema_cierreturno.CierreTurnoCreate, id_emp: int):
    # No se puede cerrar saltandose el arqueo ciego (ej. llamando la API directo).
    # Antes del try: este error no es de BD, el except de abajo asume e.orig.
    # El turno debe ser de la empresa activa; la empresa del cierre sale del token,
    # no del payload.
    # FOR UPDATE: espera a las operaciones en curso sobre el turno y evita dos cierres a la vez.
    turno = db.query(model_turno.TAbrirTurno).filter(
        model_turno.TAbrirTurno.id == obj.id_turno,
        model_turno.TAbrirTurno.id_emp == id_emp).with_for_update().first()
    if not turno:
        raise HTTPException(status_code=404, detail="Turno no encontrado")
    obj.id_emp = id_emp
    if turno.imp_arqueo is None:
        raise HTTPException(status_code=400, detail="Debes registrar el arqueo del turno antes de cerrarlo")

    resumen = get_resumen_cierre(db, obj.id_turno, id_emp)  # rechaza un turno ya cerrado
    imp_descuadre = resumen["diferencia_arqueo"]
    observacion = (obj.observacion or "").strip()
    if imp_descuadre != 0 and not observacion:
        tipo = "sobrante" if imp_descuadre > 0 else "faltante"
        valor = f"{abs(imp_descuadre):,.0f}".replace(",", ".")
        raise HTTPException(
            status_code=400,
            detail=f"El arqueo no cuadró ({tipo} de ${valor}): escribe una observación que explique la diferencia.")

    try:
        logs_dict = _limitar_logs([log.model_dump() for log in obj.logs])

        db_cierre = model_cierreturno.TCierreTurno(
            id_emp=obj.id_emp,
            id_turno=obj.id_turno,
            # La hora del cierre la pone el servidor (hora de Colombia): la del cliente era la de
            # apertura del formulario, o las 00:00 si se elegia otra fecha.
            fecha_cierre=db.execute(text("SELECT now() AT TIME ZONE 'America/Bogota'")).scalar(),
            observacion=observacion or None,
            imp_base=resumen["imp_base"],
            imp_total=sum((l["importe_sistema"] for l in resumen["lineas"]), 0),
            descuadre=imp_descuadre != 0,
            imp_descuadre=imp_descuadre,
            imp_arqueo_ciego=turno.imp_arqueo,
            logs=logs_dict,
            fecha_mod=obj.fecha_mod
        )
        db.add(db_cierre)
        db.flush()

        for i, linea in enumerate(resumen["lineas"], start=1):
            db.add(model_cierreturno.TDCierreTurno(
                id_cierre=db_cierre.id_trans,
                linea=i,
                concepto=linea["concepto"],
                id_mediopago=linea["id_mediopago"],
                signo=linea["signo"],
                importe_sistema=linea["importe_sistema"],
                valor_usuario=linea["importe_sistema"],
                diferencia=0
            ))
        db.flush()

        db.execute(
            text("CALL public.sp_comercial_cierreturno(:operacion, :parm_cierre)"),
            {"operacion": "N", "parm_cierre": db_cierre.id_trans}
        )

        db.commit()
        db.refresh(db_cierre)
        return db_cierre

    except (IntegrityError, DataError):
        # No se envuelve: el manejador global responde con el mensaje amigable
        # especifico (ej. UNIQUE(id_turno) violado si el turno ya estaba cerrado).
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise TransaccionValidationError(str(e.orig))
