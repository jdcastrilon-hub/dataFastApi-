from datetime import datetime
from decimal import Decimal
from typing import List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class LogEntry(BaseModel):
    operacion: str
    usuario_mod: str
    fecha_mod: str


# --- Alta (paso 1 + paso 2 en una sola llamada) ---
class ContadorBase(BaseModel):
    nombre: str = Field(alias="nombre", max_length=80)
    nro_equipo: int = Field(alias="nroEquipo", ge=1)
    es_responsable: bool = Field(False, alias="esResponsable")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    @field_validator("nombre")
    @classmethod
    def _nombre_no_vacio(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("El nombre del contador no puede estar vacío.")
        return v


class AsignacionBase(BaseModel):
    id_subcategoria: int = Field(alias="idSubcategoria")
    nro_equipo: int = Field(alias="nroEquipo", ge=1)

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class InventarioFisicoCreate(BaseModel):
    id_bodega: int = Field(alias="idBodega")
    tipo_alcance: Literal["BODEGA", "CATEGORIA", "SUBCATEGORIA"] = Field(alias="tipoAlcance")
    ids_categorias: List[int] = Field(default=[], alias="idsCategorias")
    ids_subcategorias: List[int] = Field(default=[], alias="idsSubcategorias")
    id_negocio: Optional[int] = Field(None, alias="idNegocio")
    incluir_sin_existencias: bool = Field(False, alias="incluirSinExistencias")
    observacion: Optional[str] = Field(None, alias="observacion", max_length=250)
    contadores: List[ContadorBase] = Field(default=[])
    asignaciones: List[AsignacionBase] = Field(default=[])

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    @model_validator(mode="after")
    def _validar_equipos(self):
        if not self.contadores:
            raise ValueError("Agrega al menos un contador.")

        nombres = [c.nombre.lower() for c in self.contadores]
        if len(set(nombres)) != len(nombres):
            raise ValueError("Hay nombres de contadores repetidos.")

        equipos = {c.nro_equipo for c in self.contadores}
        for equipo in sorted(equipos):
            responsables = [c for c in self.contadores if c.nro_equipo == equipo and c.es_responsable]
            if len(responsables) != 1:
                raise ValueError(f"El equipo {equipo} debe tener exactamente un responsable del Excel.")

        subcategorias = [a.id_subcategoria for a in self.asignaciones]
        if len(set(subcategorias)) != len(subcategorias):
            raise ValueError("Una subcategoría no puede asignarse a más de un equipo.")
        if any(a.nro_equipo not in equipos for a in self.asignaciones):
            raise ValueError("Hay subcategorías asignadas a un equipo que no existe.")
        return self


class InventarioIniciado(BaseModel):
    id_trans: int = Field(alias="idTrans")
    nro_docum: int = Field(alias="nroDocum")
    total_lineas: int = Field(alias="totalLineas")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


# --- Resumen del alcance (alimenta el paso 1 y la matriz del paso 2) ---
class SubcategoriaResumen(BaseModel):
    id_subcategoria: int = Field(alias="idSubcategoria")
    nom_subcategoria: Optional[str] = Field(None, alias="nomSubcategoria")
    id_categoria: int = Field(alias="idCategoria")
    nom_categoria: Optional[str] = Field(None, alias="nomCategoria")
    articulos: int = Field(alias="articulos")
    lineas: int = Field(alias="lineas")
    # Solo se llena al consultar un inventario ya iniciado.
    nro_equipo: Optional[int] = Field(None, alias="nroEquipo")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class ResumenAlcance(BaseModel):
    total_subcategorias: int = Field(alias="totalSubcategorias")
    total_articulos: int = Field(alias="totalArticulos")
    total_lineas: int = Field(alias="totalLineas")
    subcategorias: List[SubcategoriaResumen] = Field(default=[])

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


# --- Consulta de un inventario iniciado ---
class InventarioFisicoResponse(BaseModel):
    id_trans: int = Field(alias="idTrans")
    nro_docum: int = Field(alias="nroDocum")
    id_bodega: int = Field(alias="idBodega")
    nom_bodega: Optional[str] = Field(None, alias="nomBodega")
    id_estado: int = Field(alias="idEstado")
    nom_estado: Optional[str] = Field(None, alias="nomEstado")
    fecha_foto: datetime = Field(alias="fechaFoto")
    tipo_alcance: str = Field(alias="tipoAlcance")
    id_negocio: Optional[int] = Field(None, alias="idNegocio")
    incluir_sin_existencias: bool = Field(alias="incluirSinExistencias")
    estado_inventario: str = Field(alias="estadoInventario")
    conteo_ciego: bool = Field(alias="conteoCiego")
    tolerancia_pct: Optional[Decimal] = Field(None, alias="toleranciaPct")
    tolerancia_valor: Optional[Decimal] = Field(None, alias="toleranciaValor")
    observacion: Optional[str] = Field(None, alias="observacion")
    total_lineas: int = Field(alias="totalLineas")
    contadores: List[ContadorBase] = Field(default=[])
    subcategorias: List[SubcategoriaResumen] = Field(default=[])
    logs: List[LogEntry] = Field(default=[])

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    @field_validator("logs", mode="before")
    @classmethod
    def _logs_nulos(cls, v):
        return [] if v is None else v


# --- Lista (paginada) ---
class InventarioFisicoPaginacion(BaseModel):
    id_trans: int = Field(alias="idTrans")
    nro_docum: int = Field(alias="nroDocum")
    fecha_foto: datetime = Field(alias="fechaFoto")
    nom_bodega: Optional[str] = Field(None, alias="nomBodega")
    cod_estado: Optional[str] = Field(None, alias="codEstado")
    tipo_alcance: str = Field(alias="tipoAlcance")
    estado_inventario: str = Field(alias="estadoInventario")
    observacion: Optional[str] = Field(None, alias="observacion")
    total_lineas: int = Field(alias="totalLineas")
    total_equipos: int = Field(alias="totalEquipos")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class PaginatedInventarioFisicoResponse(BaseModel):
    content: List[InventarioFisicoPaginacion]
    totalElements: int
    totalPages: int
    number: int
    size: int
