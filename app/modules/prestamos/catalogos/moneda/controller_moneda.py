from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from typing import List
from app.database import get_db
from . import repository_moneda, schema_moneda
from app.core.auth import security

# Catalogo per-empresa de solo lectura (mantenimiento vía migración/plataforma
# por ahora, sin pantalla CRUD todavía). Sembrado con COP para toda empresa
# existente al crearse la tabla.
router = APIRouter(
    prefix="/prestamos/moneda",
    tags=["Prestamos - Moneda"])


@router.get("/listCombo", response_model=List[schema_moneda.MonedaCombo])
def listar_monedas(db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Monedas activas de la empresa activa (combo del formulario de Prestamo)."""
    return repository_moneda.get_activas(db, contexto.id_emp)
