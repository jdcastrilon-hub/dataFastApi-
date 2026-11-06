from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CLASES = ("Factura", "NotaCredito", "NotaDebito")


class LogEntry(BaseModel):
    operacion: str
    usuario_mod: str
    fecha_mod: str


class SucursalSimple(BaseModel):
    nom_sucursal: str = Field(alias="nomSucursal", max_length=80)

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class ResolucionBase(BaseModel):
    id: Optional[int] = Field(None, alias="idResolucion")
    # La empresa sale del token (el controller la pisa); se acepta pero no se confia.
    id_emp: Optional[int] = Field(None, alias="idEmp")
    id_sucursal: Optional[int] = Field(None, alias="idSucursal")
    clase_docum: str = Field(alias="clase", max_length=20)
    prefijo: str = Field(alias="prefijo", max_length=8)
    nro_resolucion: Optional[str] = Field(None, alias="nroResolucion", max_length=30)
    fecha_resolucion: Optional[date] = Field(None, alias="fechaResolucion")
    vigencia_desde: Optional[date] = Field(None, alias="vigenciaDesde")
    vigencia_hasta: Optional[date] = Field(None, alias="vigenciaHasta")
    rango_desde: Optional[int] = Field(None, alias="rangoDesde")
    rango_hasta: Optional[int] = Field(None, alias="rangoHasta")
    # Solo se lee al crear (con que numero arranca); despues solo avanza por uso.
    siguiente_numero: Optional[int] = Field(None, alias="siguienteNumero")
    # Enlace con el rango del proveedor de facturacion electronica; editable aunque la
    # resolucion ya se haya usado (no define la autorizacion).
    id_externo: Optional[str] = Field(None, alias="idExterno", max_length=50)
    activo: bool = Field(True, alias="activo")
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")
    logs: List[LogEntry] = Field(default=[])
    sucursal: Optional[SucursalSimple] = None  # Solo al leer (lista/edicion)

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    @field_validator("prefijo")
    @classmethod
    def _prefijo_limpio(cls, valor: str) -> str:
        valor = valor.strip()
        if not valor:
            raise ValueError("El prefijo es obligatorio.")
        return valor

    @field_validator("nro_resolucion", "id_externo", mode="before")
    @classmethod
    def _nro_resolucion_vacio_es_nulo(cls, valor):
        # Un campo de texto vacio del formulario no cuenta como dato informado.
        if isinstance(valor, str) and not valor.strip():
            return None
        return valor.strip() if isinstance(valor, str) else valor

    @field_validator("clase_docum")
    @classmethod
    def _clase_valida(cls, valor: str) -> str:
        if valor not in CLASES:
            raise ValueError(f"La clase debe ser una de: {', '.join(CLASES)}.")
        return valor

    @model_validator(mode="after")
    def _coherencia_legal(self):
        legales = [self.nro_resolucion, self.fecha_resolucion, self.vigencia_desde,
                   self.vigencia_hasta, self.rango_desde, self.rango_hasta]
        informados = [v for v in legales if v not in (None, "")]
        if self.clase_docum != "Factura":
            if informados:
                raise ValueError("Las notas no llevan resolución: solo prefijo y consecutivo.")
            return self
        if informados and len(informados) != len(legales):
            raise ValueError(
                "Si informa algún dato de la resolución debe informar todos: número, fecha, "
                "vigencia desde/hasta y rango desde/hasta.")
        if self.rango_desde is not None:
            if self.rango_desde < 1 or self.rango_hasta < self.rango_desde:
                raise ValueError("El rango autorizado no es válido.")
            if self.vigencia_hasta < self.vigencia_desde:
                raise ValueError("La vigencia hasta no puede ser anterior a la vigencia desde.")
        return self


class ResolucionCreate(ResolucionBase):
    pass


class ResolucionDetalle(ResolucionBase):
    """Lectura de una resolucion: ademas del consecutivo, cuanto queda y si ya se usó."""
    ultimo_numero: int = Field(0, alias="ultimoNumero")
    restantes: Optional[int] = None
    usada: bool = False


class ResolucionPaginacion(BaseModel):
    id: int = Field(alias="idResolucion")
    id_sucursal: Optional[int] = Field(None, alias="idSucursal")
    clase_docum: str = Field(alias="clase")
    prefijo: str
    nro_resolucion: Optional[str] = Field(None, alias="nroResolucion")
    vigencia_hasta: Optional[date] = Field(None, alias="vigenciaHasta")
    rango_desde: Optional[int] = Field(None, alias="rangoDesde")
    rango_hasta: Optional[int] = Field(None, alias="rangoHasta")
    siguiente_numero: int = Field(alias="siguienteNumero")
    restantes: Optional[int] = None
    id_externo: Optional[str] = Field(None, alias="idExterno")
    activo: bool
    sucursal: Optional[SucursalSimple] = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class PaginatedResolucionResponse(BaseModel):
    content: List[ResolucionPaginacion]
    totalElements: int
    totalPages: int
    number: int
    size: int


class ResolucionCombo(BaseModel):
    id: int = Field(alias="idResolucion")
    id_sucursal: Optional[int] = Field(None, alias="idSucursal")
    prefijo: str
    nro_resolucion: Optional[str] = Field(None, alias="nroResolucion")
    siguiente_numero: int = Field(alias="siguienteNumero")
    restantes: Optional[int] = None
    rango_hasta: Optional[int] = Field(None, alias="rangoHasta")
    vigencia_hasta: Optional[date] = Field(None, alias="vigenciaHasta")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class ResolucionPreview(BaseModel):
    """Siguiente numero tentativo (no consume) y si hoy se podria emitir con la resolucion."""
    id: int = Field(alias="idResolucion")
    prefijo: str
    siguiente_numero: int = Field(alias="siguienteNumero")
    restantes: Optional[int] = None
    disponible: bool
    motivo: Optional[str] = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)
