from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import Optional, List, Literal
from datetime import datetime
from app.modules.contabilidad.common import LogEntry


class TipoComprobanteBase(BaseModel):
    id: Optional[int] = Field(None, alias="id")
    id_emp: Optional[int] = Field(None, alias="idEmp")
    codigo: str = Field(alias="codigo", min_length=1, max_length=4)
    nombre: str = Field(alias="nombre", min_length=1, max_length=80)
    origen: Literal['SISTEMA', 'MANUAL'] = Field('MANUAL', alias="origen")
    documento_sistema: Optional[str] = Field(None, alias="documentoSistema", max_length=16)
    permite_manual: Optional[bool] = Field(None, alias="permiteManual")
    activo: bool = Field(True, alias="activo")
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")
    logs: List[LogEntry] = Field(default_factory=list)

    @field_validator("logs", mode="before")
    @classmethod
    def _logs_nulo(cls, v):
        return v or []

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class TipoComprobanteCreate(TipoComprobanteBase):
    pass


class TipoComprobanteItem(BaseModel):
    id: int = Field(alias="id")
    codigo: Optional[str] = Field(None, alias="codigo")
    nombre: Optional[str] = Field(None, alias="nombre")
    origen: Optional[Literal['SISTEMA', 'MANUAL']] = Field(None, alias="origen")
    permite_manual: Optional[bool] = Field(None, alias="permiteManual")
    activo: bool = Field(alias="activo")
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class PaginatedTipoComprobanteResponse(BaseModel):
    content: List[TipoComprobanteItem]
    totalElements: int
    totalPages: int
    number: int
    size: int


class TipoComprobanteCombo(BaseModel):
    id: int = Field(alias="id")
    codigo: str = Field(alias="codigo")
    nombre: str = Field(alias="nombre")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)
