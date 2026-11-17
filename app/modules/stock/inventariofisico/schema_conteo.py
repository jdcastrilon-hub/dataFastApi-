from datetime import datetime
from decimal import Decimal
from typing import List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


# --- Combo de inventarios abiertos (selector de la pantalla Carga de resultado) ---
class InventarioAbiertoCombo(BaseModel):
    id_trans: int = Field(alias="idTrans")
    nro_docum: int = Field(alias="nroDocum")
    nom_bodega: Optional[str] = Field(None, alias="nomBodega")
    fecha_foto: datetime = Field(alias="fechaFoto")
    estado_inventario: str = Field(alias="estadoInventario")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


# --- Avance del conteo por equipo ---
class EquipoAvance(BaseModel):
    nro_equipo: int = Field(alias="nroEquipo")
    responsable: Optional[str] = Field(None, alias="responsable")
    integrantes: List[str] = Field(default=[])
    lineas: int = Field(alias="lineas")
    contadas: int = Field(alias="contadas")
    estado: Literal["PENDIENTE", "PARCIAL", "COMPLETO"] = Field(alias="estado")
    fecha_carga: Optional[datetime] = Field(None, alias="fechaCarga")
    usuario_carga: Optional[str] = Field(None, alias="usuarioCarga")
    nombre_archivo: Optional[str] = Field(None, alias="nombreArchivo")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class AvanceConteoResponse(BaseModel):
    id_trans: int = Field(alias="idTrans")
    nro_docum: int = Field(alias="nroDocum")
    id_bodega: int = Field(alias="idBodega")
    nom_bodega: Optional[str] = Field(None, alias="nomBodega")
    nom_estado: Optional[str] = Field(None, alias="nomEstado")
    fecha_foto: datetime = Field(alias="fechaFoto")
    estado_inventario: str = Field(alias="estadoInventario")
    conteo_ciego: bool = Field(alias="conteoCiego")
    tolerancia_pct: Optional[Decimal] = Field(None, alias="toleranciaPct")
    tolerancia_valor: Optional[Decimal] = Field(None, alias="toleranciaValor")
    fecha_cierre: Optional[datetime] = Field(None, alias="fechaCierre")
    usuario_cierre: Optional[str] = Field(None, alias="usuarioCierre")
    total_lineas: int = Field(alias="totalLineas")
    total_contadas: int = Field(alias="totalContadas")
    equipos: List[EquipoAvance] = Field(default=[])

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


# --- Resultado de subir el Excel de un equipo ---
class ErrorFilaConteo(BaseModel):
    fila: int
    mensaje: str


# --- Revision de diferencias ---
EstadoLinea = Literal["SIN_CONTAR", "CORRECTA", "RECONTEADA", "FUERA_TOLERANCIA", "DENTRO_TOLERANCIA"]


class LineaDiferencia(BaseModel):
    linea: int
    cod_articulo: Optional[str] = Field(None, alias="codArticulo")
    nom_articulo: Optional[str] = Field(None, alias="nomArticulo")
    cod_barra: Optional[str] = Field(None, alias="codBarra")
    codigo_lote: Optional[str] = Field(None, alias="codigoLote")
    nom_categoria: Optional[str] = Field(None, alias="nomCategoria")
    nom_subcategoria: Optional[str] = Field(None, alias="nomSubcategoria")
    cant_teorica: int = Field(alias="cantTeorica")
    mov_posteriores: int = Field(alias="movPosteriores")
    esperada: int
    cant_contada: Optional[int] = Field(None, alias="cantContada")
    cant_reconteo: Optional[int] = Field(None, alias="cantReconteo")
    diferencia: Optional[int] = None
    costo_unitario: Decimal = Field(alias="costoUnitario")
    valor_diferencia: Optional[Decimal] = Field(None, alias="valorDiferencia")
    estado: EstadoLinea
    obs_conteo: Optional[str] = Field(None, alias="obsConteo")
    editable_reconteo: bool = Field(alias="editableReconteo")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class ResumenDiferencias(BaseModel):
    total_lineas: int = Field(alias="totalLineas")
    contadas: int
    sin_contar: int = Field(alias="sinContar")
    con_diferencia: int = Field(alias="conDiferencia")
    fuera_tolerancia: int = Field(alias="fueraTolerancia")
    sobrantes_unid: int = Field(alias="sobrantesUnid")
    sobrantes_valor: Decimal = Field(alias="sobrantesValor")
    faltantes_unid: int = Field(alias="faltantesUnid")
    faltantes_valor: Decimal = Field(alias="faltantesValor")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class PaginatedDiferenciasResponse(BaseModel):
    content: List[LineaDiferencia]
    totalElements: int
    totalPages: int
    number: int
    size: int
    resumen: ResumenDiferencias


class ResultadoAprobacion(BaseModel):
    estado_inventario: str = Field(alias="estadoInventario")
    lineas_ajustadas: int = Field(alias="lineasAjustadas")
    sobrantes_unid: int = Field(alias="sobrantesUnid")
    sobrantes_valor: Decimal = Field(alias="sobrantesValor")
    faltantes_unid: int = Field(alias="faltantesUnid")
    faltantes_valor: Decimal = Field(alias="faltantesValor")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class ReconteoRequest(BaseModel):
    id_trans: int = Field(alias="idTrans")
    linea: int
    # None borra el reconteo de la linea
    cant_reconteo: Optional[int] = Field(None, alias="cantReconteo", ge=0)

    model_config = ConfigDict(populate_by_name=True)


class ResultadoCargaConteo(BaseModel):
    status: Literal["success", "error"]
    message: str
    errores: List[ErrorFilaConteo] = Field(default=[])
    nro_equipo: Optional[int] = Field(None, alias="nroEquipo")
    lineas_contadas: int = Field(0, alias="lineasContadas")
    lineas_vacias: int = Field(0, alias="lineasVacias")
    estado_inventario: Optional[str] = Field(None, alias="estadoInventario")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)
