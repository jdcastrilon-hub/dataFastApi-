"""Documento electronico CANONICO de Nekoor: la factura tal como la entiende el sistema, sin nombres
ni formatos de ningun proveedor. Lo arma `constructor_documento` desde la BD y cada adaptador
(`proveedor_*`) lo traduce al JSON de su API. Los codigos son codigos DIAN (los que guardan los
maestros en `cod_dian`), por eso valen para cualquier proveedor.
"""
from datetime import date
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field

FORMA_PAGO_CONTADO = "1"
FORMA_PAGO_CREDITO = "2"


class ClienteDE(BaseModel):
    tipo_documento: str                       # codigo DIAN (13 cedula, 31 NIT...)
    identificacion: str                       # sin digito de verificacion ni guion
    persona_juridica: bool
    razon_social: Optional[str] = None        # solo persona juridica
    nombres: Optional[str] = None             # solo persona natural (nombres + apellidos)
    direccion: Optional[str] = None
    telefono: Optional[str] = None
    email: Optional[str] = None               # solo si es un correo valido
    pais: Optional[str] = None                # codigo DIAN del pais (CO)
    municipio: Optional[str] = None           # codigo DANE
    responsabilidades: List[str] = Field(default_factory=list)  # vacio = el proveedor aplica "no responsable"


class ImpuestoDE(BaseModel):
    codigo: str                               # codigo DIAN del tributo (01 = IVA)
    tasa: Decimal
    excluido: bool = False                    # excluido de IVA (distinto de exento = tarifa 0)


class ItemDE(BaseModel):
    codigo: str
    nombre: str
    cantidad: Decimal
    precio_unitario: Decimal                  # NETO (sin impuestos ni descuento)
    descuento_porcentaje: Decimal = Decimal("0")
    unidad: str                               # codigo DIAN de unidad de medida (94 = unidad)
    impuestos: List[ImpuestoDE]
    nota: Optional[str] = None


class PagoDE(BaseModel):
    forma: str                                # "1" contado, "2" credito
    medio: str                                # codigo DIAN del medio de pago
    importe: Decimal
    vencimiento: Optional[date] = None        # solo credito


class DocumentoElectronico(BaseModel):
    id_emp: int
    id_trans: int
    referencia: str                           # reference_code: llave de idempotencia ante el proveedor
    fecha_venta: date                         # la fecha fiscal la pone el proveedor al validar (fecha del envio)
    observacion: Optional[str] = None
    forma_pago: str
    cliente: ClienteDE
    items: List[ItemDE]
    pagos: List[PagoDE]
    redondeo: Decimal = Decimal("0")          # pagos vs total (cash_rounding_amount), acotado por el proveedor
    enviar_email: bool = True
    id_externo_rango: Optional[str] = None    # rango del proveedor enlazado a la resolucion (si hay mas de uno es obligatorio)
    # Totales de Nekoor, para compararlos con los que calcule el proveedor
    total_neto: Decimal
    total_descuento: Decimal
    total_impuestos: Decimal
    total: Decimal


class ResultadoConstruccion(BaseModel):
    """El documento (si se pudo armar completo) o la lista de faltantes que impiden enviarlo."""
    documento: Optional[DocumentoElectronico] = None
    faltantes: List[str] = Field(default_factory=list)

    @property
    def completo(self) -> bool:
        return self.documento is not None and not self.faltantes
