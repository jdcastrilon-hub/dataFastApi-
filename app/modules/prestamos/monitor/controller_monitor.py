from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.database import get_db
from . import repository_monitor, schema_monitor
from app.core.auth import security

# Sin /filtros: el unico catalogo del informe (estado del contrato) es fijo, y
# los clientes se buscan con el combo-cliente ya existente.
from app.modules.core.informes.repository_informe import verificar_informe
router = APIRouter(
    prefix="/prestamos/monitor",
    tags=["Prestamos - Monitor"])


@router.get("/contratos", response_model=schema_monitor.MonitorContratos)
def get_contratos(
    fecha_inicial: Optional[date] = None,
    fecha_final: Optional[date] = None,
    estado: str = Query("TODOS"),
    clientes: List[int] = Query([]),
    page: int = Query(0, ge=0),
    size: int = Query(10, ge=1),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)
):
    verificar_informe(db, contexto.usuario.id_usuario, contexto.id_emp, "REP_CONTRATOS.VER")
    return repository_monitor.get_contratos(
        db, contexto.id_emp, fecha_inicial, fecha_final, estado, clientes, page, size
    )


@router.get("/contratos/export")
def exportar_contratos(
    fecha_inicial: Optional[date] = None,
    fecha_final: Optional[date] = None,
    estado: str = Query("TODOS"),
    clientes: List[int] = Query([]),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)
):
    verificar_informe(db, contexto.usuario.id_usuario, contexto.id_emp, "REP_CONTRATOS.EXPORTAR")
    filas = repository_monitor.get_contratos_export_data(
        db, contexto.id_emp, fecha_inicial, fecha_final, estado, clientes
    )
    buffer = repository_monitor.generar_excel_contratos(filas)
    return Response(
        content=buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="contratos_prestamos.xlsx"'}
    )
