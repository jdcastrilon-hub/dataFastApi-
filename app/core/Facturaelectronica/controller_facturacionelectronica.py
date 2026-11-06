from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.auth import security
from app.core.auth.permisos import verificar_permiso
from app.database import get_db
from . import preflight, repository_facturacionelectronica, schema_facturacionelectronica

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
