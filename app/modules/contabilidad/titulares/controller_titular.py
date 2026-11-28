from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.auth import security
from app.database import get_db
from . import repository_titular, schema_titular

router = APIRouter(
    prefix="/contabilidad/titulares",
    tags=["Contabilidad - Titulares"])


@router.get("/pagination", response_model=schema_titular.PaginatedTitularResponse)
def list_paginacion(
    page: int = Query(0, ge=0),
    size: int = Query(10, ge=1, le=200),
    tipo: Optional[str] = Query(None, description="CLIENTE o PROVEEDOR; sin valor, todas las personas"),
    texto: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Terceros posibles de un asiento (selector con grilla). Solo de la empresa activa, que sale del token."""
    return repository_titular.get_paginated(db, page, size, contexto.id_emp, tipo, texto)
