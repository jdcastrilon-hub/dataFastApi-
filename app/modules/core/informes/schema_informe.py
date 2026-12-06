from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class _Base(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class AccionInforme(_Base):
    id_reporte_accion: int = Field(alias="idAccion")
    codigo: str
    nombre: str
    # True = cambia datos: la pantalla la resalta y "Marcar consultas" no la incluye
    modifica: bool
    otorgado: bool
    # Solo en la vista por usuario: si la plantilla actual de su rol la tiene (para marcar agregado/quitado)
    en_plantilla: Optional[bool] = Field(None, alias="enPlantilla")


class InformeArbol(_Base):
    id_reporte: int = Field(alias="idReporte")
    codigo: str
    nombre: str
    # Apagado para la empresa. Solo el superadministrador recibe informes apagados
    apagado: bool
    acciones: List[AccionInforme]


class MonitorArbol(_Base):
    codigo: str
    nombre: str
    id_modulo: int = Field(alias="idModulo")
    modulo_activo: bool = Field(alias="moduloActivo")
    # False = el rol no puede entrar a este monitor (matriz de Permisos): no vera sus informes
    acceso_rol: bool = Field(alias="accesoRol")
    informes: List[InformeArbol]


class RolInformes(_Base):
    id_rol: int = Field(alias="idRol")
    nombre: str
    usuarios: int
    # False en el rol propio de quien consulta (salvo superadministrador)
    puede_editar_plantilla: bool = Field(alias="puedeEditarPlantilla")


class UsuarioDeRol(_Base):
    id_usuario: int = Field(alias="idUsuario")
    usuario: str
    nombre: str


class PlantillaRolResponse(_Base):
    id_rol: int = Field(alias="idRol")
    nombre: str
    puede_editar: bool = Field(alias="puedeEditar")
    monitores: List[MonitorArbol]
    # Usuarios del rol a los que se les puede aplicar un cambio de plantilla
    usuarios: List[UsuarioDeRol]


class UsuarioInformes(_Base):
    id_usuario: int = Field(alias="idUsuario")
    usuario: str
    nombre: str
    id_rol: Optional[int] = Field(None, alias="idRol")
    nom_rol: Optional[str] = Field(None, alias="nomRol")
    estado: Literal['SIN_INFORMES', 'IGUAL_AL_ROL', 'CON_AJUSTES']


class PermisosUsuarioResponse(_Base):
    id_usuario: int = Field(alias="idUsuario")
    usuario: str
    nombre: str
    id_rol: Optional[int] = Field(None, alias="idRol")
    nom_rol: Optional[str] = Field(None, alias="nomRol")
    monitores: List[MonitorArbol]


class CambioPermisos(_Base):
    """Solo lo que cambia. Asi lo que la pantalla no muestra (apagado o fuera del alcance de quien guarda)
    nunca se borra por omision, y dos pestanas abiertas no se pisan."""
    agregar: List[int] = Field(default_factory=list)
    quitar: List[int] = Field(default_factory=list)


class CambioPlantilla(CambioPermisos):
    # Usuarios del rol a los que se les aplica la misma diferencia
    aplicar_a: List[int] = Field(default_factory=list, alias="aplicarA")


class InformeEmpresa(_Base):
    id_reporte: int = Field(alias="idReporte")
    codigo: str
    nombre: str
    id_modulo: int = Field(alias="idModulo")
    activo: bool


class InformeEmpresaCambio(_Base):
    id_reporte: int = Field(alias="idReporte")
    activo: bool
