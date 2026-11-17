from datetime import datetime
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


class LogEntry(BaseModel):
    operacion: str
    usuario_mod: str
    fecha_mod: str


class ConfStockBase(BaseModel):
    id_emp: Optional[int] = Field(None, alias="idEmp")

    # --- General ---
    maneja_lotes: bool = Field(False, alias="manejaLotes")
    # Solo lectura (lo calcula el GET, se ignora al guardar): true si la empresa ya tiene
    # articulos con maneja_lote y por lo tanto manejaLotes no se puede apagar.
    maneja_lotes_bloqueado: bool = Field(False, alias="manejaLotesBloqueado")
    id_estado_default: Optional[int] = Field(None, alias="idEstadoDefault")

    # --- Inventario fisico ---
    inv_conteo_ciego: bool = Field(True, alias="invConteoCiego")
    inv_tolerancia_pct: Optional[Decimal] = Field(None, alias="invToleranciaPct", ge=0, le=100)
    inv_tolerancia_valor: Optional[Decimal] = Field(None, alias="invToleranciaValor", ge=0)
    inv_id_motivo_sobrante: Optional[int] = Field(None, alias="invIdMotivoSobrante")
    inv_id_motivo_faltante: Optional[int] = Field(None, alias="invIdMotivoFaltante")

    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")
    logs: List[LogEntry] = Field(default=[])

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    # La fila sembrada por la migracion trae logs NULL.
    @field_validator("logs", mode="before")
    @classmethod
    def _logs_nulos(cls, v):
        return [] if v is None else v
