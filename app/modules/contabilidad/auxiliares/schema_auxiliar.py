from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import Optional, List, Literal
from datetime import datetime
from app.modules.contabilidad.common import LogEntry


class AuxiliarContableBase(BaseModel):
    id: Optional[int] = Field(None, alias="id")
    id_emp: Optional[int] = Field(None, alias="idEmp")
    codigo: str = Field(alias="codigo", min_length=1, max_length=15)
    nombre: str = Field(alias="nombre", min_length=1, max_length=100)
    tipo: Literal['DISPONIBLE', 'DEUDORES', 'ACREEDORES', 'IMPUESTOS', 'BIENES', 'IMPUTACION'] = Field(alias="tipo")
    analiza_titular: bool = Field(False, alias="analizaTitular")
    tipo_titular: Optional[Literal['CLIENTE', 'PROVEEDOR', 'EMPLEADO', 'CUALQUIERA']] = Field(None, alias="tipoTitular")
    analiza_documento: bool = Field(False, alias="analizaDocumento")
    analiza_vencimiento: bool = Field(False, alias="analizaVencimiento")
    signo: Literal[1, -1] = Field(1, alias="signo")
    es_disponible: bool = Field(False, alias="esDisponible")
    es_conciliable: bool = Field(False, alias="esConciliable")
    exige_centro_costo: bool = Field(False, alias="exigeCentroCosto")
    exige_negocio: bool = Field(False, alias="exigeNegocio")
    activo: bool = Field(True, alias="activo")
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")
    logs: List[LogEntry] = Field(default_factory=list)

    @field_validator("logs", mode="before")
    @classmethod
    def _logs_nulo(cls, v):
        return v or []

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class AuxiliarContableCreate(AuxiliarContableBase):
    pass


class AuxiliarContableItem(BaseModel):
    id: int = Field(alias="id")
    codigo: Optional[str] = Field(None, alias="codigo")
    nombre: Optional[str] = Field(None, alias="nombre")
    tipo: Optional[Literal['DISPONIBLE', 'DEUDORES', 'ACREEDORES', 'IMPUESTOS', 'BIENES', 'IMPUTACION']] = Field(None, alias="tipo")
    tipo_titular: Optional[Literal['CLIENTE', 'PROVEEDOR', 'EMPLEADO', 'CUALQUIERA']] = Field(None, alias="tipoTitular")
    signo: Optional[Literal[1, -1]] = Field(None, alias="signo")
    analiza_documento: Optional[bool] = Field(None, alias="analizaDocumento")
    activo: bool = Field(alias="activo")
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class PaginatedAuxiliarContableResponse(BaseModel):
    content: List[AuxiliarContableItem]
    totalElements: int
    totalPages: int
    number: int
    size: int


class AuxiliarContableCombo(BaseModel):
    id: int = Field(alias="id")
    codigo: str = Field(alias="codigo")
    nombre: str = Field(alias="nombre")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)
