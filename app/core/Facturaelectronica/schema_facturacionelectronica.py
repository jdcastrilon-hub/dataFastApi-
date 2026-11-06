from datetime import datetime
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
    logs: List[LogEntry] = Field(default=[])

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)
