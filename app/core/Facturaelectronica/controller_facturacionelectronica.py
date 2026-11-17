from typing import List

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.auth import security
from app.core.auth.permisos import verificar_permiso
from app.database import get_db
from sqlalchemy import text

from . import emision, preflight, proveedores, repository_facturacionelectronica, schema_facturacionelectronica
from .proveedor_base import ErrorProveedor

# Codigo del formulario en md_menu (matriz de permisos)
MENU_CODIGO = "VEN_FE"

router = APIRouter(
    prefix="/comercial/facturacionelectronica",
    tags=["Comercial - Facturacion electronica"])


@router.get("/proveedores", response_model=List[schema_facturacionelectronica.ProveedorFECombo])
def listar_proveedores(
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Proveedores de facturacion electronica soportados (catalogo global)."""
    return repository_facturacionelectronica.get_proveedores(db)


@router.get("/rangos", response_model=schema_facturacionelectronica.RangosProveedorRespuesta)
def listar_rangos(
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Rangos de numeracion de FACTURA que tiene la empresa en su proveedor, para enlazarlos con una resolucion
    (pantalla Resoluciones: al elegir uno se llenan solas las columnas). Consulta al proveedor. Sin configuracion o
    si el proveedor no responde NO falla: devuelve la lista vacia con el motivo."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, "VEN_RESOL", "EDITAR")
    conf = repository_facturacionelectronica.get_conf(db, contexto.id_emp)
    if conf is None or not repository_facturacionelectronica.get_credenciales(db, contexto.id_emp):
        return schema_facturacionelectronica.RangosProveedorRespuesta(configurado=False)
    adaptador, cx, _ = proveedores.conexion_de_empresa(db, contexto.id_emp)
    db.close()                      # no se retiene la conexion mientras se espera al proveedor
    try:
        rangos = adaptador.listar_rangos(cx)
    except ErrorProveedor as e:
        return schema_facturacionelectronica.RangosProveedorRespuesta(
            configurado=True, mensaje=f"No se pudo consultar los rangos al proveedor: {e.detalle}")
    return schema_facturacionelectronica.RangosProveedorRespuesta(
        configurado=True, rangos=[schema_facturacionelectronica.RangoProveedorRespuesta.model_validate(r) for r in rangos])


# Quien puede editar la venta puede pedir que se reenvie su factura: se exige el mismo permiso del formulario de la venta
MENU_DE_LA_VENTA = {"VentaPOS": "VEN_POS", "VentaDirect": "VEN_DIRECT"}


@router.post("/reenviar/{id_trans}")
def reenviar_factura(
        id_trans: int,
        tareas: BackgroundTasks,
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Boton «Reenviar» del monitor de ventas: reintenta la factura electronica de la venta (corregidos los datos que
    la detenian). La deja pendiente y la envia en segundo plano; el worker es el respaldo."""
    vista = db.execute(
        text("SELECT vista FROM t_facturas WHERE id_emp = :e AND id_trans = :t"),
        {"e": contexto.id_emp, "t": id_trans}).scalar()
    if vista is None:
        raise HTTPException(status_code=404, detail="Venta no encontrada")
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_DE_LA_VENTA.get(vista, "VEN_DIRECT"), "EDITAR")
    repository_facturacionelectronica.reencolar(db, contexto.id_emp, id_trans, contexto.usuario.usuario)
    db.commit()
    tareas.add_task(emision.intentar_ahora, contexto.id_emp, id_trans, "monitor")
    return {"status": "success", "message": "La factura se está reenviando.", "data": None}


@router.get("/eventos/{id_trans}", response_model=List[schema_facturacionelectronica.EventoFE])
def listar_eventos(
        id_trans: int,
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Linea de tiempo de la factura electronica de una venta (de la mas antigua a la mas reciente): creada, cada intento
    de envio con su resultado y duracion, reenvios, ediciones. La empresa sale del token."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "VER")
    return repository_facturacionelectronica.get_eventos(db, contexto.id_emp, id_trans)


@router.get("/config", response_model=schema_facturacionelectronica.ConfFERespuesta)
def obtener_config(
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Configuracion de la empresa activa. Es un singleton por empresa: si todavia no se
    ha guardado devuelve los valores por defecto. Las credenciales NUNCA se devuelven,
    solo si ya estan guardadas."""
    return repository_facturacionelectronica.respuesta_conf(db, contexto.id_emp)


@router.put("/config")
def guardar_config(
        obj: schema_facturacionelectronica.ConfFEGuardar,
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Guarda la configuracion y, si vienen, reemplaza las credenciales (cifradas)."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "EDITAR")
    # Al ACTIVAR (o al cambiar credenciales de una empresa activa) se revisa antes que todo este listo: que las
    # credenciales autentiquen, que haya rango y que los maestros tengan sus codigos DIAN.
    actual = repository_facturacionelectronica.get_conf(db, contexto.id_emp)
    if obj.activo and (actual is None or not actual.activo or obj.credenciales is not None):
        problemas = preflight.verificar_activacion(db, contexto.id_emp, obj)
        if problemas:
            raise HTTPException(status_code=400, detail="No se puede activar la facturación electrónica: " + " ".join(problemas))
    repository_facturacionelectronica.upsert_conf(db, contexto.id_emp, obj)
    return {
        "status": "success",
        "message": "Configuración de facturación electrónica guardada exitosamente",
        "data": None
    }
