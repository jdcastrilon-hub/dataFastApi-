

from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

class NumeradorResponse(BaseModel):
    next_value: int

# Esquema Compra Disponible
class StockDisponibleCompraResponse(BaseModel):
    stock: int
    costo: Decimal
    impuesto: int
    porcentaje: Decimal
    # % de utilidad (markup) sugerido para este articulo, resuelto por la
    # jerarquia subcategoria -> categoria -> general dentro de la propia
    # funcion SQL comprasdisponiblexbodega. None = nada configurado en ningun
    # nivel (no sugiere, no es lo mismo que 0%).
    porc_utilidad: Optional[Decimal] = None
    # Precio de venta vigente del articulo en la lista general de la empresa,
    # siempre CON IVA (Compra captura el precio con IVA). None = sin precio cargado.
    precio_venta_actual: Optional[Decimal] = None
    # True si el articulo ya tiene costo > 0 en alguna bodega ("ya se compro").
    tiene_costo_previo: bool = False

# Esquema venta Disponible
class StockDisponibleResponse(BaseModel):
    stock: int
    precio: Decimal
    impuesto : int
    porcentaje : Decimal
    # false = servicio: la venta no le pide ni valida stock
    maneja_inventario: bool = Field(True, alias="manejaInventario")

    model_config = ConfigDict(populate_by_name=True)


# Lectura con pistola en el POS: el articulo con su precio y stock en una sola respuesta.
# `disponible` llega solo cuando el codigo corresponde a un unico articulo.
class ArticuloVentaPorCodigoResponse(BaseModel):
    idArticulo: int
    idCodBarra: int
    codArticulo: str
    nomArticulo: Optional[str] = None
    manejaLote: Optional[bool] = False
    manejaInventario: Optional[bool] = True
    disponible: Optional[StockDisponibleResponse] = None
 