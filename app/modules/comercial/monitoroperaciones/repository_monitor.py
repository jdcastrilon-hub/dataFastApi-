from datetime import date
from decimal import Decimal
from io import BytesIO

from fastapi import HTTPException

from openpyxl import Workbook
from openpyxl.styles import Font
from sqlalchemy import text
from sqlalchemy.orm import Session, joinedload
from app.modules.core.sucursales import model_sucursal
from app.modules.core.negocios import model_negocios
from app.modules.stock.categorias import models as categoria_models
from app.modules.comercial.listaprecio import model_listaprecio


def get_filtros(db: Session, id_empresa: int):
    sucursales = db.query(model_sucursal.Sucursal)\
        .options(joinedload(model_sucursal.Sucursal.caja))\
        .filter(model_sucursal.Sucursal.id_emp == id_empresa)\
        .all()

    negocios = db.query(model_negocios.Negocio).filter(model_negocios.Negocio.id_emp == id_empresa).all()

    categorias = db.query(categoria_models.Categoria)\
        .filter(categoria_models.Categoria.id_emp == id_empresa)\
        .options(joinedload(categoria_models.Categoria.subcategorias))\
        .all()

    # Solo listas base (nunca de cliente) - ver ListaPrecioSchema.
    listas_precio = db.query(model_listaprecio.MListaPrecio)\
        .filter(
            model_listaprecio.MListaPrecio.id_emp == id_empresa,
            model_listaprecio.MListaPrecio.id_cliente.is_(None),
            model_listaprecio.MListaPrecio.activo.is_(True)
        )\
        .order_by(model_listaprecio.MListaPrecio.nombre)\
        .all()

    return {
        "idEmpresa": id_empresa,
        "listsucursales": sucursales,
        "listnegocio": negocios,
        "listCategorias": categorias,
        "listListaPrecio": listas_precio
    }


def _enriquecer_ventas(db: Session, id_emp: int, items: list[dict]) -> None:
    """Agrega a cada venta de la pagina su vista (POS o directa) y el estado de la factura electronica,
    con una sola consulta por dato (filtradas por empresa). Modifica `items` en el lugar."""
    if not items:
        return
    ids = [i["id_trans"] for i in items]
    vistas = dict(db.execute(
        text("SELECT id_trans, vista FROM t_facturas WHERE id_emp = :id_emp AND id_trans = ANY(:ids)"),
        {"id_emp": id_emp, "ids": ids}
    ).all())
    for item in items:
        item["vista"] = vistas.get(item["id_trans"])

    fe = {f.id_trans: f for f in db.execute(
        text("SELECT id_trans, estado, codigo_error, ultimo_error FROM t_facturaelectronica WHERE id_emp = :id_emp AND id_trans = ANY(:ids)"),
        {"id_emp": id_emp, "ids": ids}
    ).all()}
    for item in items:
        f = fe.get(item["id_trans"])
        item["dian"] = None if f is None else {
            "estado": f.estado, "codigo": f.codigo_error, "mensaje": f.ultimo_error,
            "reenviable": f.estado not in ("VALIDADA", "ENVIANDO")}


def get_ventasrealizadas_data(
    db: Session, id_emp: int, fechainicial: date, fechafinal: date,
    id_sucursal: int, id_caja: int, page: int, size: int,
    tipos_documento: list[str] | None = None,
    solo_con_descuento: bool = False,
    clientes: list[int] | None = None,
    articulos: list[int] | None = None,
    estado_dian: str | None = None
):
    param_tipos_documento = tipos_documento if tipos_documento else None
    param_clientes = clientes if clientes else None
    param_articulos = articulos if articulos else None
    param_estado_dian = estado_dian or None

    stats = db.execute(
        text("SELECT * FROM monitoroperaciones_ventas_kpi(:id_emp, :fechainicial, :fechafinal, :id_sucursal, :id_caja, :tipos_documento, :solo_con_descuento, :clientes, :articulos, param_estado_dian => :estado_dian)"),
        {"id_emp": id_emp, "fechainicial": fechainicial, "fechafinal": fechafinal, "id_sucursal": id_sucursal, "id_caja": id_caja,
         "tipos_documento": param_tipos_documento, "solo_con_descuento": solo_con_descuento, "clientes": param_clientes, "articulos": param_articulos,
         "estado_dian": param_estado_dian}
    ).first()

    # Facturas electronicas que piden atencion (pendientes, con datos incompletos o rechazadas) dentro de los mismos filtros.
    # Si el usuario ya filtra por un estado, la tarjeta no aporta nada nuevo y no se muestra.
    por_atender = None
    if param_estado_dian is None:
        por_atender = db.execute(
            text("SELECT totalventas FROM monitoroperaciones_ventas_kpi(:id_emp, :fechainicial, :fechafinal, :id_sucursal, :id_caja, :tipos_documento, :solo_con_descuento, :clientes, :articulos, param_estado_dian => 'POR_ATENDER')"),
            {"id_emp": id_emp, "fechainicial": fechainicial, "fechafinal": fechafinal, "id_sucursal": id_sucursal, "id_caja": id_caja,
             "tipos_documento": param_tipos_documento, "solo_con_descuento": solo_con_descuento, "clientes": param_clientes, "articulos": param_articulos}
        ).scalar()

    valor_formateado = f"${stats.valorvendido / 1_000_000:.1f}M" if stats.valorvendido >= 1_000_000 else f"${stats.valorvendido:,.0f}"

    kpis = [
        {
            "titulo": "Total Ventas",
            "valor": str(stats.totalventas),
            "icono": "receipt_long",
            "color": "#2196f3"
        },
        {
            "titulo": "Valor Vendido",
            "valor": valor_formateado,
            "icono": "payments",
            "color": "#43a047"
        }
    ]
    if por_atender:
        kpis.append({
            "titulo": "Facturas por atender (DIAN)",
            "valor": str(por_atender),
            "icono": "warning",
            "color": "#f57c00"
        })

    total_records = stats.totalventas
    offset = page * size

    result = db.execute(
        text("SELECT * FROM monitoroperaciones_ventas_vista1(:id_emp, :fechainicial, :fechafinal, :id_sucursal, :id_caja, :lim, :off, :tipos_documento, :solo_con_descuento, :clientes, :articulos, param_estado_dian => :estado_dian)"),
        {"id_emp": id_emp, "fechainicial": fechainicial, "fechafinal": fechafinal, "id_sucursal": id_sucursal, "id_caja": id_caja, "lim": size, "off": offset,
         "tipos_documento": param_tipos_documento, "solo_con_descuento": solo_con_descuento, "clientes": param_clientes, "articulos": param_articulos,
         "estado_dian": param_estado_dian}
    ).all()

    items = [dict(row._mapping) for row in result]

    _enriquecer_ventas(db, id_emp, items)

    total_pages = (total_records + size - 1) // size

    return {
        "totalElements": total_records,
        "totalPages": total_pages,
        "number": page,
        "size": size,
        "kpis": kpis,
        "detalles": items
    }


def get_precios(db: Session, id_emp: int, lista: int, negocio: int, categoria: int, subcategoria: int, page: int, size: int, articulos: list[int] | None = None):
    param_articulos = articulos if articulos else None

    stats = db.execute(
        text("SELECT * FROM monitorventas_kpi_precio(:id_emp, :param_lista_id, :param_negocio_id, :param_categoria_id, :param_subcategoria_id, :param_articulos)"),
        {"id_emp": id_emp, "param_lista_id": lista, "param_negocio_id": negocio, "param_categoria_id": categoria, "param_subcategoria_id": subcategoria, "param_articulos": param_articulos}
    ).first()

    # Un solo KPI no aporta info que el paginador ya no muestre (misma convencion que costos)
    kpis = []

    total_records = stats.totalarticulos
    offset = page * size

    result = db.execute(
        text("SELECT * FROM monitorventas_precio(:id_emp, :param_lista_id, :param_negocio_id, :param_categoria_id, :param_subcategoria_id, :param_limit, :param_pagina, :param_articulos)"),
        {"id_emp": id_emp, "param_lista_id": lista, "param_negocio_id": negocio, "param_categoria_id": categoria, "param_subcategoria_id": subcategoria, "param_limit": size, "param_pagina": offset, "param_articulos": param_articulos}
    ).all()

    items = [row._mapping for row in result]
    total_pages = (total_records + size - 1) // size

    return {
        "totalElements": total_records,
        "totalPages": total_pages,
        "number": page,
        "size": size,
        "kpis": kpis,
        "detalles": items
    }


def get_precios_export_data(db: Session, id_emp: int, lista: int, negocio: int, categoria: int, subcategoria: int, articulos: list[int] | None = None):
    param_articulos = articulos if articulos else None
    return db.execute(
        text("SELECT * FROM monitorventas_precio(:id_emp, :param_lista_id, :param_negocio_id, :param_categoria_id, :param_subcategoria_id, :param_limit, :param_pagina, :param_articulos, false)"),
        {"id_emp": id_emp, "param_lista_id": lista, "param_negocio_id": negocio, "param_categoria_id": categoria, "param_subcategoria_id": subcategoria, "param_limit": 0, "param_pagina": 0, "param_articulos": param_articulos}
    ).all()


def generar_excel_precios(filas) -> BytesIO:
    wb = Workbook()
    ws = wb.active
    ws.title = "Precios"

    encabezados = ["Negocio", "Lista", "Categoria", "Sub Categoria", "Articulo", "Descripcion", "Precio"]
    ws.append(encabezados)
    for celda in ws[1]:
        celda.font = Font(bold=True)

    for fila in filas:
        ws.append([
            fila.negocio, fila.lista, fila.categoria, fila.subcategoria,
            fila.cod_articulo, fila.nom_articulo, float(fila.precio)
        ])

    for columna in ws.columns:
        longitud = max((len(str(celda.value)) if celda.value is not None else 0) for celda in columna)
        ws.column_dimensions[columna[0].column_letter].width = longitud + 2

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer


# Historial de precio de un articulo en una lista: p_precios es el ledger
# completo (nunca promedia), asi que se lee directo sin necesitar una tabla
# "kardex" intermedia como la que si hace falta para costos (s_costovariacion).
def get_precio_historial(db: Session, id_emp: int, id_articulo: int, id_lista: int):
    result = db.execute(
        text("""
            SELECT p.fecha_mod, a.documento, a.nro_docum, p.origen,
                p.precio_anterior, p.precio_nuevo, p.usuario_mod
            FROM p_precios p
            LEFT JOIN t_ajusteprecio_lista a ON a.id_trans = p.id_trans AND a.id_articulo = p.id_articulo
            WHERE p.id_emp = :id_emp AND p.id_articulo = :id_articulo AND p.id_lista = :id_lista
            ORDER BY p.fecha_mod DESC
        """),
        {"id_emp": id_emp, "id_articulo": id_articulo, "id_lista": id_lista}
    ).all()
    return [row._mapping for row in result]


def get_ventasrealizadas_export_data(
    db: Session, id_emp: int, fechainicial: date, fechafinal: date,
    id_sucursal: int, id_caja: int,
    tipos_documento: list[str] | None = None,
    solo_con_descuento: bool = False,
    clientes: list[int] | None = None,
    articulos: list[int] | None = None,
    estado_dian: str | None = None
) -> list[dict]:
    """Todas las ventas del informe (sin paginar) con los mismos filtros, para exportar a Excel."""
    result = db.execute(
        text("SELECT * FROM monitoroperaciones_ventas_vista1(:id_emp, :fechainicial, :fechafinal, :id_sucursal, :id_caja, 0, 0, :tipos_documento, :solo_con_descuento, :clientes, :articulos, param_incluir_limite => false, param_estado_dian => :estado_dian)"),
        {"id_emp": id_emp, "fechainicial": fechainicial, "fechafinal": fechafinal, "id_sucursal": id_sucursal, "id_caja": id_caja,
         "tipos_documento": tipos_documento or None, "solo_con_descuento": solo_con_descuento,
         "clientes": clientes or None, "articulos": articulos or None, "estado_dian": estado_dian or None}
    ).all()
    items = [dict(row._mapping) for row in result]
    _enriquecer_ventas(db, id_emp, items)
    return items


_ETIQUETA_DIAN = {
    "VALIDADA": "Validada", "PENDIENTE": "Pendiente", "ENVIANDO": "Enviando",
    "ERROR_DATOS": "Datos incompletos", "RECHAZADA": "Rechazada",
}


def generar_excel_ventasrealizadas(filas: list[dict]) -> BytesIO:
    wb = Workbook()
    ws = wb.active
    ws.title = "Ventas realizadas"

    ws.append(["Sucursal", "Documento", "Factura", "Estado DIAN", "Fecha", "Cliente", "Caja", "Importe"])
    for celda in ws[1]:
        celda.font = Font(bold=True)

    total = 0.0
    for fila in filas:
        dian = fila.get("dian")
        importe = float(fila["importe"])
        total += importe
        ws.append([
            fila["nombre_sucursal"], fila["tipo_documento"], fila["factura"],
            _ETIQUETA_DIAN.get(dian["estado"], dian["estado"]) if dian else "Sin factura electrónica",
            fila["fecha"], fila["nombre_cliente"], fila["nombre_caja"], importe
        ])

    ws.append([None, None, None, None, None, None, "Total", total])
    for celda in ws[ws.max_row]:
        celda.font = Font(bold=True)

    for fila_excel in ws.iter_rows(min_row=2, min_col=5, max_col=5):
        fila_excel[0].number_format = "dd/mm/yyyy hh:mm"
    for fila_excel in ws.iter_rows(min_row=2, min_col=8, max_col=8):
        fila_excel[0].number_format = "#,##0.00"

    for columna in ws.columns:
        longitud = max((len(str(celda.value)) if celda.value is not None else 0) for celda in columna)
        ws.column_dimensions[columna[0].column_letter].width = min(longitud + 2, 60)

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer


# ****************************************************** INICIO Reporte de Turnos
# Misma hora de la factura que usa la impresion (primer log, luego fecha_mod, luego la fecha del documento)
_FECHA_HORA_FACTURA = ("COALESCE(CASE WHEN f.logs::jsonb -> 0 ->> 'fecha_mod' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}' "
                       "THEN (f.logs::jsonb -> 0 ->> 'fecha_mod')::timestamp END, f.fecha_mod, f.fec_doc::timestamp)")


def _turnos_base(db: Session, id_emp: int, hoy: date, id_turno: int | None = None) -> list[dict]:
    """Turnos de hoy (abiertos o cerrados) y turnos abiertos de dias anteriores, de la empresa activa;
    con id_turno, solo ese turno (de cualquier fecha).
    El numero de turno se cuenta entre los de su caja en su dia, asi un turno viejo conserva su numero real."""
    filas = db.execute(text("""
        WITH base AS (
            SELECT ta.id AS id_turno, ta.id_caja, ta.fec_doc, ta.status AS abierto, ta.imp_base,
                   COALESCE(ta.fecha_apertura AT TIME ZONE 'UTC' AT TIME ZONE 'America/Bogota', ta.fec_doc::timestamp) AS fecha_apertura,
                   c.nom_caja, c.id_sucursal_emp AS id_sucursal, s.nom_sucursal,
                   COALESCE((SELECT u.nom_usuario FROM md_usuarios u WHERE u.usuario = ta.usuario LIMIT 1), ta.usuario) AS cajero,
                   ROW_NUMBER() OVER (PARTITION BY ta.id_caja, ta.fec_doc ORDER BY ta.fecha_apertura NULLS FIRST, ta.id) AS numero_turno
            FROM t_abrirturno ta
            JOIN m_cajas c ON c.id = ta.id_caja
            JOIN m_sucursales s ON s.id = c.id_sucursal_emp
            WHERE ta.id_emp = :id_emp
        )
        SELECT * FROM base
        WHERE CASE WHEN CAST(:id_turno AS integer) IS NULL THEN fec_doc = :hoy OR (abierto AND fec_doc < :hoy)
                   ELSE id_turno = CAST(:id_turno AS integer) END
        ORDER BY id_sucursal, nom_caja, fec_doc, numero_turno
    """), {"id_emp": id_emp, "hoy": hoy, "id_turno": id_turno}).mappings().all()
    return [dict(f) for f in filas]


def get_turnos_tablero(db: Session, id_emp: int, id_sucursal: int, ids_turno: list[int]) -> dict:
    """Tablero del dia: una tarjeta por turno. Los indicadores suman solo los turnos de hoy; los turnos
    abiertos de dias anteriores se listan aparte y no entran en ningun total."""
    ahora_local = db.execute(text("SELECT now() AT TIME ZONE 'America/Bogota'")).scalar()
    hoy = ahora_local.date()

    todos = _turnos_base(db, id_emp, hoy)
    seleccion = [
        t for t in todos
        if (not id_sucursal or t["id_sucursal"] == id_sucursal) and (not ids_turno or t["id_turno"] in ids_turno)
    ]

    opciones = [{
        "id_turno": t["id_turno"], "nom_caja": t["nom_caja"], "id_sucursal": t["id_sucursal"],
        "numero_turno": t["numero_turno"], "cajero": t["cajero"], "fec_doc": t["fec_doc"],
        "fecha_apertura": t["fecha_apertura"], "dia_anterior": t["fec_doc"] < hoy,
    } for t in todos]

    turnos, facturas = _armar_tarjetas(db, id_emp, seleccion, hoy)

    de_hoy = [t for t in turnos if not t["dia_anterior"]]
    ultimas = [facturas[t["id_turno"]]["ultima"] for t in de_hoy
               if t["id_turno"] in facturas and facturas[t["id_turno"]].get("ultima")]
    kpis = {
        "vendido_hoy": sum((t["vendido"] for t in de_hoy), Decimal(0)),
        "facturas": sum(t["facturas"] for t in de_hoy),
        "ultima_venta": max(ultimas) if ultimas else None,
        "turnos_abiertos": sum(1 for t in de_hoy if t["abierto"]),
        "turnos_cerrados": sum(1 for t in de_hoy if not t["abierto"]),
        "anteriores_sin_cerrar": sum(1 for t in turnos if t["dia_anterior"]),
    }
    return {"hoy": hoy, "generado_en": ahora_local, "kpis": kpis, "turnos": turnos, "opciones": opciones}


def get_tarjeta_turno(db: Session, id_emp: int, id_turno: int) -> dict | None:
    """La tarjeta de UN turno (de cualquier fecha) con las mismas cifras del Reporte de turnos;
    la usa tambien la tirilla del cierre. None si el turno no es de la empresa."""
    hoy = db.execute(text("SELECT (now() AT TIME ZONE 'America/Bogota')::date")).scalar()
    base = _turnos_base(db, id_emp, hoy, id_turno)
    if not base:
        return None
    turnos, _ = _armar_tarjetas(db, id_emp, base, hoy)
    return turnos[0]


def _armar_tarjetas(db: Session, id_emp: int, seleccion: list[dict], hoy: date) -> tuple[list[dict], dict]:
    """Cifras de cada turno (ventas, medios de pago, efectivo, devoluciones y cierre).
    Devuelve (tarjetas, resumen de facturas por turno)."""
    ids = [t["id_turno"] for t in seleccion]
    facturas: dict[int, dict] = {}
    movimientos: dict[int, list] = {}
    notas: dict[int, dict] = {}
    cierres: dict[int, dict] = {}
    if ids:
        for f in db.execute(text(f"""
            SELECT f.id_turno, COUNT(*) AS facturas, COALESCE(SUM(f.imp_total), 0) AS vendido,
                   MAX({_FECHA_HORA_FACTURA}) AS ultima
            FROM t_facturas f
            WHERE f.id_emp = :id_emp AND f.id_turno = ANY(:ids)
            GROUP BY f.id_turno
        """), {"id_emp": id_emp, "ids": ids}).mappings():
            facturas[f["id_turno"]] = dict(f)

        # td_abrirturno no lleva id_emp: se consulta solo por turnos ya filtrados por empresa
        for m in db.execute(text("""
            SELECT td.id_turno, mp.tipo AS medio, td.vista, SUM(td.importe) AS importe
            FROM td_abrirturno td
            JOIN m_mediopagos mp ON mp.id = td.id_mediopago
            WHERE td.id_turno = ANY(:ids)
            GROUP BY td.id_turno, mp.tipo, td.vista
        """), {"ids": ids}).mappings():
            movimientos.setdefault(m["id_turno"], []).append(dict(m))

        for n in db.execute(text("""
            SELECT id_turno, COUNT(*) AS cantidad, COALESCE(SUM(imp_total), 0) AS valor
            FROM t_notafactura
            WHERE id_emp = :id_emp AND id_turno = ANY(:ids)
            GROUP BY id_turno
        """), {"id_emp": id_emp, "ids": ids}).mappings():
            notas[n["id_turno"]] = dict(n)

        for c in db.execute(text("""
            SELECT id_turno, fecha_cierre, imp_descuadre
            FROM t_cierreturno
            WHERE id_emp = :id_emp AND id_turno = ANY(:ids)
        """), {"id_emp": id_emp, "ids": ids}).mappings():
            cierres[c["id_turno"]] = dict(c)

    turnos = []
    for t in seleccion:
        fac = facturas.get(t["id_turno"], {})
        nota = notas.get(t["id_turno"], {})
        cierre = cierres.get(t["id_turno"])
        medios: dict[str, Decimal] = {}
        efectivo_ventas = Decimal(0)
        movimientos_caja = Decimal(0)
        for m in movimientos.get(t["id_turno"], []):
            # Igual que el cierre de turno: el efectivo se identifica por el nombre del medio
            es_efectivo = m["medio"] == "Efectivo"
            if m["vista"] == "MovCaja":
                if es_efectivo:
                    movimientos_caja += m["importe"]
            else:
                medios[m["medio"]] = medios.get(m["medio"], Decimal(0)) + m["importe"]
                if es_efectivo:
                    efectivo_ventas += m["importe"]
        # Lo vendido que no entro por ningun medio de pago es lo que quedo a credito
        a_credito = fac.get("vendido", Decimal(0)) - sum(medios.values(), Decimal(0))
        if a_credito > 0:
            medios["Crédito"] = a_credito

        base = t["imp_base"] or Decimal(0)
        turnos.append({
            "id_turno": t["id_turno"], "id_caja": t["id_caja"], "nom_caja": t["nom_caja"],
            "id_sucursal": t["id_sucursal"], "nom_sucursal": t["nom_sucursal"],
            "numero_turno": t["numero_turno"], "cajero": t["cajero"], "fec_doc": t["fec_doc"],
            "fecha_apertura": t["fecha_apertura"],
            "fecha_cierre": cierre["fecha_cierre"] if cierre else None,
            "abierto": t["abierto"], "dia_anterior": t["fec_doc"] < hoy,
            "facturas": fac.get("facturas", 0), "vendido": fac.get("vendido", Decimal(0)),
            "medios": [{"medio": k, "importe": v} for k, v in medios.items()],
            "base_apertura": base, "efectivo_ventas": efectivo_ventas, "movimientos_caja": movimientos_caja,
            "total_final": base + efectivo_ventas + movimientos_caja,
            "devoluciones_valor": nota.get("valor", Decimal(0)), "devoluciones_cantidad": nota.get("cantidad", 0),
            "descuadre": cierre["imp_descuadre"] if cierre and cierre["imp_descuadre"] else None,
        })

    return turnos, facturas


def get_facturas_turno(db: Session, id_emp: int, id_turno: int, page: int, size: int) -> dict:
    """Facturas de un turno, con el mismo formato del informe de Ventas Realizadas (lo reutiliza el detalle)."""
    existe = db.execute(
        text("SELECT 1 FROM t_abrirturno WHERE id = :id_turno AND id_emp = :id_emp"),
        {"id_turno": id_turno, "id_emp": id_emp}).first()
    if not existe:
        raise HTTPException(status_code=404, detail="Turno no encontrado")

    total_records = db.execute(
        text("SELECT COUNT(*) FROM t_facturas WHERE id_emp = :id_emp AND id_turno = :id_turno"),
        {"id_emp": id_emp, "id_turno": id_turno}).scalar()

    rows = db.execute(text("""
        SELECT A.id_trans, S.nom_sucursal AS nombre_sucursal, COALESCE(MD.clase_docum, 'Sin Clasificar') AS tipo_documento,
               COALESCE(A.serie_docum || A.nro_docum::text, 'Pendiente') AS factura, A.fec_doc AS fecha,
               C.nom_cliente AS nombre_cliente, CJ.nom_caja AS nombre_caja, A.imp_total AS importe
        FROM t_facturas A
        JOIN m_sucursales S ON S.id = A.id_sucursal_emp
        JOIN m_clientes C ON C.id_cliente = A.id_cliente
        LEFT JOIN m_documventas MD ON MD.id_emp = A.id_emp AND MD.id_sucursal_emp = A.id_sucursal_emp AND MD.documento = A.documento
        LEFT JOIN t_abrirturno T ON T.id = A.id_turno
        LEFT JOIN m_cajas CJ ON CJ.id = COALESCE(T.id_caja, A.id_caja)
        WHERE A.id_emp = :id_emp AND A.id_turno = :id_turno
        ORDER BY A.id_trans DESC
        LIMIT :lim OFFSET :off
    """), {"id_emp": id_emp, "id_turno": id_turno, "lim": size, "off": page * size}).mappings().all()

    items = [dict(r) for r in rows]
    _enriquecer_ventas(db, id_emp, items)
    return {
        "totalElements": total_records, "totalPages": (total_records + size - 1) // size,
        "number": page, "size": size, "kpis": [], "detalles": items,
    }
# ****************************************************** FIN Reporte de Turnos
