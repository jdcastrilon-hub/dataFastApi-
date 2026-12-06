from fastapi import APIRouter, Depends, HTTPException, Response, status,Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from app.database import get_db
from . import repository_ajustecosto ,schema_ajustecosto
from app.modules.core.usuarios import model_usuario
from app.core.auth import security
from app.modules.core.informes.repository_informe import verificar_informe

router = APIRouter(
    prefix="/compras/ajustecosto",
    tags=["compras - Ajuste Costo"])

@router.post("/save")
def save(ajuste: schema_ajustecosto.AjusteBase, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Crea una nueva bodega y retorna el objeto con su ID generado."""
    verificar_informe(db, contexto.usuario.id_usuario, contexto.id_emp, "REP_COSTOS.AJUSTAR_COSTO")
    ajuste.id_emp = contexto.id_emp  # la empresa sale del token, no del body
    repository_ajustecosto.create_ajuste(db=db, obj=ajuste)
    return {
            "status": "success",
            "message": "Ajuste creado exitosamente",
            "data": None  # Omites el objeto completo para ahorrar recursos
    }
