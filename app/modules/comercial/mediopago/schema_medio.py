from pydantic import BaseModel, ConfigDict, Field
from typing import List, Optional, Any
from datetime import datetime

#Esquema para leer la varaiable Logs
class LogEntry(BaseModel):
    operacion: str
    usuario_mod: str
    fecha_mod: str

# Solo aplica para lectura (join hacia m_banco) - se ignora al guardar, lo que
# manda el formulario es id_banco.
class BancoSimple(BaseModel):
    nom_banco: str = Field(alias="nomBanco", max_length=100)

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

class MedioPagoBase(BaseModel):
    id: Optional[int] = Field(None, alias="id")
    id_emp: int = Field(alias="idEmp")
    tipo: str = Field(alias="tipo", max_length=20)
    orden: Optional[int] = Field(None, alias="orden")
    # Nullable: solo los medios de pago que liquidan en una cuenta bancaria fija
    # (Transferencia, Tarjeta) llevan banco. Efectivo queda en None porque el
    # destino del dinero ya se resuelve por la caja de la venta.
    id_banco: Optional[int] = Field(None, alias="idBanco")
    banco: Optional[BancoSimple] = None
    cod_dian: Optional[str] = Field(None, alias="codDian", max_length=10)
    id_cuenta: Optional[int] = Field(None, alias="idCuenta")
    fecha_mod: Optional[datetime] = Field(alias="fechaMod", default=None)
    # Optional porque hay filas preexistentes en m_mediopagos con logs=NULL (creadas
    # antes de que este CRUD existiera) - una lista requerida rompe el GET /search
    # de esas filas con un error de validacion.
    logs: Optional[List[LogEntry]] = Field(default=None, alias="logs")

    model_config = ConfigDict(
    from_attributes=True,
    populate_by_name=True)

class MedioPagoCreate(MedioPagoBase):
    pass

# Esquema para combos en la pagina Web (usado por el combo embebido en sucursal, sin filtrar)
class MedioPagoCombo(BaseModel):
    id: int = Field(alias="id")
    tipo: str = Field(alias="tipo", max_length=20)
    # idBanco/banco: si vienen llenos, el consumidor (ej. formulario de
    # Prestamos) resuelve "de que banco sale/entra el dinero" directo del
    # medio de pago elegido, sin pedirlo aparte - ver id_banco en
    # model_medio.py sobre por que solo los medios tipo Transferencia/Tarjeta
    # lo llevan.
    id_banco: Optional[int] = Field(None, alias="idBanco")
    banco: Optional[BancoSimple] = None

    model_config = ConfigDict(
    from_attributes=True,
    populate_by_name=True)

class MedioPagoPaginacion(BaseModel):
    id: int
    tipo: str = Field(alias="tipo", max_length=20)
    orden: Optional[int] = Field(None, alias="orden")
    banco: Optional[BancoSimple] = None
    cod_dian: Optional[str] = Field(None, alias="codDian", max_length=10)
    fecha_mod: Optional[datetime] = Field(alias="fechaMod", default=None)

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )

# Esquema para paginacion
class PaginatedMedioPagoResponse(BaseModel):
    content: List[MedioPagoPaginacion]
    totalElements: int
    totalPages: int
    number: int
    size: int
