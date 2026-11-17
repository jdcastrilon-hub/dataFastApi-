from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import Optional, List, Literal
from datetime import datetime
from app.modules.contabilidad.common import LogEntry


class CentroCostoBase(BaseModel):
    id: Optional[int] = Field(None, alias="id")
    id_emp: Optional[int] = Field(None, alias="idEmp")
    codigo: str = Field(alias="codigo", min_length=1, max_length=15)
    nombre: str = Field(alias="nombre", min_length=1, max_length=100)
    id_padre: Optional[int] = Field(None, alias="idPadre")
    imputable: Optional[bool] = Field(None, alias="imputable")
    id_sucursal: Optional[int] = Field(None, alias="idSucursal")
    activo: bool = Field(True, alias="activo")
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")
    logs: List[LogEntry] = Field(default_factory=list)

    @field_validator("logs", mode="before")
    @classmethod
    def _logs_nulo(cls, v):
        return v or []

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class CentroCostoCreate(CentroCostoBase):
    pass


class CentroCostoItem(BaseModel):
    id: int = Field(alias="id")
    codigo: Optional[str] = Field(None, alias="codigo")
    nombre: Optional[str] = Field(None, alias="nombre")
    imputable: Optional[bool] = Field(None, alias="imputable")
    nivel: int = Field(1, alias="nivel")
    activo: bool = Field(alias="activo")
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class PaginatedCentroCostoResponse(BaseModel):
    content: List[CentroCostoItem]
    totalElements: int
    totalPages: int
    number: int
    size: int


class CentroCostoCombo(BaseModel):
    id: int = Field(alias="id")
    codigo: str = Field(alias="codigo")
    nombre: str = Field(alias="nombre")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)
