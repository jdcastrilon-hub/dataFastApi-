from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database import get_db
from . import repository_confcomercial, schema_confcomercial
from app.core.auth import security
from app.core.auth.permisos import verificar_permiso

# Codigo del formulario en md_menu (matriz de permisos). Solo se exige al guardar: la lectura la
# usan tambien las pantallas de proceso (ventas, compras).
MENU_CODIGO = "VEN_CONF"

router = APIRouter(
    prefix="/comercial/confcomercial",
    tags=["Comercial - Configuracion"])


@router.get("/search", response_model=schema_confcomercial.ConfComercialBase)
def obtener_confcomercial(
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Configuracion comercial de la empresa activa. Es un singleton por
    empresa - si todavia no se ha guardado ninguna, devuelve los valores
    por defecto (deny by default) en vez de un 404."""
    db_conf = repository_confcomercial.get_confcomercial(db, contexto.id_emp)
    roles = repository_confcomercial.get_roles_descuento(db, contexto.id_emp)
    roles_dto = [schema_confcomercial.DctoRolBase.model_validate(r) for r in roles]

    bloqueado = repository_confcomercial.existen_precios(db, contexto.id_emp)

    lotes_dto = repository_confcomercial.get_conflotes(db, contexto.id_emp)
    maneja_lotes = repository_confcomercial.get_maneja_lotes(db, contexto.id_emp)
    prefijo_servicio, longitud_servicio = repository_confcomercial.get_formato_servicio(db, contexto.id_emp)

    if db_conf is None:
        return schema_confcomercial.ConfComercialBase(
            idEmp=contexto.id_emp,
            rolesDescuento=roles_dto,
            precioIncluyeIvaBloqueado=bloqueado,
            lotes=lotes_dto,
            manejaLotes=maneja_lotes,
            prefijoServicio=prefijo_servicio,
            longitudServicio=longitud_servicio
        )

    data = schema_confcomercial.ConfComercialBase.model_validate(db_conf)
    data.roles_descuento = roles_dto
    data.precio_incluye_iva_bloqueado = bloqueado
    data.lotes = lotes_dto
    data.maneja_lotes = maneja_lotes
    data.prefijo_servicio = prefijo_servicio
    data.longitud_servicio = longitud_servicio
    return data


@router.get("/lotes", response_model=schema_confcomercial.ConfLotesBase)
def obtener_conflotes(
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Modo de seleccion de lote y semaforo de vencimiento de la empresa activa. Lo leen
    las pantallas de venta (venta directa / POS); sin configuracion guardada devuelve los
    valores por defecto (modo manual, semaforo 30/3 dias)."""
    return repository_confcomercial.get_conflotes(db, contexto.id_emp)


@router.get("/mi-descuento", response_model=schema_confcomercial.MiDescuento)
def mi_descuento(
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Maximo % de descuento que el usuario autenticado puede dar segun su rol
    (superadmin: sin tope). Lo usan las pantallas de venta para validar al digitar."""
    ilimitado, maximo = repository_confcomercial.get_max_descuento_usuario(
        db, contexto.usuario.id_usuario, contexto.id_emp)
    _, maximo_venta = repository_confcomercial.get_max_descuento_usuario(
        db, contexto.usuario.id_usuario, contexto.id_emp, solo_activos=True)
    return schema_confcomercial.MiDescuento(ilimitado=ilimitado, maxDescuento=maximo, maxDescuentoVenta=maximo_venta)


@router.put("/save")
def guardar_confcomercial(
    obj: schema_confcomercial.ConfComercialBase,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Guarda la configuracion comercial y la grilla completa de roles con
    descuento en una sola llamada (single round-trip)."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "EDITAR")
    repository_confcomercial.upsert_confcomercial(db, contexto.id_emp, obj)
    return {
        "status": "success",
        "message": "Configuracion comercial guardada exitosamente",
        "data": None
    }
