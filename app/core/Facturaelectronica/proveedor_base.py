"""Contrato que cumple cualquier proveedor de facturacion electronica.

Un adaptador (`proveedor_factus`, `proveedor_falso`, mañana otro) traduce el documento canonico de Nekoor
a la API de su proveedor y devuelve resultados normalizados. NO decide que hacer ante un error (reintentar,
marcar rechazada...): solo lo clasifica con las excepciones de abajo; esa politica es del orquestador.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from .documento_electronico import DocumentoElectronico


# ---------------------------------------------------------------------------------- errores
class ErrorProveedor(Exception):
    """Base. `incierto=True` significa que el proveedor pudo haber recibido y procesado la peticion
    aunque no tengamos su respuesta (timeout al emitir): hay que reconciliar con `consultar_por_referencia`
    antes de dar la factura por no enviada."""
    codigo = "ERROR_PROVEEDOR"

    def __init__(self, detalle: str, estado_http: Optional[int] = None, cuerpo: Any = None, incierto: bool = False):
        super().__init__(detalle)
        self.detalle = detalle
        self.estado_http = estado_http
        self.cuerpo = cuerpo
        self.incierto = incierto


class ErrorTransitorio(ErrorProveedor):
    """Red caida, timeout, 429, 5xx: se reintenta mas tarde (`reintentar_en_seg` si el proveedor lo indico)."""
    codigo = "TRANSITORIO"

    def __init__(self, detalle: str, estado_http: Optional[int] = None, cuerpo: Any = None,
                 incierto: bool = False, reintentar_en_seg: Optional[int] = None):
        super().__init__(detalle, estado_http, cuerpo, incierto)
        self.reintentar_en_seg = reintentar_en_seg


class ErrorCredenciales(ErrorProveedor):
    """Credenciales invalidas o sin acceso: no se arregla reintentando, hay que corregir la configuracion."""
    codigo = "CREDENCIALES"


class ErrorPaquete(ErrorProveedor):
    """Sin paquete de documentos disponible (el proveedor exige pago): hay que comprar uno nuevo."""
    codigo = "PAQUETE_AGOTADO"


class ErrorDatos(ErrorProveedor):
    """El proveedor rechazo el contenido (validacion): hay que corregir los datos de la factura."""
    codigo = "DATOS"


class ErrorConflicto(ErrorProveedor):
    """El proveedor ya tiene una factura con esa referencia pendiente de enviar a la DIAN."""
    codigo = "CONFLICTO"


# ------------------------------------------------------------------------------- resultados
@dataclass(frozen=True)
class ConexionProveedor:
    """Todo lo que el adaptador necesita para hablar con el proveedor en nombre de una empresa."""
    clave_cuenta: str                      # identifica la cuenta (para la cache de token), p. ej. "emp-1-SANDBOX"
    url_base: str
    credenciales: Dict[str, str] = field(repr=False)   # client_id, client_secret, usuario, password (nunca se imprimen)
    timeout_conexion: float = 5.0
    timeout_lectura: float = 30.0


@dataclass
class ResultadoEmision:
    """Resultado normalizado de emitir una factura."""
    validada: bool                         # el proveedor/DIAN la valido
    referencia: str
    prefijo: Optional[str] = None
    numero: Optional[int] = None
    numero_texto: Optional[str] = None     # tal como lo entrega el proveedor (prefijo + numero)
    cufe: Optional[str] = None
    qr_url: Optional[str] = None
    public_url: Optional[str] = None
    validada_en: Optional[datetime] = None
    errores: Dict[str, Any] = field(default_factory=dict)   # advertencias/notificaciones DIAN (no implican rechazo)
    total: Optional[Decimal] = None        # total calculado por el proveedor
    # Resolucion de numeracion con la que se valido (se imprime en la representacion grafica)
    resolucion_numero: Optional[str] = None
    resolucion_fecha: Optional[date] = None
    resolucion_vigencia_hasta: Optional[date] = None
    rango_desde: Optional[int] = None
    rango_hasta: Optional[int] = None
    payload: Dict[str, Any] = field(default_factory=dict, repr=False)      # lo enviado
    respuesta: Dict[str, Any] = field(default_factory=dict, repr=False)    # lo recibido


@dataclass
class RangoProveedor:
    id_externo: str
    documento: str
    prefijo: Optional[str]
    desde: Optional[int]
    hasta: Optional[int]
    actual: Optional[int]                  # siguiente numero a usar
    resolucion: Optional[str]
    vigente_hasta: Optional[date]
    vencido: bool
    activo: bool
    vigente_desde: Optional[date] = None   # fecha de la resolucion (inicio de la vigencia)


@dataclass
class EstadoCuenta:
    """Lo que devuelve probar la conexion: si autentica, el rango y la cuota del paquete."""
    autenticado: bool
    rangos: List[RangoProveedor] = field(default_factory=list)
    suscripciones: Any = None              # tal como la entrega el proveedor
    detalle: Optional[str] = None


# ------------------------------------------------------------------------------- contrato
class ProveedorFE(ABC):
    codigo: str = ""
    # Capacidades: describen lo que sabe hacer el adaptador (no estan en la BD, ver capacidades.py)
    asigna_numero_fiscal: bool = False     # el proveedor asigna serie y numero al validar

    def a_json(self, documento: DocumentoElectronico) -> Dict[str, Any]:
        """El cuerpo que se enviaria al proveedor, para guardarlo como auditoria aunque el envio falle."""
        return {}

    @abstractmethod
    def emitir(self, cx: ConexionProveedor, documento: DocumentoElectronico,
               timeout_lectura: Optional[float] = None) -> ResultadoEmision:
        """Envia la factura. Si el proveedor ya la tenia validada con esa referencia, devuelve la existente."""

    @abstractmethod
    def consultar_por_referencia(self, cx: ConexionProveedor, referencia: str) -> Optional[ResultadoEmision]:
        """La factura del proveedor con esa referencia (validada o no), o None si no existe."""

    @abstractmethod
    def eliminar_no_validada(self, cx: ConexionProveedor, referencia: str) -> bool:
        """Elimina una factura que el proveedor tiene SIN validar. True si la elimino."""

    @abstractmethod
    def listar_rangos(self, cx: ConexionProveedor) -> List[RangoProveedor]:
        """Rangos de numeracion activos de facturas en el proveedor."""

    @abstractmethod
    def probar_conexion(self, cx: ConexionProveedor) -> EstadoCuenta:
        """Autentica y consulta rangos y cuota; no emite nada."""
