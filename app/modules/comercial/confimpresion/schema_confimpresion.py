from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .model_confimpresion import TEXTO_PIE_DEFECTO


class ConfImpresionGuardar(BaseModel):
    usar_logo: bool = Field(False, alias="usarLogo")
    ancho_papel: int = Field(80, alias="anchoPapel")
    texto_pie: str = Field(TEXTO_PIE_DEFECTO, alias="textoPie", max_length=300)
    mostrar_regimen: bool = Field(True, alias="mostrarRegimen")
    mostrar_ciiu: bool = Field(False, alias="mostrarCiiu")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    @field_validator("ancho_papel")
    @classmethod
    def _ancho_valido(cls, v: int) -> int:
        if v not in (58, 80):
            raise ValueError("El ancho del papel debe ser 58 u 80 mm.")
        return v


class ConfImpresionRespuesta(ConfImpresionGuardar):
    tiene_logo: bool = Field(False, alias="tieneLogo")


class LogoDatos(BaseModel):
    data_url: str = Field(alias="dataUrl")        # data:image/png;base64,... (lo que pide pdfMake)
    huella: str
    ancho: int
    alto: int

    model_config = ConfigDict(populate_by_name=True)


class EmisorSucursal(BaseModel):
    id_sucursal: int = Field(alias="idSucursal")
    nombre: str
    direccion: Optional[str] = None
    telefono: Optional[str] = None
    ciudad: Optional[str] = None
    departamento: Optional[str] = None

    model_config = ConfigDict(populate_by_name=True)


class ProveedorImpresion(BaseModel):
    nombre: str
    razon_social: Optional[str] = Field(None, alias="razonSocial")
    nit: Optional[str] = None

    model_config = ConfigDict(populate_by_name=True)


class SoftwareImpresion(BaseModel):
    nombre: str
    nit: Optional[str] = None


class DatosImpresion(BaseModel):
    """Todo lo que el navegador necesita para armar la tirilla/carta ademas de la venta: se pide una vez
    y se guarda en cache. regimen/CIIU llegan solo si la empresa decidio mostrarlos; el logo solo si esta
    activado y cargado."""
    razon_social: str = Field(alias="razonSocial")
    nombre_comercial: str = Field(alias="nombreComercial")
    nit: str
    correo: Optional[str] = None
    regimen_fiscal: Optional[str] = Field(None, alias="regimenFiscal")
    codigo_ciiu: Optional[str] = Field(None, alias="codigoCiiu")
    sucursales: List[EmisorSucursal] = []
    ancho_papel: int = Field(alias="anchoPapel")
    texto_pie: str = Field(alias="textoPie")
    logo: Optional[LogoDatos] = None
    proveedor: Optional[ProveedorImpresion] = None
    software: SoftwareImpresion

    model_config = ConfigDict(populate_by_name=True)
