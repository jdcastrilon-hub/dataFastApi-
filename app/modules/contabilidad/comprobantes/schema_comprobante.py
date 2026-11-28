from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, List, Optional

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, field_validator

from app.modules.contabilidad.common import LogEntry

# Importe: se recibe y calcula como Decimal (dos decimales exactos) y viaja al frontend como NUMERO, no como texto
Dinero = Annotated[Decimal, PlainSerializer(lambda v: float(v), return_type=float, when_used="json")]


class LineaComprobante(BaseModel):
    """Una linea del asiento: una cuenta y su debito O credito (los nombres nom_* solo viajan en la respuesta)."""
    linea: Optional[int] = Field(None, alias="linea")
    id_cuenta: int = Field(alias="idCuenta")
    id_persona: Optional[int] = Field(None, alias="idPersona")
    id_centro_costo: Optional[int] = Field(None, alias="idCentroCosto")
    id_negocio: Optional[int] = Field(None, alias="idNegocio")
    documento: Optional[str] = Field(None, alias="documento", max_length=16)
    nro_docum: Optional[int] = Field(None, alias="nroDocum")
    serie_docum: Optional[str] = Field(None, alias="serieDocum", max_length=8)
    documento_ref: Optional[str] = Field(None, alias="documentoRef", max_length=16)
    nro_ref: Optional[int] = Field(None, alias="nroRef")
    serie_ref: Optional[str] = Field(None, alias="serieRef", max_length=8)
    fec_venc: Optional[date] = Field(None, alias="fecVenc")
    detalle: Optional[str] = Field(None, alias="detalle", max_length=250)
    debito: Dinero = Field(Decimal("0"), alias="debito", ge=0, max_digits=18, decimal_places=2)
    credito: Dinero = Field(Decimal("0"), alias="credito", ge=0, max_digits=18, decimal_places=2)
    # Solo respuesta: para que la pantalla muestre lo elegido sin otra consulta
    nom_persona: Optional[str] = Field(None, alias="nomPersona")
    cod_persona: Optional[str] = Field(None, alias="codPersona")

    @field_validator("documento", "serie_docum", "documento_ref", "serie_ref", "detalle", mode="before")
    @classmethod
    def _vacio_a_nulo(cls, v):
        # Un campo de texto vacio equivale a "sin valor" (la BD exige tipo y numero de documento completos)
        if isinstance(v, str) and not v.strip():
            return None
        return v.strip() if isinstance(v, str) else v

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class ComprobanteCreate(BaseModel):
    """Body de crear y editar. La empresa sale del token; el numero se asigna al guardar."""
    id_tipocomprobante: int = Field(alias="idTipocomprobante")
    fec_doc: date = Field(alias="fecDoc")
    referencia: str = Field(alias="referencia", min_length=1, max_length=250)
    detalles: List[LineaComprobante] = Field(alias="detalles")
    logs: List[LogEntry] = Field(default_factory=list)

    @field_validator("referencia")
    @classmethod
    def _referencia_con_texto(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("La referencia es obligatoria.")
        return v.strip()

    @field_validator("logs", mode="before")
    @classmethod
    def _logs_nulo(cls, v):
        return v or []

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class ReversaRef(BaseModel):
    """Referencia a otro comprobante (el que reverso a este, o el que este reversa)."""
    id_trans: int = Field(alias="idTrans")
    tipo_comprobante: str = Field(alias="tipoComprobante")
    nro_comprobante: int = Field(alias="nroComprobante")
    fec_doc: date = Field(alias="fecDoc")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class ComprobanteResponse(BaseModel):
    id_trans: int = Field(alias="idTrans")
    id_emp: int = Field(alias="idEmp")
    id_tipocomprobante: int = Field(alias="idTipocomprobante")
    tipo_comprobante: str = Field(alias="tipoComprobante")
    nro_comprobante: int = Field(alias="nroComprobante")
    fec_doc: date = Field(alias="fecDoc")
    referencia: str = Field(alias="referencia")
    total: Dinero = Field(alias="total")
    fecha_registro: Optional[datetime] = Field(None, alias="fechaRegistro")
    usuario_registro: Optional[str] = Field(None, alias="usuarioRegistro")
    usuario_mod: Optional[str] = Field(None, alias="usuarioMod")
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")
    periodo_cerrado: bool = Field(False, alias="periodoCerrado")
    reversado_por: Optional[ReversaRef] = Field(None, alias="reversadoPor")
    reversa_de: Optional[ReversaRef] = Field(None, alias="reversaDe")
    detalles: List[LineaComprobante] = Field(default_factory=list, alias="detalles")
    logs: List[LogEntry] = Field(default_factory=list)

    @field_validator("logs", mode="before")
    @classmethod
    def _logs_nulo(cls, v):
        return v or []

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class ComprobanteItem(BaseModel):
    """Una fila de la lista de comprobantes."""
    id_trans: int = Field(alias="idTrans")
    tipo_comprobante: str = Field(alias="tipoComprobante")
    nro_comprobante: int = Field(alias="nroComprobante")
    fec_doc: date = Field(alias="fecDoc")
    referencia: str = Field(alias="referencia")
    total: Dinero = Field(alias="total")
    usuario_mod: Optional[str] = Field(None, alias="usuarioMod")
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")
    periodo_cerrado: bool = Field(False, alias="periodoCerrado")
    # "MN 30": el comprobante que lo reverso / el que este reversa
    reversado_por: Optional[str] = Field(None, alias="reversadoPor")
    reversa_de: Optional[str] = Field(None, alias="reversaDe")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class PaginatedComprobanteResponse(BaseModel):
    content: List[ComprobanteItem]
    totalElements: int
    totalPages: int
    number: int
    size: int


class EliminarComprobante(BaseModel):
    motivo: str = Field(alias="motivo", min_length=1, max_length=250)

    @field_validator("motivo")
    @classmethod
    def _motivo_con_texto(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("El motivo es obligatorio.")
        return v.strip()

    model_config = ConfigDict(populate_by_name=True)


class TipoManualCombo(BaseModel):
    """Tipo de comprobante que permite asiento manual (para el selector del formulario)."""
    id: int = Field(alias="id")
    codigo: str = Field(alias="codigo")
    nombre: str = Field(alias="nombre")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class LineaImpresion(BaseModel):
    """Una linea del asiento con todo resuelto para imprimir (nombres en vez de ids)."""
    linea: int = Field(alias="linea")
    cod_cuenta: str = Field(alias="codCuenta")
    nom_cuenta: str = Field(alias="nomCuenta")
    cod_tercero: Optional[str] = Field(None, alias="codTercero")
    nom_tercero: Optional[str] = Field(None, alias="nomTercero")
    centro_costo: Optional[str] = Field(None, alias="centroCosto")
    negocio: Optional[str] = Field(None, alias="negocio")
    documento: Optional[str] = Field(None, alias="documento")
    nro_docum: Optional[int] = Field(None, alias="nroDocum")
    serie_docum: Optional[str] = Field(None, alias="serieDocum")
    fec_venc: Optional[date] = Field(None, alias="fecVenc")
    detalle: Optional[str] = Field(None, alias="detalle")
    debito: Dinero = Field(alias="debito")
    credito: Dinero = Field(alias="credito")

    model_config = ConfigDict(populate_by_name=True)


class ComprobanteImpresion(BaseModel):
    """Todo lo que necesita el reporte del comprobante, ya resuelto. Los datos de la empresa (razon social, NIT,
    logo) NO van aqui: salen de los datos de impresion de la empresa."""
    id_trans: int = Field(alias="idTrans")
    tipo_comprobante: str = Field(alias="tipoComprobante")
    nom_tipo: str = Field(alias="nomTipo")
    nro_comprobante: int = Field(alias="nroComprobante")
    fec_doc: date = Field(alias="fecDoc")
    id_periodo: int = Field(alias="idPeriodo")
    referencia: str = Field(alias="referencia")
    reversado_por: Optional[ReversaRef] = Field(None, alias="reversadoPor")
    reversa_de: Optional[ReversaRef] = Field(None, alias="reversaDe")
    usuario_registro: Optional[str] = Field(None, alias="usuarioRegistro")
    fecha_registro: Optional[datetime] = Field(None, alias="fechaRegistro")
    total_debito: Dinero = Field(alias="totalDebito")
    total_credito: Dinero = Field(alias="totalCredito")
    lineas: List[LineaImpresion] = Field(default_factory=list)

    model_config = ConfigDict(populate_by_name=True)
