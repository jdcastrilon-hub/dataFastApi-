from decimal import Decimal
from pydantic import BaseModel, ConfigDict, Field
from typing import List, Optional
from datetime import date, datetime


class LogEntry(BaseModel):
    operacion: str
    usuario_mod: str
    fecha_mod: str


# --- Objetos simples de solo lectura (joins ya resueltos por el repository,
# se ignoran al guardar) ---
class PeriodicidadSimple(BaseModel):
    nombre: str
    dias: int
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class FormulaPrestamoSimple(BaseModel):
    codigo: str
    nombre: str
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class MonedaSimple(BaseModel):
    codigo: str
    nombre: str
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class CajaSimple(BaseModel):
    nom_caja: str = Field(alias="nomCaja")
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class BancoSimple(BaseModel):
    nom_banco: str = Field(alias="nomBanco")
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class MedioPagoSimple(BaseModel):
    tipo: str
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class CobradorSimple(BaseModel):
    nom_usuario: str = Field(alias="nombreCompleto")
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


# --- Cuotas (td_prestamos) ---
class CuotaPrestamoResponse(BaseModel):
    linea: int
    num_cuota: int = Field(alias="numCuota")
    valor_cuota: Decimal = Field(alias="valorCuota")
    fec_venc: date = Field(alias="fecVenc")
    saldo_cuota: Decimal = Field(alias="saldoCuota")
    id_estado: str = Field(alias="idEstado")
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


# --- Cabecera (t_prestamos) ---
# Fase 1 (2026-09-17): solo originar/consultar. Un contrato ya desembolsado
# no se edita directamente (retanqueo/ajuste de cuotas, fase 2), asi que no
# hay un endpoint de edicion todavia - PrestamoCreate solo se usa para crear.
class PrestamoCreate(BaseModel):
    id_cliente: int = Field(alias="idCliente")
    fec_desembolso: date = Field(alias="fecDesembolso")
    capital: Decimal = Field(alias="capital")
    num_cuotas: int = Field(alias="numCuotas", gt=0, le=99)
    tasa_pct: Decimal = Field(alias="tasaPct", ge=0)
    # id_caja solo se usa si el medio de pago elegido no trae banco (Efectivo);
    # id_banco NUNCA se recibe del cliente - se deriva siempre de
    # id_mediopago.id_banco en el repository (ver _resolver_caja_banco).
    id_caja: Optional[int] = Field(None, alias="idCaja")
    id_mediopago: int = Field(alias="idMediopago")
    id_periodicidad: int = Field(alias="idPeriodicidad")
    id_formula: int = Field(alias="idFormula")
    id_cobrador: Optional[int] = Field(None, alias="idCobrador")
    id_moneda: Optional[int] = Field(None, alias="idMoneda")
    observacion: Optional[str] = Field(None, alias="observacion", max_length=250)
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")
    logs: List[LogEntry] = Field(default=[])

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class PrestamoResponse(BaseModel):
    id_trans: int = Field(alias="idTrans")
    id_cliente: int = Field(alias="idCliente")
    cliente_nombre: Optional[str] = Field(None, alias="clienteNombre")
    documento: str
    nro_docum: int = Field(alias="nroDocum")
    fec_desembolso: date = Field(alias="fecDesembolso")
    fec_fin: date = Field(alias="fecFin")
    capital: Decimal
    num_cuotas: int = Field(alias="numCuotas")
    tasa_pct: Decimal = Field(alias="tasaPct")
    valor_cuota: Decimal = Field(alias="valorCuota")
    id_caja: Optional[int] = Field(None, alias="idCaja")
    caja: Optional[CajaSimple] = None
    id_banco: Optional[int] = Field(None, alias="idBanco")
    banco: Optional[BancoSimple] = None
    id_mediopago: int = Field(alias="idMediopago")
    mediopago: Optional[MedioPagoSimple] = None
    id_periodicidad: int = Field(alias="idPeriodicidad")
    periodicidad: Optional[PeriodicidadSimple] = None
    id_formula: int = Field(alias="idFormula")
    formula: Optional[FormulaPrestamoSimple] = None
    id_cobrador: Optional[int] = Field(None, alias="idCobrador")
    cobrador: Optional[CobradorSimple] = None
    id_moneda: Optional[int] = Field(None, alias="idMoneda")
    moneda: Optional[MonedaSimple] = None
    id_estado: str = Field(alias="idEstado")
    observacion: Optional[str] = None
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")
    logs: List[LogEntry] = Field(default=[])
    cuotas: List[CuotaPrestamoResponse] = Field(default=[])

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


# --- Paginacion ---
class PrestamoPaginacion(BaseModel):
    id_trans: int = Field(alias="idTrans")
    id_cliente: int = Field(alias="idCliente")
    cliente_nombre: Optional[str] = Field(None, alias="clienteNombre")
    nro_docum: int = Field(alias="nroDocum")
    fec_desembolso: date = Field(alias="fecDesembolso")
    capital: Decimal
    valor_cuota: Decimal = Field(alias="valorCuota")
    id_estado: str = Field(alias="idEstado")
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class PaginatedPrestamoResponse(BaseModel):
    content: List[PrestamoPaginacion]
    totalElements: int
    totalPages: int
    number: int
    size: int
