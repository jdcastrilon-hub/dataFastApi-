from typing import List, Literal, Optional
from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session
from app.database import get_db
from app.core.auth import security
from . import repository_conteo, schema_conteo

# Pantalla "2. Carga de resultado" (Inventario > Procesos > Toma Inventario).
# Sin verificar_permiso a proposito, igual que el paso 1 (decision del usuario, 2026-11-14).

router = APIRouter(
    prefix="/bodega/cargaresultado",
    tags=["Stock - Inventario Fisico - Carga de resultado"])

MEDIA_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/combo", response_model=List[schema_conteo.InventarioAbiertoCombo])
def listar_inventarios_abiertos(
    incluir: Optional[int] = None,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Inventarios en curso de la empresa activa (selector de la pantalla). `incluir` agrega uno cerrado
    para consultarlo en solo lectura desde el paso 1."""
    return repository_conteo.get_combo_abiertos(db, contexto.id_emp, incluir)


@router.get("/avance", response_model=schema_conteo.AvanceConteoResponse)
def obtener_avance(
    id_trans: int,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Cabecera del inventario y avance del conteo por equipo ("Equipo 1: 40 de 60")."""
    return repository_conteo.get_avance(db, id_trans, contexto.id_emp)


@router.get("/excel")
def descargar_excel_equipo(
    id_trans: int,
    nro_equipo: int,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Excel de conteo de un equipo (si ya subio conteo, viene con lo ya digitado)."""
    buffer, nombre = repository_conteo.generar_excel(db, id_trans, contexto.id_emp, nro_equipo)
    return Response(content=buffer.getvalue(), media_type=MEDIA_XLSX,
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@router.get("/excel-zip")
def descargar_excel_todos(
    id_trans: int,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Un ZIP con el Excel de cada equipo."""
    buffer, nombre = repository_conteo.generar_zip(db, id_trans, contexto.id_emp)
    return Response(content=buffer.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@router.post("/cargar", response_model=schema_conteo.ResultadoCargaConteo)
def cargar_conteo(
    id_trans: int = Form(...),
    nro_equipo: int = Form(...),
    archivo: UploadFile = File(...),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Valida el Excel de un equipo y, si no tiene errores, reemplaza el conteo de ese equipo.
    Con errores devuelve status='error' + la lista de filas y no graba nada."""
    contenido = archivo.file.read()
    return repository_conteo.cargar_conteo(
        db, id_trans, contexto.id_emp, contexto.usuario.usuario, nro_equipo, archivo.filename, contenido)


@router.get("/diferencias", response_model=schema_conteo.PaginatedDiferenciasResponse)
def obtener_diferencias(
    id_trans: int,
    page: int = Query(0, ge=0),
    size: int = Query(25, ge=1, le=200),
    filtro: Literal["TODAS", "CON_DIFERENCIA", "FUERA_TOLERANCIA", "SIN_CONTAR"] = "TODAS",
    id_categoria: Optional[int] = None,
    id_subcategoria: Optional[int] = None,
    texto: Optional[str] = None,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Grilla de revision: teorica + movimientos posteriores a la foto vs conteo (o reconteo), paginada,
    con filtros, y los totales de TODO el inventario (no solo de la pagina)."""
    return repository_conteo.get_diferencias(
        db, id_trans, contexto.id_emp, page, size, filtro, id_categoria, id_subcategoria, texto)


@router.put("/reconteo")
def guardar_reconteo(
    obj: schema_conteo.ReconteoRequest,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Guarda (o borra) el reconteo de una linea desde la grilla."""
    return repository_conteo.guardar_reconteo(db, obj.id_trans, contexto.id_emp, obj.linea, obj.cant_reconteo)


@router.post("/aprobar", response_model=schema_conteo.ResultadoAprobacion)
def aprobar_inventario(
    id_trans: int,
    confirmar_sin_contar: bool = False,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Aprueba y cierra el inventario: genera los movimientos de stock (sobrantes entran, faltantes salen) con
    el propio inventario como documento. Con lineas sin contar exige confirmar_sin_contar=true."""
    return repository_conteo.aprobar_inventario(
        db, id_trans, contexto.id_emp, contexto.usuario.usuario, confirmar_sin_contar)


@router.post("/finalizar")
def finalizar_conteo(
    id_trans: int,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Da por terminado el conteo (estado CONTADO) aunque queden lineas sin contar."""
    return repository_conteo.finalizar_conteo(db, id_trans, contexto.id_emp)
