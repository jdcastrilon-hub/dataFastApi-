from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class LogEntry(BaseModel):
    operacion: str
    usuario_mod: str
    fecha_mod: str


class ProveedorFECombo(BaseModel):
    id: int = Field(alias="idProveedor")
    codigo: str
    nombre: str
    url_sandbox: str = Field(alias="urlSandbox")
    url_produccion: str = Field(alias="urlProduccion")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class RangoProveedorRespuesta(BaseModel):
    """Un rango de numeracion de factura del proveedor, para enlazarlo con una resolucion de Nekoor."""
    id_externo: str = Field(alias="idExterno")
    documento: str
    prefijo: Optional[str] = None
    desde: Optional[int] = None
    hasta: Optional[int] = None
    actual: Optional[int] = None                   # siguiente numero que asignara el proveedor
    resolucion: Optional[str] = None
    vigente_desde: Optional[date] = Field(None, alias="vigenteDesde")
    vigente_hasta: Optional[date] = Field(None, alias="vigenteHasta")
    vencido: bool = False

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class RangosProveedorRespuesta(BaseModel):
    """`configurado` = la empresa ya tiene proveedor y credenciales. Si no se pudo consultar al proveedor la lista
    viene vacia y `mensaje` dice por que (no es un error HTTP: la pantalla sigue funcionando con digitacion manual)."""
    configurado: bool
    rangos: List[RangoProveedorRespuesta] = []
    mensaje: Optional[str] = None

    model_config = ConfigDict(populate_by_name=True)


class EventoFE(BaseModel):
    """Un hecho de la historia de una factura electronica."""
    id: int
    fecha: datetime
    tipo: str
    estado: Optional[str] = None
    codigo_error: Optional[str] = Field(None, alias="codigoError")
    mensaje: Optional[str] = None
    origen: Optional[str] = None
    intento: Optional[int] = None
    duracion_ms: Optional[int] = Field(None, alias="duracionMs")
    http_estado: Optional[int] = Field(None, alias="httpEstado")
    usuario: Optional[str] = None
    detalle: Optional[dict] = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class CredencialesFE(BaseModel):
    """Solo se recibe al guardar (los cuatro datos juntos); nunca se devuelve."""
    client_id: str = Field(alias="clientId", min_length=1)
    client_secret: str = Field(alias="clientSecret", min_length=1)
    usuario: str = Field(min_length=1)
    password: str = Field(min_length=1)

    model_config = ConfigDict(populate_by_name=True)


class ConfFEGuardar(BaseModel):
    id_proveedor: int = Field(alias="idProveedor")
    activo: bool = False
    ambiente: str = Field("SANDBOX", pattern="^(SANDBOX|PRODUCCION)$")
    enviar_email: bool = Field(True, alias="enviarEmail")
    timeout_pos_seg: int = Field(8, alias="timeoutPosSeg", ge=1, le=60)
    # Si viene, reemplaza TODAS las credenciales guardadas; si se omite, se conservan.
    credenciales: Optional[CredencialesFE] = None
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")
    logs: List[LogEntry] = Field(default=[])

    model_config = ConfigDict(populate_by_name=True)


class ConfFERespuesta(BaseModel):
    """Lo que ve el frontend: los secretos nunca viajan, solo si ya estan guardados."""
    id_emp: int = Field(alias="idEmp")
    id_proveedor: Optional[int] = Field(None, alias="idProveedor")
    activo: bool = False
    ambiente: str = "SANDBOX"
    enviar_email: bool = Field(True, alias="enviarEmail")
    timeout_pos_seg: int = Field(8, alias="timeoutPosSeg")
    credenciales_configuradas: bool = Field(False, alias="credencialesConfiguradas")
    # Cuenta con la que se conecta (dato no secreto, para reconocerla en pantalla)
    usuario_credencial: Optional[str] = Field(None, alias="usuarioCredencial")
    proveedor: Optional[ProveedorFECombo] = None
    # Facturas electronicas que aun no acepta la DIAN (se avisa al apagar el interruptor)
    pendientes_envio: int = Field(0, alias="pendientesEnvio")
    logs: List[LogEntry] = Field(default=[])

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)
