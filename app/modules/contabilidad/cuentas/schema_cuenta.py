from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import Optional, List, Literal
from datetime import datetime
from app.modules.contabilidad.common import LogEntry


class CuentaContableBase(BaseModel):
    id: Optional[int] = Field(None, alias="id")
    id_emp: Optional[int] = Field(None, alias="idEmp")
    codigo: str = Field(alias="codigo", min_length=1, max_length=20)
    nombre: str = Field(alias="nombre", min_length=1, max_length=150)
    id_padre: Optional[int] = Field(None, alias="idPadre")
    tipo: Literal['ACTIVO', 'INVENTARIO', 'ACTIVO_FIJO', 'PASIVO', 'PATRIMONIO', 'INGRESO', 'GASTO', 'COSTO', 'ORDEN', 'NOCONTABLE'] = Field(alias="tipo")
    naturaleza: Literal['D', 'C'] = Field(alias="naturaleza")
    imputable: bool = Field(False, alias="imputable")
    id_auxiliar: Optional[int] = Field(None, alias="idAuxiliar")
    exige_centro_costo: Optional[bool] = Field(None, alias="exigeCentroCosto")
    exige_negocio: Optional[bool] = Field(None, alias="exigeNegocio")
    id_rubro: Optional[int] = Field(None, alias="idRubro")
    cod_niif: Optional[str] = Field(None, alias="codNiif", max_length=20)
    activo: bool = Field(True, alias="activo")
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")
    logs: List[LogEntry] = Field(default_factory=list)

    @field_validator("logs", mode="before")
    @classmethod
    def _logs_nulo(cls, v):
        return v or []

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class CuentaContableCreate(CuentaContableBase):
    pass


class CuentaContableItem(BaseModel):
    id: int = Field(alias="id")
    codigo: Optional[str] = Field(None, alias="codigo")
    nombre: Optional[str] = Field(None, alias="nombre")
    tipo: Optional[Literal['ACTIVO', 'INVENTARIO', 'ACTIVO_FIJO', 'PASIVO', 'PATRIMONIO', 'INGRESO', 'GASTO', 'COSTO', 'ORDEN', 'NOCONTABLE']] = Field(None, alias="tipo")
    naturaleza: Optional[Literal['D', 'C']] = Field(None, alias="naturaleza")
    imputable: Optional[bool] = Field(None, alias="imputable")
    cod_auxiliar: Optional[str] = Field(None, alias="codAuxiliar")
    nivel: int = Field(1, alias="nivel")
    activo: bool = Field(alias="activo")
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class PaginatedCuentaContableResponse(BaseModel):
    content: List[CuentaContableItem]
    totalElements: int
    totalPages: int
    number: int
    size: int


class CuentaContableCombo(BaseModel):
    """Una fila del selector de cuentas (autocompletar y ventana de arbol). Trae el contexto que necesita
    el selector para filtrar por proposito y mostrar el detalle sin otra consulta."""
    id: int = Field(alias="id")
    codigo: str = Field(alias="codigo")
    nombre: str = Field(alias="nombre")
    tipo: str = Field(alias="tipo")
    naturaleza: str = Field(alias="naturaleza")
    imputable: bool = Field(alias="imputable")
    nivel: int = Field(1, alias="nivel")
    id_padre: Optional[int] = Field(None, alias="idPadre")
    cod_auxiliar: Optional[str] = Field(None, alias="codAuxiliar")
    nom_auxiliar: Optional[str] = Field(None, alias="nomAuxiliar")
    tipo_auxiliar: Optional[str] = Field(None, alias="tipoAuxiliar")
    es_disponible: bool = Field(False, alias="esDisponible")
    es_conciliable: bool = Field(False, alias="esConciliable")
    nom_rubro: Optional[str] = Field(None, alias="nomRubro")
    # Lo que la cuenta EXIGE en un asiento, ya resuelto (la grilla del comprobante no hace mas llamadas):
    # centro de costo y negocio = interruptor de la empresa Y (cuenta, o el auxiliar si la cuenta hereda)
    exige_tercero: bool = Field(False, alias="exigeTercero")
    tipo_titular: Optional[str] = Field(None, alias="tipoTitular")
    exige_documento: bool = Field(False, alias="exigeDocumento")
    exige_vencimiento: bool = Field(False, alias="exigeVencimiento")
    requiere_centro_costo: bool = Field(False, alias="exigeCentroCosto")
    requiere_negocio: bool = Field(False, alias="exigeNegocio")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)
