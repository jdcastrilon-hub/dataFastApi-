from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from .schema_facturacionelectronica import EventoFE


class FilaMonitorFE(BaseModel):
    """Una factura electronica en la lista del monitor del administrador."""
    id_trans: int = Field(alias="idTrans")
    referencia: str
    estado: str
    codigo_error: Optional[str] = Field(None, alias="codigoError")
    intentos: int = 0
    agotada: bool = False                              # PENDIENTE sin intentos automaticos: solo se reenvia a mano
    mensaje: Optional[str] = None
    numero: Optional[str] = None                       # numero fiscal (prefijo + numero) si ya se valido
    proximo_en_seg: Optional[int] = Field(None, alias="proximoEnSeg")   # solo PENDIENTE: segundos hasta el proximo intento
    edad_min: int = Field(0, alias="edadMin")          # minutos desde que se creo
    creada_en: datetime = Field(alias="creadaEn")
    validada_en: Optional[datetime] = Field(None, alias="validadaEn")
    total: Optional[Decimal] = None
    vista: Optional[str] = None                        # VentaPOS | VentaDirect

    model_config = ConfigDict(populate_by_name=True)


class PaginaMonitorFE(BaseModel):
    total_elements: int = Field(alias="totalElements")
    total_pages: int = Field(alias="totalPages")
    number: int
    size: int
    detalles: List[FilaMonitorFE]

    model_config = ConfigDict(populate_by_name=True)


class WorkerFE(BaseModel):
    vivo: bool
    ultimo_ciclo_seg: Optional[int] = Field(None, alias="ultimoCicloSeg")   # None = nunca se ha ejecutado
    host: Optional[str] = None
    pid: Optional[int] = None
    procesadas: Optional[int] = None

    model_config = ConfigDict(populate_by_name=True)


class SaludFE(BaseModel):
    worker: WorkerFE
    conteos: Dict[str, int]                            # facturas por estado
    por_atender: int = Field(alias="porAtender")        # pendientes + con datos incompletos + rechazadas
    atrasadas: int                                      # sin validar con mas de 24 h
    mas_antigua_min: Optional[int] = Field(None, alias="masAntiguaMin")   # la mas vieja sin validar
    requiere_revision: int = Field(alias="requiereRevision")
    proveedor: Optional[str] = None
    ambiente: Optional[str] = None
    activa: bool = False
    credenciales_configuradas: bool = Field(False, alias="credencialesConfiguradas")

    model_config = ConfigDict(populate_by_name=True)


class DetalleFE(BaseModel):
    """Todo lo de una factura electronica para auditarla: estado, datos fiscales, lo enviado, lo recibido y su historia."""
    id_trans: int = Field(alias="idTrans")
    referencia: str
    estado: str
    codigo_error: Optional[str] = Field(None, alias="codigoError")
    mensaje: Optional[str] = None
    intentos: int = 0
    max_intentos: int = Field(10, alias="maxIntentos")  # tope de intentos automaticos
    agotada: bool = False
    proveedor: Optional[str] = None
    numero: Optional[str] = None
    cufe: Optional[str] = None
    qr_url: Optional[str] = Field(None, alias="qrUrl")
    public_url: Optional[str] = Field(None, alias="publicUrl")
    total_nekoor: Optional[Decimal] = Field(None, alias="totalNekoor")
    total_proveedor: Optional[Decimal] = Field(None, alias="totalProveedor")
    diferencia_total: Optional[Decimal] = Field(None, alias="diferenciaTotal")
    resolucion: Optional[str] = None                   # texto: numero, vigencia y rango con los que se valido
    creada_en: datetime = Field(alias="creadaEn")
    validada_en: Optional[datetime] = Field(None, alias="validadaEn")
    payload: Optional[Any] = None                      # lo que se envio
    respuesta: Optional[Any] = None                    # lo que respondio el proveedor
    errores_dian: Optional[Any] = Field(None, alias="erroresDian")      # avisos de la DIAN (no implican rechazo)
    eventos: List[EventoFE] = []

    model_config = ConfigDict(populate_by_name=True)


class RangoConexion(BaseModel):
    id_externo: str = Field(alias="idExterno")
    prefijo: Optional[str] = None
    desde: Optional[int] = None
    hasta: Optional[int] = None
    actual: Optional[int] = None
    resolucion: Optional[str] = None
    vigente_hasta: Optional[str] = Field(None, alias="vigenteHasta")
    vencido: bool = False

    model_config = ConfigDict(populate_by_name=True)


class ResultadoConexionFE(BaseModel):
    """Resultado de «Probar conexion»: si las credenciales autentican, los rangos y la cuota del paquete de documentos."""
    autenticado: bool
    detalle: Optional[str] = None
    rangos: List[RangoConexion] = []
    suscripciones: Optional[Any] = None                # tal como las entrega el proveedor (documentos disponibles, consumidos...)

    model_config = ConfigDict(populate_by_name=True)
