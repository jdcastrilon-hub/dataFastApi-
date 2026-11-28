from datetime import datetime
from decimal import Decimal
from sqlalchemy import text
from sqlalchemy.orm import Session, joinedload
from fastapi import HTTPException
from sqlalchemy import func
from app.exceptions import TransaccionValidationError
from app.modules.core.roles import model_rol
from app.modules.core.roles.repository_rol import usuario_es_superadmin
from app.core.numeradores import repository_numerador
from . import model_confcomercial, schema_confcomercial

MAX_LOGS_AUDITORIA = 10


# La marca precio_incluye_iva cambia como se INTERPRETAN todos los precios ya
# guardados en las listas: moverla con precios cargados los reinterpretaria en
# silencio (y no hay forma de "recalcularlos" a ciegas). Por eso se bloquea en
# cuanto la empresa tiene aunque sea un precio.
def existen_precios(db: Session, id_emp: int) -> bool:
    return db.execute(
        text("SELECT EXISTS (SELECT 1 FROM s_precioxarticulo WHERE id_emp = :id_emp)"),
        {"id_emp": id_emp}
    ).scalar()


def _limitar_logs(logs):
    if not logs:
        return logs
    return logs[-MAX_LOGS_AUDITORIA:]


def get_confcomercial(db: Session, id_emp: int):
    return (
        db.query(model_confcomercial.ConfComercial)
        .options(joinedload(model_confcomercial.ConfComercial.bodega_devoluciones))
        .filter(model_confcomercial.ConfComercial.id_emp == id_emp)
        .first()
    )


# Maximo % de descuento que el usuario puede dar en la empresa. (ilimitado, maximo):
# el superadmin no tiene tope; el resto toma el maximo de sus roles en la grilla
# m_confcomercial_dctoxrol, y un rol ausente de la grilla no tiene permiso de
# descuento (deny by default) -> 0.
# solo_activos: para el descuento de la factura (un rol inactivo en la grilla no puede dar
# descuento). El precio negociado de los servicios usa el tope configurado, sin mirar "activo".
def get_max_descuento_usuario(db: Session, id_usuario: int, id_emp: int, solo_activos: bool = False):
    if usuario_es_superadmin(db, id_usuario, id_emp):
        return True, None

    consulta = (
        db.query(func.max(model_confcomercial.ConfComercialDctoRol.max_descuento))
        .join(model_rol.RolXUsuario, model_rol.RolXUsuario.id_rol == model_confcomercial.ConfComercialDctoRol.id_rol)
        .filter(
            model_rol.RolXUsuario.id_usuario == id_usuario,
            model_confcomercial.ConfComercialDctoRol.id_emp == id_emp)
    )
    if solo_activos:
        consulta = consulta.filter(model_confcomercial.ConfComercialDctoRol.activo.is_(True))
    return False, consulta.scalar() or 0


# Rechaza la venta si algun descuento (del encabezado o de una linea) supera el
# maximo del rol del usuario. Es la validacion que cuenta: el formulario ya avisa
# al digitar, pero esto no se puede saltar llamando la API directamente.
def validar_descuento_venta(db: Session, id_usuario: int, id_emp: int, porc_encabezado, porc_lineas) -> None:
    ilimitado, maximo = get_max_descuento_usuario(db, id_usuario, id_emp, solo_activos=True)
    if ilimitado:
        return
    mayor = max([porc_encabezado or 0, *[p or 0 for p in porc_lineas]])
    if mayor > maximo:
        if not maximo:
            raise HTTPException(status_code=400, detail="Tu rol no tiene permiso para aplicar descuentos.")
        raise HTTPException(
            status_code=400,
            detail=f"Tu rol solo permite descuentos de hasta {maximo.normalize():f}%.")


# Precio de las lineas de venta (venta directa, POS y edicion):
#   1. Una linea con precio $0 se rechaza salvo que la empresa tenga encendido "precio cero editable"
#      (m_confcomercial.precio_cero_editable): ese interruptor decide si se puede vender sin precio.
#   2. El precio de un SERVICIO se puede negociar en la venta: subirlo es libre; bajarlo cuenta como
#      descuento y lo limita el tope del rol (el mismo de validar_descuento_venta), sumado al % de
#      descuento de la propia linea. Superadmin: sin tope. Los productos conservan el precio de la lista.
def validar_precios_venta(db: Session, id_usuario: int, id_emp: int, venta) -> None:
    lineas = [d for d in venta.detalles if d.cantidad and d.cantidad > 0]
    if not lineas:
        return

    cero_editable = bool(db.execute(
        text("SELECT precio_cero_editable FROM m_confcomercial WHERE id_emp = :id_emp"), {"id_emp": id_emp}).scalar())
    if not cero_editable:
        sin_precio = sorted({d.id_articulo for d in lineas if (d.precio_unit or 0) <= 0})
        if sin_precio:
            codigos = [r[0] for r in db.execute(
                text("SELECT cod_articulo FROM m_articulos WHERE id_articulo = ANY(:ids) AND id_emp = :id_emp ORDER BY cod_articulo"),
                {"ids": sin_precio, "id_emp": id_emp})]
            raise HTTPException(
                status_code=400,
                detail=f"El articulo {', '.join(codigos)} tiene precio $0. Cargale un precio en la lista o activa "
                       f"\"precio cero editable\" en Configuracion Comercial.")

    ilimitado, maximo = get_max_descuento_usuario(db, id_usuario, id_emp)
    if ilimitado:
        return
    maximo = Decimal(maximo)
    servicios = {r[0] for r in db.execute(text("""
        SELECT a.id_articulo FROM m_articulos a JOIN m_tiposervicio t ON t.id = a.id_tiposervicio
        WHERE a.id_articulo = ANY(:ids) AND a.id_emp = :id_emp AND NOT t.maneja_inventario"""),
        {"ids": [d.id_articulo for d in lineas], "id_emp": id_emp})}
    for d in lineas:
        if d.id_articulo not in servicios or (d.precio_unit or 0) <= 0:
            continue
        precio_lista = db.execute(
            text("SELECT precio FROM ventadisponiblexbodega(:a, :cb, :b, :e, :l)"),
            {"a": d.id_articulo, "cb": d.id_codbarra, "b": venta.id_bodega, "e": venta.id_estado, "l": venta.id_lista or 0}
        ).scalar() or 0
        if precio_lista > 0 and d.precio_unit < precio_lista:
            # % efectivo bajo la lista: la rebaja de precio y el descuento de la linea se componen
            dcto = Decimal(d.porc_dcto or 0)
            efectivo = (1 - (Decimal(d.precio_unit) * (1 - dcto / 100)) / Decimal(precio_lista)) * 100
            if efectivo > maximo + Decimal("0.01"):
                raise HTTPException(
                    status_code=400,
                    detail=f"Tu rol solo permite descuentos de hasta {maximo.normalize():f}%: el precio del servicio "
                           f"(con su descuento) queda {efectivo:.2f}% por debajo de la lista.")


# Configuracion de lotes de la empresa; sin fila guardada devuelve los valores por defecto.
def get_conflotes(db: Session, id_emp: int) -> schema_confcomercial.ConfLotesBase:
    fila = db.query(model_confcomercial.ConfLotes).filter(
        model_confcomercial.ConfLotes.id_emp == id_emp).first()
    if fila is None:
        return schema_confcomercial.ConfLotesBase()
    return schema_confcomercial.ConfLotesBase.model_validate(fila)


# Formato del codigo de los servicios de la empresa (prefijo, longitud); sin fila, el de por defecto (SRV-, 4).
def get_formato_servicio(db: Session, id_emp: int) -> tuple[str, int]:
    return repository_numerador.obtener_formato(
        db, id_emp, repository_numerador.CODIGO_NUMERADOR_SERVICIO,
        repository_numerador.PREFIJO_SERVICIO_DEFECTO, repository_numerador.LONGITUD_SERVICIO_DEFECTO)


# Interruptor "maneja lotes" de la empresa (m_confstock, se edita en Stock > Configuracion).
# Solo se lee aca para decidir si el frontend muestra la pestana "Lotes"; sin fila = apagado.
def get_maneja_lotes(db: Session, id_emp: int) -> bool:
    return bool(db.execute(
        text("SELECT maneja_lotes FROM m_confstock WHERE id_emp = :id_emp"),
        {"id_emp": id_emp}
    ).scalar())


def get_roles_descuento(db: Session, id_emp: int):
    return (
        db.query(model_confcomercial.ConfComercialDctoRol)
        .options(joinedload(model_confcomercial.ConfComercialDctoRol.rol))
        .filter(model_confcomercial.ConfComercialDctoRol.id_emp == id_emp)
        .order_by(model_confcomercial.ConfComercialDctoRol.id_rol)
        .all()
    )


# Upsert: m_confcomercial es un singleton por empresa (PK = id_emp), asi que
# no hay distincion create/edit real - la primera vez que la empresa guarda su
# configuracion se crea la fila, despues siempre se actualiza la misma.
def upsert_confcomercial(db: Session, id_emp: int, obj: schema_confcomercial.ConfComercialBase):
    existente = db.query(model_confcomercial.ConfComercial).filter(
        model_confcomercial.ConfComercial.id_emp == id_emp
    ).first()

    valor_actual = bool(existente.precio_incluye_iva) if existente else False
    if obj.precio_incluye_iva != valor_actual and existen_precios(db, id_emp):
        raise TransaccionValidationError(
            "ERR_VAL: No se puede cambiar si los precios incluyen IVA: la empresa ya tiene precios "
            "cargados en sus listas y cambiar la marca los reinterpretaria."
        )

    if existente is None:
        existente = model_confcomercial.ConfComercial(id_emp=id_emp)
        db.add(existente)

    existente.precio_cero_editable = obj.precio_cero_editable
    existente.precio_incluye_iva = obj.precio_incluye_iva
    existente.reimpresion_factura_permitida = obj.reimpresion_factura_permitida
    existente.id_bodega_devoluciones = obj.id_bodega_devoluciones or None
    existente.logs = _limitar_logs([log.model_dump() for log in obj.logs])
    existente.fecha_mod = obj.fecha_mod

    # Borrar e reinsertar la grilla completa - single round-trip para todo
    # el formulario (config + grilla de roles en una sola llamada de guardado).
    db.query(model_confcomercial.ConfComercialDctoRol).filter(
        model_confcomercial.ConfComercialDctoRol.id_emp == id_emp
    ).delete()

    for item in obj.roles_descuento:
        db.add(model_confcomercial.ConfComercialDctoRol(
            id_emp=id_emp,
            id_rol=item.id_rol,
            max_descuento=item.max_descuento,
            activo=item.activo
        ))

    # Pestana "Lotes" (m_conflotes, una fila por empresa) en la misma transaccion.
    lotes = db.query(model_confcomercial.ConfLotes).filter(
        model_confcomercial.ConfLotes.id_emp == id_emp).first()
    if lotes is None:
        lotes = model_confcomercial.ConfLotes(id_emp=id_emp)
        db.add(lotes)
    lotes.lote_modo = obj.lotes.lote_modo
    lotes.dias_amarillo = obj.lotes.dias_amarillo
    lotes.dias_rojo = obj.lotes.dias_rojo
    lotes.color_verde = obj.lotes.color_verde
    lotes.color_amarillo = obj.lotes.color_amarillo
    lotes.color_rojo = obj.lotes.color_rojo
    lotes.color_vencido = obj.lotes.color_vencido
    lotes.logs = _limitar_logs([log.model_dump() for log in obj.logs])
    lotes.fecha_mod = obj.fecha_mod or datetime.utcnow()

    # Formato del codigo de los servicios (numerador SERVICIO), en la misma transaccion
    repository_numerador.guardar_formato(
        db, id_emp, repository_numerador.CODIGO_NUMERADOR_SERVICIO, obj.prefijo_servicio, obj.longitud_servicio)

    db.commit()
    db.refresh(existente)
    return existente
