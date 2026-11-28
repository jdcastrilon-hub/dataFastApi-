from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.modules.core.usuarios import model_usuario
from app.core.auth import security
from . import repository_cierreturno, schema_cierreturno

router = APIRouter(
    prefix="/comercial/cierreturno",
    tags=["Comercial - Cierre de Turno"])


@router.get("/pagination", response_model=schema_cierreturno.PaginatedCierreResponse)
def list_cierres_paginacion(
    page: int = Query(0, ge=0),
    size: int = Query(10, ge=1),
    texto: str = Query(None),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    return repository_cierreturno.get_cierres_paginated(db, page, size, contexto.id_emp, texto)


@router.get("/resumen", response_model=schema_cierreturno.ResumenCierre)
def resumen_cierre(
    idTurno: int,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Agrupado de td_abrirturno (por concepto/medio de pago/signo) que alimenta
    la grilla del formulario de cierre - no persiste nada, es solo lectura."""
    return repository_cierreturno.get_resumen_cierre(db, id_turno=idTurno, id_emp=contexto.id_emp)


@router.post("/arqueo")
def registrar_arqueo(
    arqueo: schema_cierreturno.ArqueoCreate,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Arqueo ciego: guarda el conteo de efectivo del cajero ANTES de que vea el
    valor del sistema. Una sola vez por turno (sin reconteo); despues de esto,
    /resumen ya devuelve las lineas y la diferencia."""
    repository_cierreturno.registrar_arqueo(db, id_emp=contexto.id_emp, usuario=contexto.usuario.usuario, obj=arqueo)
    return {
        "status": "success",
        "message": "Arqueo registrado",
        "data": None
    }


@router.get("/detalleconcepto", response_model=list[schema_cierreturno.DetalleConceptoLinea])
def detalle_concepto(
    idTurno: int,
    concepto: str,
    idMediopago: int,
    signo: int,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Nivel 2 del drill-down de cierre: facturas individuales detras de una
    fila agrupada de la grilla (mismo concepto/medio de pago/signo)."""
    return repository_cierreturno.get_detalle_concepto(db, id_turno=idTurno, concepto=concepto, id_mediopago=idMediopago, signo=signo, id_emp=contexto.id_emp)


@router.get("/search", response_model=schema_cierreturno.CierreTurnoBase)
def obtener_cierre(
    id: int,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    bd_cierre = repository_cierreturno.get_cierre_by_id(db, id=id, id_emp=contexto.id_emp)
    if bd_cierre is None:
        raise HTTPException(status_code=404, detail="Cierre no encontrado")
    return bd_cierre


@router.get("/impresion", response_model=schema_cierreturno.CierreImpresion)
def datos_impresion_cierre(
    id_trans: int,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """El cierre listo para imprimir su tirilla (docs/tecnica/specs/core/reportes-impresion.md)."""
    return repository_cierreturno.get_cierre_impresion(db, contexto.id_emp, id_trans)


@router.post("/save")
def crear_cierre(
    cierre: schema_cierreturno.CierreTurnoCreate,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Cierra un turno: guarda cabecera+detalle ya agrupado (ver /resumen) y llama
    sp_comercial_cierreturno, que traslada el dinero a p_movimientocajas y marca
    t_abrirturno.status=false."""
    bd_cierre = repository_cierreturno.create_cierre(db=db, obj=cierre, id_emp=contexto.id_emp)
    return {
        "status": "success",
        "message": "Turno cerrado exitosamente",
        "data": {"idTrans": bd_cierre.id_trans}
    }
