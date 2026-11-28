from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.auth import security
from app.core.auth.permisos import verificar_permiso
from app.database import get_db
from . import repository_comprobante, schema_comprobante

# Codigo del formulario en md_menu (matriz de permisos)
MENU_CODIGO = "CON_COMP"

router = APIRouter(
    prefix="/contabilidad/comprobantes",
    tags=["Contabilidad - Comprobantes"])


@router.get("/pagination", response_model=schema_comprobante.PaginatedComprobanteResponse)
def list_paginacion(
    page: int = Query(0, ge=0),
    size: int = Query(10, ge=1),
    texto: str = Query(None),
    id_tipocomprobante: Optional[int] = Query(None, alias="idTipocomprobante"),
    desde: Optional[date] = Query(None),
    hasta: Optional[date] = Query(None),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    return repository_comprobante.get_paginated(
        db, page, size, contexto.id_emp, texto, id_tipocomprobante, desde, hasta)


@router.get("/tipos", response_model=List[schema_comprobante.TipoManualCombo])
def tipos_manuales(db: Session = Depends(get_db),
                   contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Tipos de comprobante activos que permiten asiento manual (selector del formulario)."""
    return repository_comprobante.get_tipos_manuales(db, contexto.id_emp)


@router.get("/search", response_model=schema_comprobante.ComprobanteResponse)
def obtener(id_trans: int, db: Session = Depends(get_db),
            contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Un comprobante con sus lineas. De otra empresa se trata como si no existiera."""
    db_obj = repository_comprobante.get_one(db, id_trans, contexto.id_emp)
    if db_obj is None:
        raise HTTPException(status_code=404, detail="Comprobante no encontrado")
    return db_obj


@router.get("/impresion", response_model=schema_comprobante.ComprobanteImpresion)
def impresion(id_trans: int, db: Session = Depends(get_db),
              contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """El comprobante con todo resuelto para armar su reporte en PDF (ver specs/core/reportes-impresion.md).
    Solo lectura; de otra empresa se trata como si no existiera."""
    db_obj = repository_comprobante.get_impresion(db, id_trans, contexto.id_emp)
    if db_obj is None:
        raise HTTPException(status_code=404, detail="Comprobante no encontrado")
    return db_obj


@router.post("/save")
def crear(obj: schema_comprobante.ComprobanteCreate, db: Session = Depends(get_db),
          contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Crea y contabiliza un comprobante manual. La empresa sale del token y el numero se asigna aqui, en la
    misma transaccion (sin saltos). No se atrapan excepciones de BD a proposito: los handlers globales
    devuelven el mensaje amigable, incluidos los ERR_VAL de sp_contable_comprobante."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "CREAR")
    creado = repository_comprobante.create(db, obj, contexto.id_emp, contexto.usuario.usuario)
    return {
        "status": "success",
        "message": f"Comprobante {creado.tipo_comprobante} {creado.nro_comprobante} creado exitosamente",
        "data": {"idTrans": creado.id_trans, "tipoComprobante": creado.tipo_comprobante,
                 "nroComprobante": creado.nro_comprobante}
    }


@router.put("/edit")
def editar(id_trans: int, obj: schema_comprobante.ComprobanteCreate, db: Session = Depends(get_db),
           contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    if repository_comprobante.get_cabecera(db, id_trans, contexto.id_emp) is None:
        raise HTTPException(status_code=404, detail="Comprobante no encontrado")
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "EDITAR")
    repository_comprobante.update(db, id_trans, contexto.id_emp, obj, contexto.usuario.usuario)
    return {"status": "success", "message": "Comprobante editado exitosamente", "data": None}


@router.post("/eliminar")
def eliminar(id_trans: int, obj: schema_comprobante.EliminarComprobante, db: Session = Depends(get_db),
             contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Elimina un comprobante de un periodo abierto con su motivo (queda constancia). Es POST y no DELETE
    porque lleva cuerpo."""
    if repository_comprobante.get_cabecera(db, id_trans, contexto.id_emp) is None:
        raise HTTPException(status_code=404, detail="Comprobante no encontrado")
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "ELIMINAR")
    repository_comprobante.delete(db, id_trans, contexto.id_emp, obj.motivo, contexto.usuario.usuario)
    return {"status": "success", "message": "Comprobante eliminado exitosamente", "data": None}
