from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.auth import security
from app.database import get_db
from . import repository_dian, schema_dian

router = APIRouter(
    prefix="/core/dian",
    tags=["Core - Catalogos DIAN"])


@router.get("/catalogo/listCombo", response_model=List[schema_dian.DianCatalogoCombo])
def list_catalogo_combo(
    tipo: str = Query(..., description="UNIDAD_MEDIDA, MEDIO_PAGO, TIPO_DOCUMENTO, IMPUESTO o PAIS"),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Valores activos de un tipo del catalogo DIAN. Es referencia global (igual para
    todas las empresas), por eso no filtra por id_emp: solo exige sesion valida."""
    return repository_dian.get_catalogo_combo(db, tipo)
