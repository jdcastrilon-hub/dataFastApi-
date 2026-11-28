from datetime import datetime
from typing import List, Optional
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.core.configuracion.validador import requerir_configurado
from app.core.numeradores import repository_numerador
from app.modules.stock.bodegas import repository_bodega
from app.modules.stock.confstock.model_confstock import ConfStock
from . import model_inventariofisico as models, schema_inventariofisico as schemas

CODIGO_NUMERADOR = "INVENTARIOFISICO"
MAX_LOGS_AUDITORIA = 10

# Lineas que entran a la foto del inventario: una por codigo de barra (y por lote si el articulo
# maneja lote). Es la MISMA consulta para el resumen de pantalla y para la foto, para que lo que el
# usuario ve en la matriz del paso 2 sea exactamente lo que despues se congela.
#   - Sin lote : s_stkbodegas (bodega + estado). Con "incluir sin existencias" entran tambien los
#                codigos de barra activos de articulos que controlan stock aunque esten en 0.
#   - Con lote : un renglon por lote con existencias (s_stkbodegaxlote). Con "incluir sin
#                existencias", un renglon "sin lote" (id_lote 0) para el codigo de barra que no tiene
#                ningun lote con existencias.
_SQL_LINEAS = """
    SELECT A.id_articulo, CB.id_codbarra, 0 AS id_lote, A.id_subcategoria,
           COALESCE(S.cantidad, 0) AS cant_teorica
    FROM m_articulos A
    JOIN m_artxcodigobarra CB ON CB.id_articulo = A.id_articulo
    LEFT JOIN s_stkbodegas S ON S.id_articulo = CB.id_articulo AND S.id_codbarra = CB.id_codbarra
                            AND S.id_bodega = :id_bodega AND S.id_estado = :id_estado AND S.id_emp = :id_emp
    WHERE A.id_emp = :id_emp
      AND A.maneja_lote = false
      AND A.id_subcategoria = ANY(:subs)
      AND (CAST(:id_negocio AS integer) IS NULL OR A.id_negocio = :id_negocio)
      AND (COALESCE(S.cantidad, 0) <> 0 OR (:incluir AND CB.estado AND A.id_tiposervicio IN (SELECT TS.id FROM m_tiposervicio TS WHERE TS.maneja_inventario)))
    UNION ALL
    SELECT A.id_articulo, SL.id_codbarra, SL.id_lote, A.id_subcategoria, SL.cantidad
    FROM s_stkbodegaxlote SL
    JOIN m_articulos A ON A.id_articulo = SL.id_articulo
    WHERE SL.id_bodega = :id_bodega AND SL.id_estado = :id_estado AND SL.id_emp = :id_emp
      AND SL.cantidad <> 0
      AND A.id_emp = :id_emp
      AND A.maneja_lote = true
      AND A.id_subcategoria = ANY(:subs)
      AND (CAST(:id_negocio AS integer) IS NULL OR A.id_negocio = :id_negocio)
    UNION ALL
    SELECT A.id_articulo, CB.id_codbarra, 0, A.id_subcategoria, 0
    FROM m_articulos A
    JOIN m_artxcodigobarra CB ON CB.id_articulo = A.id_articulo
    WHERE :incluir
      AND A.id_emp = :id_emp
      AND A.maneja_lote = true
      AND CB.estado AND A.id_tiposervicio IN (SELECT TS.id FROM m_tiposervicio TS WHERE TS.maneja_inventario)
      AND A.id_subcategoria = ANY(:subs)
      AND (CAST(:id_negocio AS integer) IS NULL OR A.id_negocio = :id_negocio)
      AND NOT EXISTS (
          SELECT 1 FROM s_stkbodegaxlote SL
          WHERE SL.id_articulo = CB.id_articulo AND SL.id_codbarra = CB.id_codbarra
            AND SL.id_bodega = :id_bodega AND SL.id_estado = :id_estado AND SL.id_emp = :id_emp
            AND SL.cantidad <> 0)
"""


def _limitar_logs(logs):
    if not logs:
        return logs
    return logs[-MAX_LOGS_AUDITORIA:]


# El inventario cuenta SOLO el estado de stock por defecto de la empresa (Configuracion de Stock).
def _estado_a_contar(db: Session, id_emp: int, conf: Optional[ConfStock] = None) -> int:
    conf = conf or db.query(ConfStock).filter(ConfStock.id_emp == id_emp).first()
    return requerir_configurado(
        conf.id_estado_default if conf else None,
        "Falta configurar el estado por defecto en Stock > Configuración antes de iniciar un inventario."
    )


def _resolver_subcategorias(db: Session, id_emp: int, tipo_alcance: str,
                            ids_categorias: List[int], ids_subcategorias: List[int]) -> List[int]:
    """Subcategorias del alcance elegido, validando que pertenezcan a la empresa activa."""
    if tipo_alcance == "CATEGORIA":
        ids = sorted(set(ids_categorias))
        if not ids:
            raise HTTPException(status_code=400, detail="Selecciona al menos una categoría.")
        validas = db.execute(
            text("SELECT COUNT(*) FROM m_categorias WHERE id_emp = :id_emp AND id = ANY(:ids)"),
            {"id_emp": id_emp, "ids": ids}).scalar()
        if validas != len(ids):
            raise HTTPException(status_code=400, detail="Alguna categoría no pertenece a la empresa.")
        filtro, param = "AND c.id = ANY(:ids)", ids
    elif tipo_alcance == "SUBCATEGORIA":
        ids = sorted(set(ids_subcategorias))
        if not ids:
            raise HTTPException(status_code=400, detail="Selecciona al menos una subcategoría.")
        validas = db.execute(
            text("""SELECT COUNT(*) FROM m_subcategorias s JOIN m_categorias c ON c.id = s.categoria_id
                    WHERE c.id_emp = :id_emp AND s.id = ANY(:ids)"""),
            {"id_emp": id_emp, "ids": ids}).scalar()
        if validas != len(ids):
            raise HTTPException(status_code=400, detail="Alguna subcategoría no pertenece a la empresa.")
        filtro, param = "AND s.id = ANY(:ids)", ids
    else:
        filtro, param = "", None

    consulta = f"""SELECT s.id FROM m_subcategorias s JOIN m_categorias c ON c.id = s.categoria_id
                   WHERE c.id_emp = :id_emp {filtro}"""
    params = {"id_emp": id_emp}
    if param is not None:
        params["ids"] = param
    return [r[0] for r in db.execute(text(consulta), params).all()]


def _parametros_lineas(id_emp: int, id_bodega: int, id_estado: int, subs: List[int],
                       id_negocio: Optional[int], incluir: bool) -> dict:
    return {"id_emp": id_emp, "id_bodega": id_bodega, "id_estado": id_estado, "subs": subs,
            "id_negocio": id_negocio, "incluir": incluir}


def _resumen_subcategorias(db: Session, params: dict) -> List[dict]:
    filas = db.execute(text(f"""
        SELECT SC.id AS id_subcategoria, SC.nom_subcategoria, SC.categoria_id AS id_categoria,
               C.nom_categoria, COUNT(DISTINCT L.id_articulo) AS articulos, COUNT(*) AS lineas
        FROM ({_SQL_LINEAS}) L
        JOIN m_subcategorias SC ON SC.id = L.id_subcategoria
        JOIN m_categorias C ON C.id = SC.categoria_id
        GROUP BY SC.id, SC.nom_subcategoria, SC.categoria_id, C.nom_categoria
        ORDER BY C.nom_categoria, SC.nom_subcategoria
    """), params).mappings().all()
    return [dict(f) for f in filas]


def get_resumen_alcance(db: Session, id_emp: int, id_bodega: int, tipo_alcance: str,
                        ids_categorias: List[int], ids_subcategorias: List[int],
                        id_negocio: Optional[int], incluir_sin_existencias: bool) -> dict:
    """Subcategorias del alcance (solo las que tienen lineas para contar) con su cantidad de articulos."""
    repository_bodega.validar_bodega_de_empresa(db, id_bodega, id_emp)
    id_estado = _estado_a_contar(db, id_emp)
    subs = _resolver_subcategorias(db, id_emp, tipo_alcance, ids_categorias, ids_subcategorias)
    if not subs:
        return {"total_subcategorias": 0, "total_articulos": 0, "total_lineas": 0, "subcategorias": []}
    filas = _resumen_subcategorias(
        db, _parametros_lineas(id_emp, id_bodega, id_estado, subs, id_negocio, incluir_sin_existencias))
    return {
        "total_subcategorias": len(filas),
        "total_articulos": sum(f["articulos"] for f in filas),
        "total_lineas": sum(f["lineas"] for f in filas),
        "subcategorias": filas,
    }


def _validar_cruce_con_abiertos(db: Session, id_emp: int, id_bodega: int, id_estado: int, subs: List[int]) -> None:
    """Dos inventarios sin cerrar no pueden contar la misma subcategoria en la misma bodega y estado."""
    cruce = db.execute(text("""
        SELECT t.nro_docum FROM t_inventariofisico t
        JOIN td_inventariofisico_alcance a ON a.id_trans = t.id_trans
        WHERE t.id_emp = :id_emp AND t.id_bodega = :id_bodega AND t.id_estado = :id_estado
          AND t.estado_inventario <> 'CERRADO' AND a.id_subcategoria = ANY(:subs)
        ORDER BY t.nro_docum LIMIT 1
    """), {"id_emp": id_emp, "id_bodega": id_bodega, "id_estado": id_estado, "subs": subs}).first()
    if cruce is not None:
        raise HTTPException(
            status_code=400,
            detail=f"El inventario N° {cruce[0]} sigue sin cerrar y ya incluye subcategorías de este alcance en la misma bodega.")


def iniciar_inventario(db: Session, id_emp: int, usuario_nombre: str,
                       obj: schemas.InventarioFisicoCreate) -> dict:
    """Crea el inventario (cabecera + alcance + contadores + asignacion) y congela la foto de stock,
    todo en una sola transaccion."""
    repository_bodega.validar_bodega_de_empresa(db, obj.id_bodega, id_emp)

    conf = db.query(ConfStock).filter(ConfStock.id_emp == id_emp).first()
    id_estado = _estado_a_contar(db, id_emp, conf)

    subs = _resolver_subcategorias(db, id_emp, obj.tipo_alcance, obj.ids_categorias, obj.ids_subcategorias)
    params = _parametros_lineas(id_emp, obj.id_bodega, id_estado, subs, obj.id_negocio, obj.incluir_sin_existencias)
    resumen = _resumen_subcategorias(db, params) if subs else []
    if not resumen:
        raise HTTPException(status_code=400, detail="El alcance elegido no tiene artículos para contar.")

    # Cada subcategoria con lineas debe tener equipo, y ninguna asignacion puede quedar fuera del alcance.
    en_alcance = {f["id_subcategoria"] for f in resumen}
    asignadas = {a.id_subcategoria for a in obj.asignaciones}
    if en_alcance - asignadas:
        raise HTTPException(status_code=400, detail="Hay subcategorías sin equipo asignado.")
    if asignadas - en_alcance:
        raise HTTPException(status_code=400, detail="Hay subcategorías asignadas que no están en el alcance.")

    _validar_cruce_con_abiertos(db, id_emp, obj.id_bodega, id_estado, sorted(en_alcance))

    # IMPORTANTE: siguiente_numerador() hace su propio commit inmediato; se pide ANTES de agregar
    # objetos a la sesion para no confirmar a medias (mismo criterio que cargastock).
    nro_docum = repository_numerador.siguiente_numerador(db, id_emp, CODIGO_NUMERADOR)
    if nro_docum is None:
        raise HTTPException(status_code=400, detail="El numerador del inventario físico no admite numeración manual.")

    ahora = datetime.now()
    cabecera = models.InventarioFisico(
        id_emp=id_emp,
        id_bodega=obj.id_bodega,
        id_estado=id_estado,
        documento="INVFISICO",
        nro_docum=nro_docum,
        fecha_foto=ahora,
        tipo_alcance=obj.tipo_alcance,
        id_negocio=obj.id_negocio,
        incluir_sin_existencias=obj.incluir_sin_existencias,
        estado_inventario="ABIERTO",
        # Parametros de m_confstock congelados en el documento
        conteo_ciego=conf.inv_conteo_ciego if conf else True,
        tolerancia_pct=conf.inv_tolerancia_pct if conf else None,
        tolerancia_valor=conf.inv_tolerancia_valor if conf else None,
        id_motivo_sobrante=conf.inv_id_motivo_sobrante if conf else None,
        id_motivo_faltante=conf.inv_id_motivo_faltante if conf else None,
        observacion=obj.observacion,
        vista="InventarioFisico",
        fecha_mod=ahora,
        logs=_limitar_logs([{"operacion": "Nuevo", "usuario_mod": usuario_nombre, "fecha_mod": str(ahora)}]),
    )
    db.add(cabecera)
    db.flush()  # id_trans (secuencia id_transaccion)

    for id_subcategoria in sorted(en_alcance):
        db.add(models.InventarioAlcance(id_trans=cabecera.id_trans, id_subcategoria=id_subcategoria))
    for i, c in enumerate(obj.contadores, start=1):
        db.add(models.InventarioContador(
            id_trans=cabecera.id_trans, linea=i, nombre=c.nombre,
            nro_equipo=c.nro_equipo, es_responsable=c.es_responsable))
    db.flush()  # el alcance debe existir antes que la asignacion (FK compuesta)
    for a in obj.asignaciones:
        db.add(models.InventarioAsignacion(
            id_trans=cabecera.id_trans, id_subcategoria=a.id_subcategoria, nro_equipo=a.nro_equipo))
    db.flush()

    # Foto de stock: una sola sentencia, set-based. Orden de las lineas = orden de recorrido de la bodega.
    db.execute(text(f"""
        INSERT INTO td_inventariofisico
            (id_trans, linea, id_articulo, id_codbarra, id_lote, id_subcategoria, cant_teorica, costo_unitario)
        SELECT :id_trans,
               CAST(ROW_NUMBER() OVER (ORDER BY C.nom_categoria, SC.nom_subcategoria,
                                                A.nom_articulo, L.id_codbarra, L.id_lote) AS integer),
               L.id_articulo, L.id_codbarra, L.id_lote, L.id_subcategoria, L.cant_teorica,
               COALESCE(CX.imp_costo_unitario, 0)
        FROM ({_SQL_LINEAS}) L
        JOIN m_articulos A ON A.id_articulo = L.id_articulo
        JOIN m_subcategorias SC ON SC.id = L.id_subcategoria
        JOIN m_categorias C ON C.id = SC.categoria_id
        LEFT JOIN s_costoxbodegas CX ON CX.id_bodega = :id_bodega AND CX.id_articulo = L.id_articulo
    """), {**params, "id_trans": cabecera.id_trans})

    total_lineas = db.execute(
        text("SELECT COUNT(*) FROM td_inventariofisico WHERE id_trans = :id_trans"),
        {"id_trans": cabecera.id_trans}).scalar()

    db.commit()
    return {"id_trans": cabecera.id_trans, "nro_docum": nro_docum, "total_lineas": total_lineas}


def get_inventarios_paginated(db: Session, page: int, size: int, id_emp: int, texto: Optional[str] = None) -> dict:
    filtro = ""
    params = {"id_emp": id_emp, "off": page * size, "lim": size}
    if texto:
        filtro = "AND (t.observacion ILIKE :patron OR b.nom_bodega ILIKE :patron OR CAST(t.nro_docum AS text) = :texto)"
        params["patron"] = f"%{texto}%"
        params["texto"] = texto.strip()

    base = f"""
        FROM t_inventariofisico t
        JOIN m_bodegas b ON b.id = t.id_bodega
        JOIN m_estados e ON e.id = t.id_estado
        WHERE t.id_emp = :id_emp {filtro}
    """
    total = db.execute(text(f"SELECT COUNT(*) {base}"), params).scalar()
    filas = db.execute(text(f"""
        SELECT t.id_trans, t.nro_docum, t.fecha_foto, b.nom_bodega, e.cod_estado, t.tipo_alcance,
               t.estado_inventario, t.observacion,
               (SELECT COUNT(*) FROM td_inventariofisico d WHERE d.id_trans = t.id_trans) AS total_lineas,
               (SELECT COUNT(DISTINCT c.nro_equipo) FROM td_inventariofisico_contador c
                 WHERE c.id_trans = t.id_trans) AS total_equipos
        {base}
        ORDER BY t.fecha_foto DESC
        OFFSET :off LIMIT :lim
    """), params).mappings().all()

    return {
        "content": [dict(f) for f in filas],
        "totalElements": total,
        "totalPages": (total + size - 1) // size,
        "number": page,
        "size": size,
    }


def get_inventario(db: Session, id_trans: int, id_emp: int) -> Optional[dict]:
    cab = db.execute(text("""
        SELECT t.id_trans, t.nro_docum, t.id_bodega, b.nom_bodega, t.id_estado, e.nom_estado, t.fecha_foto,
               t.tipo_alcance, t.id_negocio, t.incluir_sin_existencias, t.estado_inventario, t.conteo_ciego,
               t.tolerancia_pct, t.tolerancia_valor, t.observacion, t.logs
        FROM t_inventariofisico t
        JOIN m_bodegas b ON b.id = t.id_bodega
        JOIN m_estados e ON e.id = t.id_estado
        WHERE t.id_trans = :id_trans AND t.id_emp = :id_emp
    """), {"id_trans": id_trans, "id_emp": id_emp}).mappings().first()
    if cab is None:
        return None

    contadores = db.execute(text("""
        SELECT nombre, nro_equipo, es_responsable FROM td_inventariofisico_contador
        WHERE id_trans = :id_trans ORDER BY nro_equipo, es_responsable DESC, linea
    """), {"id_trans": id_trans}).mappings().all()

    subcategorias = db.execute(text("""
        SELECT SC.id AS id_subcategoria, SC.nom_subcategoria, SC.categoria_id AS id_categoria,
               C.nom_categoria, AG.nro_equipo,
               COUNT(DISTINCT D.id_articulo) AS articulos, COUNT(D.linea) AS lineas
        FROM td_inventariofisico_alcance AL
        JOIN m_subcategorias SC ON SC.id = AL.id_subcategoria
        JOIN m_categorias C ON C.id = SC.categoria_id
        LEFT JOIN td_inventariofisico_asignacion AG ON AG.id_trans = AL.id_trans AND AG.id_subcategoria = AL.id_subcategoria
        LEFT JOIN td_inventariofisico D ON D.id_trans = AL.id_trans AND D.id_subcategoria = AL.id_subcategoria
        WHERE AL.id_trans = :id_trans
        GROUP BY SC.id, SC.nom_subcategoria, SC.categoria_id, C.nom_categoria, AG.nro_equipo
        ORDER BY C.nom_categoria, SC.nom_subcategoria
    """), {"id_trans": id_trans}).mappings().all()

    resultado = dict(cab)
    resultado["contadores"] = [dict(c) for c in contadores]
    resultado["subcategorias"] = [dict(s) for s in subcategorias]
    resultado["total_lineas"] = sum(s["lineas"] for s in resultado["subcategorias"])
    return resultado


def delete_inventario(db: Session, id_trans: int, id_emp: int) -> bool:
    """Un inventario ABIERTO o CONTADO se puede eliminar (aunque tenga conteos cargados): no hay impacto en
    stock que revertir. Uno CERRADO ya genero movimientos y no se elimina."""
    fila = db.query(models.InventarioFisico).filter(
        models.InventarioFisico.id_trans == id_trans, models.InventarioFisico.id_emp == id_emp).first()
    if fila is None:
        return False
    if fila.estado_inventario == "CERRADO":
        raise HTTPException(status_code=400, detail="Un inventario CERRADO no se puede eliminar.")
    db.delete(fila)  # alcance, contadores, asignacion, foto y cargas caen por ON DELETE CASCADE
    db.commit()
    return True
