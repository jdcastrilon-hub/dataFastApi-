from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.database import get_db
from . import repository_prestamo, schema_prestamo
from app.core.auth import security
from app.core.auth.permisos import verificar_permiso

# Codigo del formulario en md_menu (matriz de permisos)
MENU_CODIGO = "PRE_CONTRATOS"

# Fase 1 (2026-09-17): solo originar y consultar. Retanqueo y ajuste de
# cuotas (endpoints PUT/POST adicionales de la spec) quedan para la fase 2,
# junto con sp_prestamo_desembolso.
router = APIRouter(
    prefix="/prestamos",
    tags=["Prestamos"])


@router.get("/pagination", response_model=schema_prestamo.PaginatedPrestamoResponse)
def listar_prestamos_paginacion(
    page: int = Query(0, ge=0),
    size: int = Query(10, ge=1),
    texto: str = Query(None),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    return repository_prestamo.get_prestamos_paginated(db, page, size, contexto.id_emp, texto)


@router.get("/search", response_model=schema_prestamo.PrestamoResponse)
def obtener_prestamo(id: int, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Detalle de un contrato, con su cronograma de cuotas anidado."""
    bd_prestamo = repository_prestamo.get_prestamo_by_id(db, id_trans=id)
    if bd_prestamo is None or bd_prestamo.id_emp != contexto.id_emp:
        raise HTTPException(status_code=404, detail="Prestamo no encontrado")
    return bd_prestamo


@router.post("/save")
def crear_prestamo(prestamo: schema_prestamo.PrestamoCreate, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Origina un prestamo (cabecera + cronograma). No se atrapa la excepcion
    aqui a proposito: el manejador global responde con el mensaje amigable
    especifico (ver nota en crear_compra sobre este criterio)."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "CREAR")
    bd_prestamo = repository_prestamo.create_prestamo(db=db, id_emp=contexto.id_emp, obj=prestamo)
    return {
        "status": "success",
        "message": "Prestamo originado exitosamente",
        "data": {"idTrans": bd_prestamo.id_trans}
    }
