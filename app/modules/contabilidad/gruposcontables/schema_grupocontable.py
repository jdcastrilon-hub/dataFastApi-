from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import Optional, List, Literal
from datetime import datetime
from app.modules.contabilidad.common import LogEntry


class GrupoContableBase(BaseModel):
    id: Optional[int] = Field(None, alias="id")
    id_emp: Optional[int] = Field(None, alias="idEmp")
    codigo: str = Field(alias="codigo", min_length=1, max_length=15)
    nombre: str = Field(alias="nombre", min_length=1, max_length=100)
    id_cuenta_inventario: Optional[int] = Field(None, alias="idCuentaInventario")
    id_cuenta_ingreso: Optional[int] = Field(None, alias="idCuentaIngreso")
    id_cuenta_costo: Optional[int] = Field(None, alias="idCuentaCosto")
    id_cuenta_devolucion_venta: Optional[int] = Field(None, alias="idCuentaDevolucionVenta")
    id_cuenta_gasto: Optional[int] = Field(None, alias="idCuentaGasto")
    activo: bool = Field(True, alias="activo")
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")
    logs: List[LogEntry] = Field(default_factory=list)

    @field_validator("logs", mode="before")
    @classmethod
    def _logs_nulo(cls, v):
        return v or []

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class GrupoContableCreate(GrupoContableBase):
    pass


class GrupoContableItem(BaseModel):
    id: int = Field(alias="id")
    codigo: Optional[str] = Field(None, alias="codigo")
    nombre: Optional[str] = Field(None, alias="nombre")
    activo: bool = Field(alias="activo")
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class PaginatedGrupoContableResponse(BaseModel):
    content: List[GrupoContableItem]
    totalElements: int
    totalPages: int
    number: int
    size: int


class GrupoContableCombo(BaseModel):
    id: int = Field(alias="id")
    codigo: str = Field(alias="codigo")
    nombre: str = Field(alias="nombre")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)
