from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import security
from app.core.auth.permisos import verificar_permiso
from app.database import get_db
from . import repository_confimpresion, schema_confimpresion

# La seccion «Impresion» vive en la pantalla de facturacion electronica: mismo codigo de menu / permisos
MENU_CODIGO = "VEN_FE"

router = APIRouter(
    prefix="/comercial/confimpresion",
    tags=["Comercial - Configuracion de impresion"])


@router.get("/config", response_model=schema_confimpresion.ConfImpresionRespuesta)
def obtener_config(
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Configuracion de impresion de la empresa activa (singleton; sin guardar aun = valores por defecto)."""
    return repository_confimpresion.respuesta_conf(db, contexto.id_emp)


@router.put("/config")
def guardar_config(
        obj: schema_confimpresion.ConfImpresionGuardar,
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "EDITAR")
    repository_confimpresion.upsert_conf(db, contexto.id_emp, obj)
    return {"status": "success", "message": "Configuracion de impresion guardada exitosamente", "data": None}


@router.get("/datos-impresion", response_model=schema_confimpresion.DatosImpresion)
def obtener_datos_impresion(
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Datos del emisor, configuracion y logo para armar la tirilla/carta. Lo pide el navegador una vez y lo
    guarda en cache. Cualquier usuario de la empresa puede leerlo (los cajeros imprimen)."""
    return repository_confimpresion.datos_impresion(db, contexto.id_emp)
