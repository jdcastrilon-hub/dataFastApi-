from decimal import Decimal
import re
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from datetime import datetime
from typing import List, Optional


class LogEntry(BaseModel):
    operacion: str
    usuario_mod: str
    fecha_mod: str


# --- Esquemas auxiliares (solo lectura, ignorados al guardar) ---
class RolSimple(BaseModel):
    id_rol: int = Field(alias="idRol")
    nombre: str = Field(alias="nombre", max_length=100)

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class BodegaSimple(BaseModel):
    nom_bodega: str = Field(alias="nomBodega", max_length=80)

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


# Maximo % de descuento que puede dar el usuario autenticado (ilimitado = superadmin).
class MiDescuento(BaseModel):
    ilimitado: bool
    # Tope configurado del rol (activo o no): lo usa el precio negociado de los servicios
    max_descuento: Optional[Decimal] = Field(None, alias="maxDescuento")
    # Tope para el descuento de la factura: solo roles activos; 0 = el campo "Descuento" se bloquea
    max_descuento_venta: Optional[Decimal] = Field(None, alias="maxDescuentoVenta")

    model_config = ConfigDict(populate_by_name=True)


# --- Grilla de "que rol puede aplicar descuento y hasta cuanto" ---
class DctoRolBase(BaseModel):
    id_rol: int = Field(alias="idRol")
    max_descuento: Decimal = Field(alias="maxDescuento")
    activo: bool = True
    rol: Optional[RolSimple] = None  # Solo se llena al leer (join); se ignora al guardar.

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


# --- Lotes en la venta (semaforo de vencimiento), una fila por empresa ---
_COLOR_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


class ConfLotesBase(BaseModel):
    lote_modo: str = Field("manual", alias="loteModo")
    dias_amarillo: int = Field(30, alias="diasAmarillo", ge=1)
    dias_rojo: int = Field(3, alias="diasRojo", ge=0)
    color_verde: str = Field("#2E7D32", alias="colorVerde")
    color_amarillo: str = Field("#F9A825", alias="colorAmarillo")
    color_rojo: str = Field("#C62828", alias="colorRojo")
    color_vencido: str = Field("#6A1B9A", alias="colorVencido")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    @field_validator("lote_modo")
    @classmethod
    def _modo_valido(cls, v: str) -> str:
        if v not in ("manual", "sugerido"):
            raise ValueError("El modo de lote debe ser 'manual' o 'sugerido'.")
        return v

    @field_validator("color_verde", "color_amarillo", "color_rojo", "color_vencido")
    @classmethod
    def _color_valido(cls, v: str) -> str:
        if not _COLOR_HEX.match(v):
            raise ValueError("El color debe tener el formato #RRGGBB.")
        return v.upper()

    @model_validator(mode="after")
    def _dias_coherentes(self):
        if self.dias_amarillo <= self.dias_rojo:
            raise ValueError("Los dias de amarillo deben ser mayores que los dias de rojo.")
        return self


# --- Configuracion comercial (singleton por empresa) ---
class ConfComercialBase(BaseModel):
    id_emp: Optional[int] = Field(None, alias="idEmp")
    precio_cero_editable: bool = Field(False, alias="precioCeroEditable")
    # Como se guardan los precios de las listas de esta empresa: con IVA incluido
    # (true) o netos (false). Solo cambia mientras la empresa no tenga precios.
    precio_incluye_iva: bool = Field(False, alias="precioIncluyeIva")
    # Solo lectura (lo calcula el GET, se ignora al guardar): true si la empresa
    # ya tiene precios cargados y por lo tanto precio_incluye_iva no se puede cambiar.
    precio_incluye_iva_bloqueado: bool = Field(False, alias="precioIncluyeIvaBloqueado")
    # Placeholders: sin funcionalidad propia todavia (reimpresion de factura,
    # devolucion de venta) - ver project_data_confcomercial.
    reimpresion_factura_permitida: bool = Field(False, alias="reimpresionFacturaPermitida")
    id_bodega_devoluciones: Optional[int] = Field(None, alias="idBodegaDevoluciones")
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")
    logs: List[LogEntry] = Field(default=[])
    # Grilla completa "rol -> max % descuento" - se borra e reinserta entera en
    # cada guardado (mismo patron ya usado para m_listaprecioxuser/detalles de
    # venta), una sola llamada de guardado para todo el formulario.
    roles_descuento: List[DctoRolBase] = Field(default=[], alias="rolesDescuento")
    bodega_devoluciones: Optional[BodegaSimple] = Field(None, alias="bodegaDevoluciones")
    # Pestana "Lotes": se lee y se guarda junto con el resto (una sola llamada de guardado).
    lotes: ConfLotesBase = Field(default_factory=ConfLotesBase)
    # Solo lectura (viene de m_confstock.maneja_lotes, se ignora al guardar): si esta
    # apagado, el frontend no muestra la pestana "Lotes".
    maneja_lotes: bool = Field(False, alias="manejaLotes")
    # Codigo de los articulos de servicio (SRV-0001): prefijo ('' = sin prefijo) y cantidad de digitos del
    # consecutivo. Viven en md_numeradores (numerador SERVICIO), no en m_confcomercial; se leen y se guardan
    # junto con el resto de la configuracion. Cambiarlos no renumera los servicios ya creados.
    prefijo_servicio: str = Field("SRV-", alias="prefijoServicio", max_length=10, pattern=r"^[A-Za-z0-9\-_/.]*$")
    longitud_servicio: int = Field(4, alias="longitudServicio", ge=1, le=15)

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)
