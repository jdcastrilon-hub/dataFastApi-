"""Excel de conteo por equipo (Inventario Fisico > Carga de resultado).

Un archivo por equipo, para su responsable. Hoja "Conteo": solo las columnas "Conteo real" y
"Observacion" estan desbloqueadas (hoja protegida sin clave: evita errores, no es seguridad). Hoja
oculta "_control": id del inventario y del equipo, para rechazar un archivo de otro inventario/equipo.
Este modulo solo arma y lee archivos; no toca la base de datos."""
import io
from datetime import datetime
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Protection
from openpyxl.worksheet.datavalidation import DataValidation

FORMATO = "INVFISICO_CONTEO_V1"
HOJA_CONTEO = "Conteo"
HOJA_CONTROL = "_control"
HOJA_INSTRUCCIONES = "Instrucciones"

COL_LINEA = "Línea"
COL_CATEGORIA = "Categoría"
COL_SUBCATEGORIA = "Subcategoría"
COL_CODIGO = "Código"
COL_ARTICULO = "Artículo"
COL_BARRAS = "Código de barras"
COL_UNIDAD = "Unidad"
COL_LOTE = "Lote"
COL_TEORICA = "Teórica"
COL_CONTEO = "Conteo real"
COL_OBS = "Observación"

RELLENO_EDITABLE = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
RELLENO_BLOQUEADO = PatternFill(start_color="F2F2F2", end_color="F2F2F2", fill_type="solid")


def generar_excel_equipo(cabecera: Dict[str, Any], nro_equipo: int, responsable: Optional[str],
                         lineas: List[Dict[str, Any]]) -> BytesIO:
    """lineas: dicts con linea, nom_categoria, nom_subcategoria, cod_articulo, nom_articulo, cod_barra,
    cod_unidad, codigo_lote, cant_teorica, cant_contada, obs_conteo (en el orden en que se recorre la bodega)."""
    con_lote = any(l["id_lote"] != 0 for l in lineas)
    con_teorica = not cabecera["conteo_ciego"]

    encabezados = [COL_LINEA, COL_CATEGORIA, COL_SUBCATEGORIA, COL_CODIGO, COL_ARTICULO, COL_BARRAS, COL_UNIDAD]
    if con_lote:
        encabezados.append(COL_LOTE)
    if con_teorica:
        encabezados.append(COL_TEORICA)
    encabezados += [COL_CONTEO, COL_OBS]

    wb = Workbook()
    ws = wb.active
    ws.title = HOJA_CONTEO
    ws.append(encabezados)
    for celda in ws[1]:
        celda.font = Font(bold=True)
        if celda.value in (COL_CONTEO, COL_OBS):
            celda.fill = RELLENO_EDITABLE

    for l in lineas:
        fila: List[Any] = [
            l["linea"], l["nom_categoria"], l["nom_subcategoria"], l["cod_articulo"], l["nom_articulo"],
            str(l["cod_barra"]) if l["cod_barra"] is not None else "", l["cod_unidad"] or ""]
        if con_lote:
            fila.append(l["codigo_lote"] or "")
        if con_teorica:
            fila.append(l["cant_teorica"])
        fila += [l["cant_contada"], l["obs_conteo"]]
        ws.append(fila)

    ultima = ws.max_row
    col_conteo = encabezados.index(COL_CONTEO) + 1
    col_obs = encabezados.index(COL_OBS) + 1
    col_barras = encabezados.index(COL_BARRAS) + 1

    for fila in range(2, ultima + 1):
        # El codigo de barras es texto: evita que Excel lo convierta a notacion cientifica.
        ws.cell(row=fila, column=col_barras).number_format = "@"
        for col in (col_conteo, col_obs):
            ws.cell(row=fila, column=col).protection = Protection(locked=False)
            ws.cell(row=fila, column=col).fill = RELLENO_EDITABLE

    if ultima >= 2:
        validacion = DataValidation(
            type="whole", operator="greaterThanOrEqual", formula1="0", allow_blank=True,
            showErrorMessage=True, errorTitle="Conteo real",
            error="Digite un número entero mayor o igual a 0, o deje la celda vacía si no contó este artículo.")
        ws.add_data_validation(validacion)
        letra = ws.cell(row=1, column=col_conteo).column_letter
        validacion.add(f"{letra}2:{letra}{ultima}")

    for columna in ws.columns:
        longitud = max(len(str(c.value)) if c.value is not None else 0 for c in columna)
        ws.column_dimensions[columna[0].column_letter].width = min(max(longitud + 3, 10), 45)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{ws.cell(row=1, column=len(encabezados)).column_letter}{max(ultima, 1)}"
    ws.protection.sheet = True
    ws.protection.autoFilter = False
    ws.protection.formatColumns = False

    # --- Instrucciones ---
    info = wb.create_sheet(HOJA_INSTRUCCIONES)
    info.append([f"Inventario físico N° {cabecera['nro_docum']} — Equipo {nro_equipo}"])
    info["A1"].font = Font(bold=True)
    info.append([f"Bodega: {cabecera['nom_bodega']}"])
    if responsable:
        info.append([f"Responsable del archivo: {responsable}"])
    info.append([])
    for texto in (
        "1. Digite en la columna «Conteo real» la cantidad que contó de cada artículo.",
        "2. Deje la celda VACÍA si no contó ese artículo. Si lo contó y no hay existencias, digite 0.",
        "3. Solo se aceptan números enteros mayores o iguales a 0.",
        "4. Use «Observación» para anotar novedades (opcional).",
        "5. No agregue, borre ni cambie de lugar columnas o filas: el archivo se rechaza si no coincide con el inventario.",
        "6. Guarde el archivo y súbalo en Inventario > Procesos > Toma Inventario > Carga de resultado.",
        "7. Si necesita corregir, vuelva a subir el archivo: reemplaza el conteo anterior de este equipo.",
    ):
        info.append([texto])
    info.column_dimensions["A"].width = 110

    # --- Control (oculta) ---
    ctl = wb.create_sheet(HOJA_CONTROL)
    for clave, valor in (
        ("formato", FORMATO), ("id_emp", cabecera["id_emp"]), ("id_trans", cabecera["id_trans"]),
        ("nro_equipo", nro_equipo), ("nro_docum", cabecera["nro_docum"]),
        ("generado", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    ):
        ctl.append([clave, valor])
    ctl.sheet_state = "hidden"

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer


class ArchivoInvalido(Exception):
    """El archivo no es un Excel de conteo valido (mensaje apto para mostrar al usuario)."""


def leer_excel_conteo(contenido: bytes) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Devuelve (control, filas). Cada fila: fila (n° en Excel), linea, cod_barra, lote, conteo (crudo), obs."""
    try:
        libro = load_workbook(io.BytesIO(contenido), data_only=True)
    except Exception:
        raise ArchivoInvalido("El archivo no es un Excel (.xlsx) válido.")

    if HOJA_CONTROL not in libro.sheetnames or HOJA_CONTEO not in libro.sheetnames:
        raise ArchivoInvalido("El archivo no corresponde a un Excel de conteo descargado desde este inventario.")

    control: Dict[str, Any] = {}
    for fila in libro[HOJA_CONTROL].iter_rows(values_only=True):
        if fila and fila[0] is not None:
            control[str(fila[0]).strip()] = fila[1]
    if control.get("formato") != FORMATO:
        raise ArchivoInvalido("El archivo no corresponde a un Excel de conteo descargado desde este inventario.")

    filas = list(libro[HOJA_CONTEO].iter_rows(values_only=True))
    if not filas:
        raise ArchivoInvalido("La hoja «Conteo» está vacía.")
    encabezado = [str(c).strip() if c is not None else "" for c in filas[0]]
    for requerido in (COL_LINEA, COL_BARRAS, COL_CONTEO, COL_OBS):
        if requerido not in encabezado:
            raise ArchivoInvalido(f"Falta la columna «{requerido}» en la hoja «Conteo».")

    i_linea = encabezado.index(COL_LINEA)
    i_barras = encabezado.index(COL_BARRAS)
    i_conteo = encabezado.index(COL_CONTEO)
    i_obs = encabezado.index(COL_OBS)
    i_lote = encabezado.index(COL_LOTE) if COL_LOTE in encabezado else None
    control["_tiene_lote"] = i_lote is not None

    resultado = []
    for n, fila in enumerate(filas[1:], start=2):
        if fila is None or all(c is None or str(c).strip() == "" for c in fila):
            continue
        resultado.append({
            "fila": n,
            "linea": fila[i_linea],
            "cod_barra": fila[i_barras],
            "lote": fila[i_lote] if i_lote is not None else None,
            "conteo": fila[i_conteo],
            "obs": fila[i_obs],
        })
    return control, resultado


def a_entero_no_negativo(valor: Any) -> Tuple[Optional[int], Optional[str]]:
    """(cantidad, error). Vacio = (None, None) = no contado. 0 es un conteo valido."""
    if valor is None:
        return None, None
    if isinstance(valor, bool):
        return None, "el conteo debe ser un número entero mayor o igual a 0"
    if isinstance(valor, str):
        texto = valor.strip()
        if texto == "":
            return None, None
        if not texto.isdigit():
            return None, f"«{texto}» no es un número entero mayor o igual a 0"
        return int(texto), None
    if isinstance(valor, (int, float)):
        if valor != int(valor):
            return None, f"{valor} no es un número entero"
        if valor < 0:
            return None, f"{int(valor)} es negativo"
        return int(valor), None
    return None, "el conteo debe ser un número entero mayor o igual a 0"
