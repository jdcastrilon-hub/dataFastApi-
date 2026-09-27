from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import List, Optional

from openpyxl import Workbook
from openpyxl.styles import Font
from sqlalchemy import text
from sqlalchemy.orm import Session


def _fmt_money(valor) -> str:
    valor = valor or Decimal(0)
    if abs(valor) >= 1_000_000:
        return f"${valor / 1_000_000:.1f}M"
    return f"${valor:,.0f}"


def _params_contratos(id_emp: int, fecha_inicial: Optional[date], fecha_final: Optional[date],
                      estado: str, clientes: List[int]) -> dict:
    return {
        "id_emp": id_emp,
        "fi": fecha_inicial,
        "ff": fecha_final,
        "estado": estado,
        # Lista vacia = todos los clientes (la funcion lo resuelve con cardinality=0)
        "clientes": clientes or None
    }


# Saldo sale de s_carteraclientes (ledger de dinero), no de td_prestamos - ver
# migracion 10e78c80fa0a. Un contrato sin fila en cartera (originado antes de
# sp_prestamo_desembolso, fase 1) no aparece en este monitor.
def get_contratos(db: Session, id_emp: int, fecha_inicial: Optional[date], fecha_final: Optional[date],
                  estado: str, clientes: List[int], page: int, size: int):
    params = _params_contratos(id_emp, fecha_inicial, fecha_final, estado, clientes)

    stats = db.execute(
        text("""SELECT * FROM monitorprestamos_kpi(:id_emp, :fi, :ff, :estado, CAST(:clientes AS integer[]))"""),
        params
    ).first()

    kpis = [
        {"titulo": "Capital Prestado", "valor": _fmt_money(stats.capital_prestado), "icono": "payments", "color": "#1565c0"},
        {"titulo": "Saldo por Cobrar", "valor": _fmt_money(stats.saldo_por_cobrar), "icono": "account_balance_wallet", "color": "#2e7d32"},
    ]

    total_records = stats.total_registros
    offset = page * size

    result = db.execute(
        text("""SELECT * FROM monitorprestamos_vista1(:id_emp, :fi, :ff, :estado, :lim, :off, CAST(:clientes AS integer[]), true)"""),
        {**params, "lim": size, "off": offset}
    ).all()
    items = [row._mapping for row in result]

    total_pages = (total_records + size - 1) // size if size else 0

    return {
        "totalElements": total_records,
        "totalPages": total_pages,
        "number": page,
        "size": size,
        "kpis": kpis,
        "detalles": items
    }


def get_contratos_export_data(db: Session, id_emp: int, fecha_inicial: Optional[date], fecha_final: Optional[date],
                              estado: str, clientes: List[int]):
    params = _params_contratos(id_emp, fecha_inicial, fecha_final, estado, clientes)
    # param_incluir_limite=false: misma funcion y mismos filtros que la grilla paginada, pero trae todas las filas
    return db.execute(
        text("""SELECT * FROM monitorprestamos_vista1(:id_emp, :fi, :ff, :estado, 0, 0, CAST(:clientes AS integer[]), false)"""),
        params
    ).all()


def generar_excel_contratos(filas) -> BytesIO:
    wb = Workbook()
    ws = wb.active
    ws.title = "Contratos Prestamos"

    encabezados = ["Nro", "Desembolso", "Vence", "Documento Cliente", "Cliente", "Capital", "Tasa %",
                   "Cuotas", "Valor Cuota", "Saldo", "Estado", "Cobrador"]
    ws.append(encabezados)
    for celda in ws[1]:
        celda.font = Font(bold=True)

    for fila in filas:
        ws.append([
            fila.nro_docum, fila.fec_desembolso, fila.fec_fin, fila.cod_tit, fila.nom_cliente,
            float(fila.capital), float(fila.tasa_pct), fila.num_cuotas, float(fila.valor_cuota),
            float(fila.saldo), fila.id_estado, fila.cobrador
        ])

    for columna in ws.columns:
        longitud = max((len(str(celda.value)) if celda.value is not None else 0) for celda in columna)
        ws.column_dimensions[columna[0].column_letter].width = min(longitud + 2, 40)

    ws.freeze_panes = "A2"

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer
