from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database import get_db
from . import repository_ajusteprecio, schema_ajusteprecio
from app.modules.core.usuarios import model_usuario
from app.core.auth import security
from app.modules.core.informes.repository_informe import verificar_informe

router = APIRouter(
    prefix="/comercial/ajusteprecio",
    tags=["comercial - Ajuste Precio"])


@router.post("/save")
def save(ajuste: schema_ajusteprecio.AjustePrecioBase, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Crea un ajuste de precio manual. No se atrapa la excepcion aqui a
    proposito: los errores de integridad los resuelve el manejador global."""
    verificar_informe(db, contexto.usuario.id_usuario, contexto.id_emp, "REP_PRECIOS.AJUSTAR_PRECIO")
    ajuste.id_emp = contexto.id_emp  # la empresa sale del token, no del body
    repository_ajusteprecio.create_ajuste(db=db, obj=ajuste)
    return {
        "status": "success",
        "message": "Ajuste de precio aplicado exitosamente",
        "data": None
    }
