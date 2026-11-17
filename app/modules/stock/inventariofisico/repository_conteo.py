import io
import zipfile
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session
from app.exceptions import TransaccionValidationError
from . import excel_conteo

MAX_ERRORES_MOSTRADOS = 50


# ---------------------------------------------------------------- consultas base
def _cabecera(db: Session, id_trans: int, id_emp: int) -> Dict[str, Any]:
    cab = db.execute(text("""
        SELECT t.id_trans, t.id_emp, t.nro_docum, t.id_bodega, t.id_estado, b.nom_bodega, e.nom_estado, t.fecha_foto,
               t.estado_inventario, t.conteo_ciego, t.tolerancia_pct, t.tolerancia_valor,
               t.fecha_cierre, t.usuario_cierre
        FROM t_inventariofisico t
        JOIN m_bodegas b ON b.id = t.id_bodega
        JOIN m_estados e ON e.id = t.id_estado
        WHERE t.id_trans = :id_trans AND t.id_emp = :id_emp
    """), {"id_trans": id_trans, "id_emp": id_emp}).mappings().first()
    if cab is None:
        raise HTTPException(status_code=404, detail="Inventario no encontrado")
    return dict(cab)


def _lineas_equipo(db: Session, id_trans: int, nro_equipo: int) -> List[Dict[str, Any]]:
    filas = db.execute(text("""
        SELECT D.linea, D.id_lote, D.cant_teorica, D.cant_contada, D.obs_conteo,
               C.nom_categoria, SC.nom_subcategoria, A.cod_articulo, A.nom_articulo,
               CB.cod_barra, U.cod_unidad, L.codigo_lote
        FROM td_inventariofisico D
        JOIN td_inventariofisico_asignacion AG
             ON AG.id_trans = D.id_trans AND AG.id_subcategoria = D.id_subcategoria AND AG.nro_equipo = :equipo
        JOIN m_articulos A ON A.id_articulo = D.id_articulo
        JOIN m_artxcodigobarra CB ON CB.id_articulo = D.id_articulo AND CB.id_codbarra = D.id_codbarra
        JOIN m_subcategorias SC ON SC.id = D.id_subcategoria
        JOIN m_categorias C ON C.id = SC.categoria_id
        LEFT JOIN m_unidades U ON U.id = A.id_unidad
        LEFT JOIN m_lotes L ON L.id = D.id_lote AND D.id_lote <> 0
        WHERE D.id_trans = :id_trans
        ORDER BY D.linea
    """), {"id_trans": id_trans, "equipo": nro_equipo}).mappings().all()
    return [dict(f) for f in filas]


def _equipos(db: Session, id_trans: int) -> Dict[int, Dict[str, Any]]:
    """nro_equipo -> {responsable, integrantes} (tomado de los contadores del inventario)."""
    filas = db.execute(text("""
        SELECT nro_equipo, nombre, es_responsable FROM td_inventariofisico_contador
        WHERE id_trans = :id_trans ORDER BY nro_equipo, es_responsable DESC, linea
    """), {"id_trans": id_trans}).mappings().all()
    equipos: Dict[int, Dict[str, Any]] = {}
    for f in filas:
        e = equipos.setdefault(f["nro_equipo"], {"responsable": None, "integrantes": []})
        if f["es_responsable"]:
            e["responsable"] = f["nombre"]
        else:
            e["integrantes"].append(f["nombre"])
    return equipos


def _validar_equipo(db: Session, id_trans: int, nro_equipo: int) -> Dict[str, Any]:
    equipos = _equipos(db, id_trans)
    if nro_equipo not in equipos:
        raise HTTPException(status_code=404, detail=f"El equipo {nro_equipo} no existe en este inventario.")
    return equipos[nro_equipo]


# ---------------------------------------------------------------- combo y avance
def get_combo_abiertos(db: Session, id_emp: int, incluir_id: Optional[int] = None) -> List[dict]:
    """Inventarios de la empresa que siguen en curso (no CERRADOS). `incluir_id` agrega ademas ese
    inventario aunque este cerrado: el paso 1 lo usa para abrir el resultado en solo lectura."""
    filas = db.execute(text("""
        SELECT t.id_trans, t.nro_docum, b.nom_bodega, t.fecha_foto, t.estado_inventario
        FROM t_inventariofisico t JOIN m_bodegas b ON b.id = t.id_bodega
        WHERE t.id_emp = :id_emp
          AND (t.estado_inventario <> 'CERRADO' OR t.id_trans = :incluir_id)
        ORDER BY t.fecha_foto DESC
        LIMIT 100
    """), {"id_emp": id_emp, "incluir_id": incluir_id}).mappings().all()
    return [dict(f) for f in filas]


def get_avance(db: Session, id_trans: int, id_emp: int) -> dict:
    cab = _cabecera(db, id_trans, id_emp)
    equipos = _equipos(db, id_trans)

    avance = {r["nro_equipo"]: r for r in db.execute(text("""
        SELECT AG.nro_equipo, COUNT(D.linea) AS lineas, COUNT(D.cant_contada) AS contadas
        FROM td_inventariofisico_asignacion AG
        LEFT JOIN td_inventariofisico D ON D.id_trans = AG.id_trans AND D.id_subcategoria = AG.id_subcategoria
        WHERE AG.id_trans = :id_trans
        GROUP BY AG.nro_equipo
    """), {"id_trans": id_trans}).mappings().all()}
    cargas = {r["nro_equipo"]: r for r in db.execute(text("""
        SELECT nro_equipo, fecha_carga, usuario_carga, nombre_archivo
        FROM td_inventariofisico_carga WHERE id_trans = :id_trans
    """), {"id_trans": id_trans}).mappings().all()}

    resultado = []
    for nro, datos in sorted(equipos.items()):
        lineas = avance[nro]["lineas"] if nro in avance else 0
        contadas = avance[nro]["contadas"] if nro in avance else 0
        if lineas == 0 or contadas == lineas:
            estado = "COMPLETO"
        elif contadas == 0:
            estado = "PENDIENTE"
        else:
            estado = "PARCIAL"
        carga = cargas.get(nro)
        resultado.append({
            "nro_equipo": nro, "responsable": datos["responsable"], "integrantes": datos["integrantes"],
            "lineas": lineas, "contadas": contadas, "estado": estado,
            "fecha_carga": carga["fecha_carga"] if carga else None,
            "usuario_carga": carga["usuario_carga"] if carga else None,
            "nombre_archivo": carga["nombre_archivo"] if carga else None,
        })

    return {
        "id_trans": cab["id_trans"], "nro_docum": cab["nro_docum"], "id_bodega": cab["id_bodega"],
        "nom_bodega": cab["nom_bodega"], "nom_estado": cab["nom_estado"], "fecha_foto": cab["fecha_foto"],
        "estado_inventario": cab["estado_inventario"], "conteo_ciego": cab["conteo_ciego"],
        "tolerancia_pct": cab["tolerancia_pct"], "tolerancia_valor": cab["tolerancia_valor"],
        "fecha_cierre": cab["fecha_cierre"], "usuario_cierre": cab["usuario_cierre"],
        "total_lineas": sum(e["lineas"] for e in resultado),
        "total_contadas": sum(e["contadas"] for e in resultado),
        "equipos": resultado,
    }


# ---------------------------------------------------------------- descarga de Excel
def generar_excel(db: Session, id_trans: int, id_emp: int, nro_equipo: int) -> Tuple[io.BytesIO, str]:
    cab = _cabecera(db, id_trans, id_emp)
    datos_equipo = _validar_equipo(db, id_trans, nro_equipo)
    lineas = _lineas_equipo(db, id_trans, nro_equipo)
    if not lineas:
        raise HTTPException(status_code=400, detail=f"El equipo {nro_equipo} no tiene subcategorías asignadas.")
    buffer = excel_conteo.generar_excel_equipo(cab, nro_equipo, datos_equipo["responsable"], lineas)
    return buffer, f"inventario_{cab['nro_docum']}_equipo_{nro_equipo}.xlsx"


def generar_zip(db: Session, id_trans: int, id_emp: int) -> Tuple[io.BytesIO, str]:
    cab = _cabecera(db, id_trans, id_emp)
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as zf:
        for nro_equipo in sorted(_equipos(db, id_trans)):
            if not _lineas_equipo(db, id_trans, nro_equipo):
                continue
            buffer, nombre = generar_excel(db, id_trans, id_emp, nro_equipo)
            zf.writestr(nombre, buffer.getvalue())
    salida.seek(0)
    return salida, f"inventario_{cab['nro_docum']}_conteos.zip"


# ---------------------------------------------------------------- carga del conteo
def _error(mensaje: str, errores: Optional[List[dict]] = None) -> dict:
    return {"status": "error", "message": mensaje, "errores": errores or [],
            "nro_equipo": None, "lineas_contadas": 0, "lineas_vacias": 0, "estado_inventario": None}


def _texto(valor: Any) -> str:
    """Texto comparable de una celda (un codigo de barras numerico puede llegar como 7701001.0)."""
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


def _estado_segun_conteo(db: Session, id_trans: int) -> str:
    total, contadas = db.execute(text("""
        SELECT COUNT(*), COUNT(cant_contada) FROM td_inventariofisico WHERE id_trans = :id_trans
    """), {"id_trans": id_trans}).first()
    return "CONTADO" if total > 0 and total == contadas else "ABIERTO"


def cargar_conteo(db: Session, id_trans: int, id_emp: int, usuario: str, nro_equipo: int,
                  nombre_archivo: Optional[str], contenido: bytes) -> dict:
    """Valida el Excel de un equipo y, si NO tiene errores, reemplaza su conteo (todo o nada)."""
    cab = _cabecera(db, id_trans, id_emp)
    if cab["estado_inventario"] == "CERRADO":
        raise HTTPException(status_code=400, detail="El inventario ya está CERRADO: no admite más conteos.")
    _validar_equipo(db, id_trans, nro_equipo)

    try:
        control, filas = excel_conteo.leer_excel_conteo(contenido)
    except excel_conteo.ArchivoInvalido as e:
        return _error(str(e))

    try:
        mismo_inventario = int(control.get("id_trans")) == id_trans and int(control.get("id_emp")) == id_emp
        equipo_archivo = int(control.get("nro_equipo"))
    except (TypeError, ValueError):
        return _error("El archivo no corresponde a un Excel de conteo descargado desde este inventario.")
    if not mismo_inventario:
        return _error("El archivo pertenece a otro inventario.")
    if equipo_archivo != nro_equipo:
        return _error(f"El archivo es del equipo {equipo_archivo}, pero se está cargando el equipo {nro_equipo}.")

    lineas = {l["linea"]: l for l in _lineas_equipo(db, id_trans, nro_equipo)}
    con_lote_columna = bool(control.get("_tiene_lote"))

    errores: List[dict] = []
    vistas = set()
    conteos: Dict[int, Tuple[Optional[int], Optional[str]]] = {}
    for f in filas:
        try:
            linea = int(f["linea"])
        except (TypeError, ValueError):
            errores.append({"fila": f["fila"], "mensaje": "La columna «Línea» no tiene un número válido."})
            continue
        if linea in vistas:
            errores.append({"fila": f["fila"], "mensaje": f"La línea {linea} está repetida en el archivo."})
            continue
        vistas.add(linea)

        esperada = lineas.get(linea)
        if esperada is None:
            errores.append({"fila": f["fila"], "mensaje": f"La línea {linea} no pertenece a este equipo."})
            continue
        if _texto(f["cod_barra"]) != _texto(esperada["cod_barra"]):
            errores.append({"fila": f["fila"], "mensaje":
                            f"El código de barras no coincide con la línea {linea} del inventario (no cambie el orden de las filas)."})
            continue
        if con_lote_columna and _texto(f["lote"]) != _texto(esperada["codigo_lote"]):
            errores.append({"fila": f["fila"], "mensaje": f"El lote no coincide con la línea {linea} del inventario."})
            continue

        cantidad, problema = excel_conteo.a_entero_no_negativo(f["conteo"])
        if problema:
            errores.append({"fila": f["fila"], "mensaje": f"Conteo real: {problema}."})
            continue
        obs = _texto(f["obs"])[:250] or None
        conteos[linea] = (cantidad, obs)

    faltantes = sorted(set(lineas) - vistas)
    if faltantes:
        ejemplo = ", ".join(str(n) for n in faltantes[:5])
        errores.append({"fila": 1, "mensaje":
                        f"Faltan {len(faltantes)} líneas del equipo en el archivo (ej.: {ejemplo}). Descargue el Excel de nuevo y no borre filas."})

    if errores:
        return _error(
            f"El archivo tiene {len(errores)} error(es); no se cargó nada.",
            errores[:MAX_ERRORES_MOSTRADOS])

    # --- Sin errores: reemplaza el conteo del equipo (todo en una transaccion) ---
    lista_lineas = sorted(conteos)
    db.execute(text("""
        UPDATE td_inventariofisico D
        SET cant_contada = V.cant, obs_conteo = V.obs, cant_reconteo = NULL
        FROM unnest(CAST(:lineas AS integer[]), CAST(:cants AS integer[]), CAST(:obs AS text[]))
             AS V(linea, cant, obs)
        WHERE D.id_trans = :id_trans AND D.linea = V.linea
    """), {
        "id_trans": id_trans, "lineas": lista_lineas,
        "cants": [conteos[n][0] for n in lista_lineas], "obs": [conteos[n][1] for n in lista_lineas],
    })

    contadas = sum(1 for n in lista_lineas if conteos[n][0] is not None)
    vacias = len(lista_lineas) - contadas
    corte = db.execute(text("SELECT nextval('id_transaccion')")).scalar()  # reloj del servidor (ver migracion d3a7b9e1f452)
    db.execute(text("""
        INSERT INTO td_inventariofisico_carga
            (id_trans, nro_equipo, fecha_carga, usuario_carga, nombre_archivo, lineas_contadas, lineas_vacias, id_trans_corte)
        VALUES (:id_trans, :equipo, :fecha, :usuario, :archivo, :contadas, :vacias, :corte)
        ON CONFLICT (id_trans, nro_equipo) DO UPDATE SET
            fecha_carga = EXCLUDED.fecha_carga, usuario_carga = EXCLUDED.usuario_carga,
            nombre_archivo = EXCLUDED.nombre_archivo, lineas_contadas = EXCLUDED.lineas_contadas,
            lineas_vacias = EXCLUDED.lineas_vacias, id_trans_corte = EXCLUDED.id_trans_corte
    """), {"id_trans": id_trans, "equipo": nro_equipo, "fecha": datetime.now(), "usuario": usuario,
           "archivo": (nombre_archivo or "")[:200], "contadas": contadas, "vacias": vacias, "corte": corte})

    estado = _estado_segun_conteo(db, id_trans)
    db.execute(text("UPDATE t_inventariofisico SET estado_inventario = :estado WHERE id_trans = :id_trans"),
               {"estado": estado, "id_trans": id_trans})
    db.commit()

    return {"status": "success",
            "message": f"Equipo {nro_equipo}: {contadas} líneas contadas, {vacias} sin contar.",
            "errores": [], "nro_equipo": nro_equipo, "lineas_contadas": contadas,
            "lineas_vacias": vacias, "estado_inventario": estado}


def finalizar_conteo(db: Session, id_trans: int, id_emp: int) -> dict:
    """Da por terminado el conteo aunque queden lineas sin contar (se pide confirmacion en pantalla).
    Cuando TODAS las lineas estan contadas el paso a CONTADO es automatico al cargar el ultimo Excel."""
    cab = _cabecera(db, id_trans, id_emp)
    if cab["estado_inventario"] == "CERRADO":
        raise HTTPException(status_code=400, detail="El inventario ya está CERRADO.")
    contadas = db.execute(text("SELECT COUNT(cant_contada) FROM td_inventariofisico WHERE id_trans = :id_trans"),
                          {"id_trans": id_trans}).scalar()
    if contadas == 0:
        raise HTTPException(status_code=400, detail="Aún no hay ninguna línea contada.")
    db.execute(text("UPDATE t_inventariofisico SET estado_inventario = 'CONTADO' WHERE id_trans = :id_trans"),
               {"id_trans": id_trans})
    db.commit()
    return {"estado_inventario": "CONTADO"}


# ---------------------------------------------------------------- revision de diferencias (fase C)
# Una sola definicion del calculo para la grilla paginada y para los totales, asi nunca difieren.
#   esperada = teorica de la foto + movimientos POSTERIORES a la foto y hasta el corte del equipo.
#   "Posterior" se mide con p_stock.id_trans (secuencia id_transaccion compartida por todas las t_*, la
#   asigna el servidor y solo crece): no depende del reloj del cliente ni de columnas nuevas en p_stock.
#   El corte de cada equipo (td_inventariofisico_carga.id_trans_corte) es el valor de esa secuencia al
#   subir su Excel: es una aproximacion de "cuando contaron" (con bodega bloqueada no habria movimientos).
#   diferencia = (reconteo si hay, si no contada) - esperada.
_SQL_CALCULO = """
    WITH base AS (
        SELECT D.linea, D.id_articulo, D.id_codbarra, D.id_lote, D.id_subcategoria, D.cant_teorica,
               D.costo_unitario, D.cant_contada, D.cant_reconteo, D.obs_conteo, CA.id_trans_corte
        FROM td_inventariofisico D
        LEFT JOIN td_inventariofisico_asignacion AG
               ON AG.id_trans = D.id_trans AND AG.id_subcategoria = D.id_subcategoria
        LEFT JOIN td_inventariofisico_carga CA
               ON CA.id_trans = D.id_trans AND CA.nro_equipo = AG.nro_equipo
        WHERE D.id_trans = :id_trans
    ),
    mov AS MATERIALIZED (
        SELECT P.id_trans, P.id_articulo, P.id_codbarra, P.id_lote, P.cantidad * P.signo AS q
        FROM p_stock P
        WHERE P.id_trans > :id_trans AND P.id_trans <= :max_corte
          AND P.id_emp = :id_emp AND P.id_bodega = :id_bodega AND P.id_estado = :id_estado
    ),
    calc AS (
        SELECT B.*, COALESCE(M.m, 0) AS mov_posteriores, B.cant_teorica + COALESCE(M.m, 0) AS esperada
        FROM base B
        LEFT JOIN LATERAL (
            SELECT SUM(q) AS m FROM mov
            WHERE mov.id_articulo = B.id_articulo AND mov.id_codbarra = B.id_codbarra
              AND mov.id_lote = B.id_lote AND mov.id_trans <= B.id_trans_corte) M ON true
    ),
    calc2 AS (
        SELECT C.*,
               COALESCE(C.cant_reconteo, C.cant_contada) AS efectiva,
               COALESCE(C.cant_reconteo, C.cant_contada) - C.esperada AS diferencia,
               (COALESCE(C.cant_reconteo, C.cant_contada) - C.esperada) * C.costo_unitario AS valor_diferencia,
               (C.cant_contada IS NOT NULL AND (C.cant_contada - C.esperada <> 0 OR C.cant_reconteo IS NOT NULL))
                   AS editable_reconteo
        FROM calc C
    ),
    final AS (
        SELECT X.*,
               CASE
                 WHEN X.cant_contada IS NULL THEN 'SIN_CONTAR'
                 WHEN X.diferencia = 0 THEN 'CORRECTA'
                 WHEN X.cant_reconteo IS NOT NULL THEN 'RECONTEADA'
                 WHEN (CAST(:tol_pct AS numeric) IS NOT NULL
                       AND ABS(X.diferencia) > X.esperada * CAST(:tol_pct AS numeric) / 100.0)
                   OR (CAST(:tol_valor AS numeric) IS NOT NULL
                       AND ABS(X.valor_diferencia) > CAST(:tol_valor AS numeric)) THEN 'FUERA_TOLERANCIA'
                 ELSE 'DENTRO_TOLERANCIA'
               END AS estado
        FROM calc2 X
    )
"""


def _parametros_calculo(db: Session, cab: Dict[str, Any]) -> Dict[str, Any]:
    max_corte = db.execute(text(
        "SELECT COALESCE(MAX(id_trans_corte), 0) FROM td_inventariofisico_carga WHERE id_trans = :id_trans"),
        {"id_trans": cab["id_trans"]}).scalar()
    return {"id_trans": cab["id_trans"], "id_emp": cab["id_emp"], "id_bodega": cab["id_bodega"],
            "id_estado": cab["id_estado"], "max_corte": max_corte,
            "tol_pct": cab["tolerancia_pct"], "tol_valor": cab["tolerancia_valor"]}


def _resumen_calculo(db: Session, params: Dict[str, Any]) -> Dict[str, Any]:
    """Totales de TODO el inventario (no de la pagina): la grilla, el aviso de aprobacion y el cierre
    usan este mismo calculo."""
    fila = db.execute(text(_SQL_CALCULO + """
        SELECT COUNT(*) AS total_lineas,
               COUNT(cant_contada) AS contadas,
               COUNT(*) - COUNT(cant_contada) AS sin_contar,
               COUNT(*) FILTER (WHERE diferencia <> 0) AS con_diferencia,
               COUNT(*) FILTER (WHERE estado = 'FUERA_TOLERANCIA') AS fuera_tolerancia,
               COALESCE(SUM(diferencia) FILTER (WHERE diferencia > 0), 0) AS sobrantes_unid,
               COALESCE(SUM(valor_diferencia) FILTER (WHERE diferencia > 0), 0) AS sobrantes_valor,
               COALESCE(-SUM(diferencia) FILTER (WHERE diferencia < 0), 0) AS faltantes_unid,
               COALESCE(-SUM(valor_diferencia) FILTER (WHERE diferencia < 0), 0) AS faltantes_valor
        FROM final
    """), params).mappings().first()
    return dict(fila)


def get_diferencias(db: Session, id_trans: int, id_emp: int, page: int, size: int, filtro: str,
                    id_categoria: Optional[int], id_subcategoria: Optional[int], texto: Optional[str]) -> dict:
    cab = _cabecera(db, id_trans, id_emp)
    params = _parametros_calculo(db, cab)
    resumen = _resumen_calculo(db, params)

    condiciones = ["TRUE"]
    if filtro == "CON_DIFERENCIA":
        condiciones.append("F.diferencia <> 0")
    elif filtro == "FUERA_TOLERANCIA":
        condiciones.append("F.estado = 'FUERA_TOLERANCIA'")
    elif filtro == "SIN_CONTAR":
        condiciones.append("F.cant_contada IS NULL")
    if id_categoria:
        condiciones.append("C.id = :id_categoria")
        params["id_categoria"] = id_categoria
    if id_subcategoria:
        condiciones.append("SC.id = :id_subcategoria")
        params["id_subcategoria"] = id_subcategoria
    if texto:
        condiciones.append("(A.nom_articulo ILIKE :patron OR A.cod_articulo ILIKE :patron OR CB.cod_barra ILIKE :patron)")
        params["patron"] = f"%{texto.strip()}%"

    desde = """
        FROM final F
        JOIN m_articulos A ON A.id_articulo = F.id_articulo
        JOIN m_artxcodigobarra CB ON CB.id_articulo = F.id_articulo AND CB.id_codbarra = F.id_codbarra
        JOIN m_subcategorias SC ON SC.id = F.id_subcategoria
        JOIN m_categorias C ON C.id = SC.categoria_id
        LEFT JOIN m_lotes L ON L.id = F.id_lote AND F.id_lote <> 0
        WHERE """ + " AND ".join(condiciones)

    total = db.execute(text(_SQL_CALCULO + "SELECT COUNT(*) " + desde), params).scalar()
    filas = db.execute(text(_SQL_CALCULO + """
        SELECT F.linea, A.cod_articulo, A.nom_articulo, CB.cod_barra, L.codigo_lote,
               C.nom_categoria, SC.nom_subcategoria, F.cant_teorica, F.mov_posteriores, F.esperada,
               F.cant_contada, F.cant_reconteo, F.diferencia, F.costo_unitario, F.valor_diferencia,
               F.estado, F.obs_conteo, F.editable_reconteo """ + desde + """
        ORDER BY F.linea OFFSET :off LIMIT :lim
    """), {**params, "off": page * size, "lim": size}).mappings().all()

    return {
        "content": [dict(f) for f in filas],
        "totalElements": total,
        "totalPages": (total + size - 1) // size,
        "number": page,
        "size": size,
        "resumen": resumen,
    }


def guardar_reconteo(db: Session, id_trans: int, id_emp: int, linea: int, cant_reconteo: Optional[int]) -> dict:
    """Guarda (o borra, con None) el reconteo de UNA linea. Solo lineas que ya tienen conteo."""
    cab = _cabecera(db, id_trans, id_emp)
    if cab["estado_inventario"] == "CERRADO":
        raise HTTPException(status_code=400, detail="El inventario ya está CERRADO.")
    fila = db.execute(text("SELECT cant_contada FROM td_inventariofisico WHERE id_trans = :t AND linea = :l"),
                      {"t": id_trans, "l": linea}).first()
    if fila is None:
        raise HTTPException(status_code=404, detail=f"La línea {linea} no existe en este inventario.")
    if fila[0] is None:
        raise HTTPException(status_code=400, detail="La línea aún no tiene conteo: no se puede recontar.")
    db.execute(text("UPDATE td_inventariofisico SET cant_reconteo = :c WHERE id_trans = :t AND linea = :l"),
               {"c": cant_reconteo, "t": id_trans, "l": linea})
    db.commit()
    return {"linea": linea, "cant_reconteo": cant_reconteo}


# ---------------------------------------------------------------- aprobacion (fase D)
def aprobar_inventario(db: Session, id_trans: int, id_emp: int, usuario: str, confirmar_sin_contar: bool) -> dict:
    """Cierra el inventario: congela la diferencia final de cada linea (foto + neteo + conteo o reconteo) y la
    aplica a p_stock / p_costos con sp_stock_impacto_inventariofisico. El inventario es el unico documento:
    no se crea ningun t_ajustestock. Todo en una sola transaccion."""
    # Bloqueo de la fila: dos aprobaciones simultaneas no pueden generar movimientos dobles.
    bloqueo = db.execute(text(
        "SELECT estado_inventario FROM t_inventariofisico WHERE id_trans = :t AND id_emp = :e FOR UPDATE"),
        {"t": id_trans, "e": id_emp}).first()
    if bloqueo is None:
        raise HTTPException(status_code=404, detail="Inventario no encontrado")
    if bloqueo[0] == "CERRADO":
        raise HTTPException(status_code=400, detail="El inventario ya está CERRADO.")
    if bloqueo[0] != "CONTADO":
        raise HTTPException(
            status_code=400,
            detail="Primero termina el conteo: carga el Excel de todos los equipos o usa «Dar por terminado el conteo».")

    cab = _cabecera(db, id_trans, id_emp)
    params = _parametros_calculo(db, cab)
    resumen = _resumen_calculo(db, params)

    if resumen["contadas"] == 0:
        raise HTTPException(status_code=400, detail="No hay ninguna línea contada.")
    if resumen["sin_contar"] > 0 and not confirmar_sin_contar:
        raise HTTPException(
            status_code=400,
            detail=f"Hay {resumen['sin_contar']} líneas sin contar. Confirma para aprobar sin ellas (no generarán ajuste).")
    if resumen["fuera_tolerancia"] > 0:
        raise HTTPException(
            status_code=400,
            detail=f"Hay {resumen['fuera_tolerancia']} líneas fuera de tolerancia sin reconteo. Recuéntalas antes de aprobar.")

    try:
        # Foto de la diferencia final: queda guardada en el documento como auditoria.
        db.execute(text(_SQL_CALCULO + """
            UPDATE td_inventariofisico T
            SET cant_neteo = F.mov_posteriores, cant_ajuste = F.diferencia
            FROM final F
            WHERE T.id_trans = :id_trans AND T.linea = F.linea
        """), params)
        db.execute(text("""
            UPDATE t_inventariofisico
            SET estado_inventario = 'CERRADO', fecha_cierre = now(), usuario_cierre = :usuario
            WHERE id_trans = :id_trans
        """), {"usuario": usuario, "id_trans": id_trans})

        db.execute(text("CALL public.sp_stock_impacto_inventariofisico(:operacion, :parm_trans, :usuario)"),
                   {"operacion": "N", "parm_trans": id_trans, "usuario": usuario})
        # Mismo punto unico de control que el resto de transacciones (stock negativo, articulo sin costo).
        db.execute(text("CALL public.sp_general_control_transacciones(:parm_trans)"), {"parm_trans": id_trans})
        db.commit()
    except (IntegrityError, DataError):
        db.rollback()
        raise
    except Exception as e:
        # Errores de negocio que lanza el procedimiento de control (RAISE EXCEPTION 'ERR_VAL: ...').
        db.rollback()
        raise TransaccionValidationError(str(getattr(e, "orig", e)))

    return {
        "estado_inventario": "CERRADO",
        "lineas_ajustadas": resumen["con_diferencia"],
        "sobrantes_unid": resumen["sobrantes_unid"], "sobrantes_valor": resumen["sobrantes_valor"],
        "faltantes_unid": resumen["faltantes_unid"], "faltantes_valor": resumen["faltantes_valor"],
    }
