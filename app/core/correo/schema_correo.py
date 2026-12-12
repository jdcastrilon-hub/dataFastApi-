from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from .smtp import validar_servidor_propio

Seguridad = Literal["SSL", "STARTTLS"]


def _vacio_a_none(valor: Any) -> Any:
    """Un campo de texto en blanco se trata como no enviado."""
    if isinstance(valor, str):
        valor = valor.strip()
        return valor or None
    return valor


class _ServidorSmtpBase(BaseModel):
    """Campos de un servidor SMTP, comunes al de la empresa y al estandar de Nekoor."""
    host: Optional[str] = Field(None, max_length=120)
    puerto: Optional[int] = Field(None, ge=1, le=65535)
    seguridad: Optional[Seguridad] = None
    usuario: Optional[str] = Field(None, max_length=120)
    remitente: Optional[EmailStr] = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    @field_validator("host", "usuario", "remitente", "seguridad", mode="before")
    @classmethod
    def _limpiar(cls, v: Any) -> Any:
        return _vacio_a_none(v)

    @field_validator("host", mode="after")
    @classmethod
    def _host_en_minusculas(cls, v: Optional[str]) -> Optional[str]:
        return v.lower().rstrip(".") if v else v


# ---------------------------------------------------------------- correo de la empresa (Mi empresa)

class CorreoEmpresaGuardar(_ServidorSmtpBase):
    """Lo que guarda el administrador de la empresa. `clave` es de solo escritura: vacia = conservar la guardada."""
    usar_propio: bool = Field(False, alias="usarPropio")
    nombre_visible: Optional[str] = Field(None, alias="nombreVisible", max_length=60)
    correo_respuesta: Optional[EmailStr] = Field(None, alias="correoRespuesta")
    copia_oculta: Optional[EmailStr] = Field(None, alias="copiaOculta")
    clave: Optional[str] = Field(None, max_length=200)

    @field_validator("nombre_visible", "correo_respuesta", "copia_oculta", mode="before")
    @classmethod
    def _recortar(cls, v: Any) -> Any:
        return _vacio_a_none(v)

    @field_validator("clave", mode="before")
    @classmethod
    def _clave_vacia(cls, v: Any) -> Any:
        # La clave NO se recorta (podria llevar espacios): solo se trata como no enviada si viene vacia
        return None if v == "" else v

    def motivo_invalido(self) -> Optional[str]:
        """Reglas que cruzan campos del servidor propio; devuelve el motivo o None. NO es un validador del modelo
        a proposito: el error de un validador de modelo devuelve en `data[].input` TODO el cuerpo enviado, y ahi
        viajaria de vuelta la clave que el usuario acaba de escribir. El controller lo convierte en un 422."""
        if not self.usar_propio:
            return None
        faltan = [nombre for nombre, valor in (
            ("el servidor", self.host), ("el puerto", self.puerto), ("la seguridad (SSL o STARTTLS)", self.seguridad),
            ("el usuario", self.usuario), ("el correo remitente", self.remitente)) if valor is None]
        if faltan:
            return "Para usar su propio servidor de correo falta indicar " + ", ".join(faltan) + "."
        return validar_servidor_propio(self.host, self.puerto)


class CorreoEmpresaRespuesta(_ServidorSmtpBase):
    """Lo que ve la pantalla. La clave NUNCA se devuelve: solo si ya hay una guardada."""
    usar_propio: bool = Field(False, alias="usarPropio")
    nombre_visible: Optional[str] = Field(None, alias="nombreVisible")
    correo_respuesta: Optional[str] = Field(None, alias="correoRespuesta")
    copia_oculta: Optional[str] = Field(None, alias="copiaOculta")
    tiene_clave: bool = Field(False, alias="tieneClave")
    verificado_en: Optional[datetime] = Field(None, alias="verificadoEn")
    ultimo_error: Optional[str] = Field(None, alias="ultimoError")
    # Para mostrar de donde saldra el correo y los valores por defecto de la empresa
    nombre_empresa: str = Field("", alias="nombreEmpresa")
    correo_empresa: str = Field("", alias="correoEmpresa")
    estandar_configurado: bool = Field(False, alias="estandarConfigurado")
    remitente_estandar: Optional[str] = Field(None, alias="remitenteEstandar")


# ---------------------------------------------------------------- estandar de Nekoor (solo X-Admin-Key)

class CorreoPlataformaGuardar(BaseModel):
    host: str = Field(min_length=3, max_length=120)
    puerto: int = Field(ge=1, le=65535)
    seguridad: Seguridad
    usuario: str = Field(min_length=1, max_length=120)
    clave: Optional[str] = Field(None, max_length=200)          # vacia = conservar la guardada (obligatoria la primera vez)
    remitente: EmailStr
    nombre_visible: str = Field("Nekoor", alias="nombreVisible", min_length=1, max_length=60)
    activo: bool = True

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("host", "usuario", "nombre_visible", mode="before")
    @classmethod
    def _recortar(cls, v: Any) -> Any:
        return v.strip() if isinstance(v, str) else v

    @field_validator("clave", mode="before")
    @classmethod
    def _clave_vacia(cls, v: Any) -> Any:
        return None if v == "" else v


class CorreoPlataformaRespuesta(BaseModel):
    configurado: bool = False
    host: Optional[str] = None
    puerto: Optional[int] = None
    seguridad: Optional[str] = None
    usuario: Optional[str] = None
    tiene_clave: bool = Field(False, alias="tieneClave")
    remitente: Optional[str] = None
    nombre_visible: Optional[str] = Field(None, alias="nombreVisible")
    activo: bool = False
    verificado_en: Optional[datetime] = Field(None, alias="verificadoEn")
    ultimo_error: Optional[str] = Field(None, alias="ultimoError")

    model_config = ConfigDict(populate_by_name=True)


# ---------------------------------------------------------------- prueba de envio

class ProbarCorreo(BaseModel):
    destino: EmailStr

    @field_validator("destino", mode="before")
    @classmethod
    def _recortar(cls, v: Any) -> Any:
        return v.strip() if isinstance(v, str) else v


class ResultadoPrueba(BaseModel):
    """Resultado de una prueba. Siempre llega con estado 200: un fallo de envio es un resultado, no un error de la API."""
    ok: bool
    origen: Optional[Literal["CENTRAL", "PROPIO"]] = None
    remitente: Optional[str] = None
    destino: str
    mensaje: str
    verificado_en: Optional[datetime] = Field(None, alias="verificadoEn")

    model_config = ConfigDict(populate_by_name=True)
