from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import Optional, List, Literal
from datetime import datetime
from app.modules.contabilidad.common import LogEntry


class RubroBase(BaseModel):
    id: Optional[int] = Field(None, alias="id")
    id_emp: Optional[int] = Field(None, alias="idEmp")
    codigo: str = Field(alias="codigo", min_length=1, max_length=15)
    nombre: str = Field(alias="nombre", min_length=1, max_length=100)
    id_padre: Optional[int] = Field(None, alias="idPadre")
    estado: Literal['BALANCE', 'RESULTADOS'] = Field(alias="estado")
    orden: int = Field(0, alias="orden")
    signo_presentacion: Literal[1, -1] = Field(1, alias="signoPresentacion")
    activo: bool = Field(True, alias="activo")
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")
    logs: List[LogEntry] = Field(default_factory=list)

    @field_validator("logs", mode="before")
    @classmethod
    def _logs_nulo(cls, v):
        return v or []

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class RubroCreate(RubroBase):
    pass


class RubroItem(BaseModel):
    id: int = Field(alias="id")
    codigo: Optional[str] = Field(None, alias="codigo")
    nombre: Optional[str] = Field(None, alias="nombre")
    estado: Optional[Literal['BALANCE', 'RESULTADOS']] = Field(None, alias="estado")
    orden: Optional[int] = Field(None, alias="orden")
    activo: bool = Field(alias="activo")
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class PaginatedRubroResponse(BaseModel):
    content: List[RubroItem]
    totalElements: int
    totalPages: int
    number: int
    size: int


class RubroCombo(BaseModel):
    id: int = Field(alias="id")
    codigo: str = Field(alias="codigo")
    nombre: str = Field(alias="nombre")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)
