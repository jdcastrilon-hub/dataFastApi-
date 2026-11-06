from pydantic import BaseModel, ConfigDict, Field, field_validator
from datetime import date, datetime
from typing import List, Optional
from app.modules.compras.personas import schema_personas

# Esquema para leer la variable Logs
class LogEntry(BaseModel):
    operacion: str
    usuario_mod: str
    fecha_mod: str


class PersonaBase(BaseModel):
    id_tipodoc: int = Field(alias="idTipoDoc")
    cod_tit: str = Field(alias="codigoTitular", max_length=50)
    nombres: str = Field(alias="nombres", max_length=60)
    apellidos: str = Field(alias="apellidos", max_length=60)
    nombre_completo: str = Field(alias="nombreCompleto", max_length=120)
    # Optional: una persona juridica no tiene sexo (el formulario ya no lo pide en ese caso).
    sexo: Optional[str] = Field(None, alias="sexo", max_length=2)
    fec_nacimiento: Optional[date] = Field(None, alias="fechaNacimiento")
    # Opcionales: la persona puede no tener direccion/telefono/mail (columnas
    # nullable en m_personas) y el formulario de cliente ya no los exige.
    direccion: Optional[str] = Field(None, alias="direccion", max_length=50)
    telefono: Optional[str] = Field(None, alias="telefono", max_length=60)
    mail: Optional[str] = Field(None, alias="email", max_length=60)
    id_ciudad: int = Field(alias="idCiudad")
    # J = juridica, N = natural (dato propio de la persona; una natural puede tener NIT).
    tipo_persona: str = Field("N", alias="tipoPersona", pattern="^[JN]$")
    fecha_mod: Optional[datetime] = Field(alias="fechaMod", default=None)

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


# 'No responsable' (R-99-PN) no se combina con ninguna otra responsabilidad fiscal.
RESPONSABILIDAD_NO_RESPONSABLE = "R-99-PN"


class ClienteBase(BaseModel):
    id_emp: int = Field(alias="idEmp")
    id_cliente: Optional[int] = Field(None, alias="idCliente")
    id_persona: Optional[int] = Field(None, alias="idPersona")
    cod_tit: str = Field(alias="codigoTitular", max_length=50)
    nom_cliente: str = Field(alias="nomCliente", max_length=100)
    activo: bool = Field(alias="activo")
    # Opcional (mismo patron que proveedores): el frontend puede mandar null.
    observacion: Optional[str] = Field(default="", alias="observacion", max_length=250)
    fecha_mod: Optional[datetime] = Field(alias="fechaMod", default=None)
    logs: List[LogEntry]
    # Solo se envia cuando se registra una persona nueva, o al editar (donde se
    # permiten corregir los datos de la persona ya ligada) - ver create/update_cliente.
    persona: Optional[PersonaBase] = Field(None, alias="persona")
    # Codigos DIAN de m_dian_catalogo (tipo RESP_FISCAL). Vacio = sin definir (Factus asume R-99-PN).
    responsabilidades: List[str] = Field(default_factory=list, alias="responsabilidades")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    @field_validator("responsabilidades")
    @classmethod
    def validar_responsabilidades(cls, valor: List[str]) -> List[str]:
        codigos = list(dict.fromkeys(valor))
        if RESPONSABILIDAD_NO_RESPONSABLE in codigos and len(codigos) > 1:
            raise ValueError("'No responsable' no se puede combinar con otras responsabilidades fiscales.")
        return codigos


class ClienteCreate(ClienteBase):
    pass


# Esquema para la respuesta de /search (usado en ver/editar)
class ClienteResponse(BaseModel):
    id_emp: int = Field(alias="idEmp")
    id_cliente: int = Field(alias="idCliente")
    id_persona: int = Field(alias="idPersona")
    cod_tit: str = Field(alias="codigoTitular", max_length=50)
    nom_cliente: str = Field(alias="nomCliente", max_length=100)
    activo: bool = Field(alias="activo")
    observacion: str = Field(alias="observacion", max_length=250)
    fecha_mod: Optional[datetime] = Field(alias="fechaMod", default=None)
    logs: List[LogEntry]
    persona: schema_personas.PersonaDetalle
    responsabilidades: List[str] = Field(default_factory=list, alias="responsabilidades")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    # El modelo la expone como association_proxy (no es una list): se materializa.
    @field_validator("responsabilidades", mode="before")
    @classmethod
    def materializar_responsabilidades(cls, valor):
        return list(valor) if valor is not None else []


class ClienteSearch(BaseModel):
    id_cliente: int = Field(alias="idCliente")
    id_persona: int = Field(alias="idPersona")
    cod_tit: str = Field(alias="codTit", max_length=20)
    nom_cliente: str = Field(alias="nombreCompleto", max_length=80)

    class Config:
        from_attributes = True


# Esquema para paginacion
class ClientePaginacion(BaseModel):
    id_cliente: int = Field(alias="idCliente")
    cod_tit: str = Field(alias="codigoTitular", max_length=50)
    nom_cliente: str = Field(alias="nomCliente", max_length=100)
    activo: bool = Field(alias="activo")
    fecha_mod: Optional[datetime] = Field(alias="fechaMod", default=None)

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class PaginatedClienteResponse(BaseModel):
    content: List[ClientePaginacion]
    totalElements: int
    totalPages: int
    number: int
    size: int
