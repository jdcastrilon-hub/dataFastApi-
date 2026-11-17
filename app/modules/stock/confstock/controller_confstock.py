from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database import get_db
from app.core.auth import security
from app.core.auth.permisos import verificar_permiso
from . import repository_confstock, schema_confstock

# Codigo del formulario en md_menu (matriz de permisos)
MENU_CODIGO = "INV_CONF"

router = APIRouter(
    prefix="/bodega/confstock",
    tags=["Stock - Configuracion"])


@router.get("/search", response_model=schema_confstock.ConfStockBase)
def obtener_confstock(
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Configuracion de Stock de la empresa activa. Singleton por empresa: si todavia no
    se ha guardado ninguna, devuelve los valores por defecto en vez de un 404."""
    return repository_confstock.get_confstock(db, contexto.id_emp)


@router.put("/save")
def guardar_confstock(
    obj: schema_confstock.ConfStockBase,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Guarda la configuracion de Stock (general + inventario fisico) en una sola llamada."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "EDITAR")
    repository_confstock.upsert_confstock(db, contexto.id_emp, obj)
    return {
        "status": "success",
        "message": "Configuracion de stock guardada exitosamente",
        "data": None
    }
