from datetime import date, datetime
from decimal import Decimal
from typing import List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.modules.contabilidad.common import LogEntry


class ConfContableBase(BaseModel):
    id_emp: Optional[int] = Field(None, alias="idEmp")
    nivel_uso: Literal["BASICO", "INTERMEDIO", "COMPLETO"] = Field("BASICO", alias="nivelUso")
    usa_centro_costo: bool = Field(False, alias="usaCentroCosto")
    usa_negocio: bool = Field(False, alias="usaNegocio")
    usa_sucursal: bool = Field(False, alias="usaSucursal")
    fecha_inicio: Optional[date] = Field(None, alias="fechaInicio")
    cerrado_hasta: Optional[date] = Field(None, alias="cerradoHasta")
    id_cuenta_redondeo: Optional[int] = Field(None, alias="idCuentaRedondeo")
    tolerancia_redondeo: Decimal = Field(Decimal("0"), alias="toleranciaRedondeo", ge=0)
    id_cuenta_resultado: Optional[int] = Field(None, alias="idCuentaResultado")
    id_cuenta_utilidades: Optional[int] = Field(None, alias="idCuentaUtilidades")
    # Solo lectura: las ponen el servidor (la plantilla y la existencia de catalogos)
    plantilla_aplicada: Optional[str] = Field(None, alias="plantillaAplicada")
    tiene_catalogos: bool = Field(False, alias="tieneCatalogos")
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")
    logs: List[LogEntry] = Field(default_factory=list)

    @field_validator("logs", mode="before")
    @classmethod
    def _logs_nulo(cls, v):
        return v or []

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)
