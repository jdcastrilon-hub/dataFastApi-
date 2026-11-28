from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field
from datetime import date, datetime
from typing import List, Optional, Any

#Esquema para leer la varaiable Logs
class LogEntry(BaseModel):
    operacion: str
    usuario_mod: str
    fecha_mod: str    

    # --- Esquemas para la Cabecera ---
class VentaBase(BaseModel):
    id_trans: Optional[int] = Field(None,alias="idTrans")
    id_emp : int = Field(alias="idEmp")
    id_cliente: int = Field(alias="idCliente")    
    id_sucursal_emp : int = Field(alias="idSucursalEmp")
    fec_doc : datetime = Field(alias="fecDoc")
    documento: str = Field(alias="documento", max_length=16)
    # El numero y la serie los asigna el servidor desde la resolucion del documento
    # (repository_docum.tomar_numero_documento): lo que mande el cliente se ignora,
    # por eso tienen valor por defecto al crear. Al leer una venta traen el real.
    # Codigo emitido por GET /comercial/ventas/nuevo-codigo al abrir la pantalla. Opcional aqui
    # porque las ventas historicas no lo tienen; create_venta lo exige al crear.
    codigo_unico: Optional[int] = Field(None, alias="codigoUnico")
    # Solo lectura: estado de la factura electronica (lo llena GET /search). El cliente no lo envia.
    factura_electronica: Optional[dict] = Field(None, alias="facturaElectronica")
    # None = numero fiscal pendiente (lo asigna el proveedor de facturacion electronica al validar)
    nro_docum: Optional[int] = Field(None, alias="nroDocum")
    serie_docum: Optional[str] = Field(None, alias="serie", max_length=8)
    # Ya no se usa (el consecutivo lo lleva la resolucion); se acepta solo para no
    # romper a los clientes que todavia la mandan.
    secuencia: Optional[str] = Field(None, alias="secuencia", max_length=50)
    id_bodega: int = Field(alias="idBodega")
    id_estado: int= Field(alias="idEstado")
    # Optional: solo aplica cuando hay turno/caja POS abierto al momento de vender.
    # Si no hay turno abierto, la venta queda sin turno y usa id_caja en su lugar.
    id_turno: Optional[int] = Field(None, alias="idTurno")
    # Optional: solo se usa cuando NO hay turno abierto - caja elegida manualmente
    # entre las asociadas al usuario (m_cajasxuser).
    id_caja: Optional[int] = Field(None, alias="idCaja")
    # Optional: solo venta-directa expone el selector hoy (ver
    # form-venta-directa.component.ts) - resuelve contra que lista de
    # s_precioxarticulo se cotizo cada linea de esta venta.
    id_lista: Optional[int] = Field(None, alias="idLista")
    # Default en 0: el frontend ya envia el valor exacto calculado cuando el
    # cajero no toca el campo (pago exacto, sin vuelto) - este default es solo
    # una red de seguridad para no devolver el error generico de validacion si
    # algun llamador llega a omitirlo.
    imp_ingreso: Decimal = Field(default=Decimal("0"), alias="impIgreso")
    imp_vuelto: Decimal = Field(default=Decimal("0"), alias="impVuelto")
    fec_venc : datetime = Field(alias="fecVenc")
    imp_neto : Decimal= Field(alias="impNeto")
    # Optional: nunca estuvo en este schema pese a que la columna real ya existia -
    # se descartaba en silencio al llegar (ver models_ventas.Factura.tipo_dcto).
    tipo_dcto: Optional[str] = Field(None, alias="tipoDcto", max_length=10)
    porc_dcto : Decimal= Field(alias="porcDescuento")
    imp_descuento : Decimal= Field(alias="impDescuento")
    imp_total : Decimal= Field(alias="impTotal")
    observacion: Optional[str] = Field(None, alias="observaciones", max_length=250)
    impuesto1 : str = Field(alias="impuesto1", max_length=6)
    valor_impuesto1 : Decimal= Field(alias="valorImpuesto1")
    impuesto2 : str = Field(alias="impuesto2", max_length=6)
    valor_impuesto2 : Decimal= Field(alias="valorImpuesto2")
    impuesto3 : str = Field(alias="impuesto3", max_length=6)
    valor_impuesto3 : Decimal= Field(alias="valorImpuesto3")
    vista:  str = Field(alias="vista", max_length=16)
    fecha_mod: Optional[datetime] = Field(alias="fechaMod",default=None)
    detalles: List[DetalleVenta] = Field(default=[], alias="detalles")
    # Reemplaza a las viejas forma_pago/id_pago de cabecera - permite mas de un
    # medio de pago por venta (ej. Efectivo + Transferencia). Se valida en el
    # repositorio que la suma de importes coincida con imp_total.
    detalles_pago: List[DetallePago] = Field(default=[], alias="detallesPago")
    logs: List[LogEntry]
    cliente: Optional[ClienteSimple] = None  #Solo aplica para la edicion de la venta.
    bodega: Optional[BodegaSimple] = None  #Solo aplica para la edicion de la venta.

    model_config = ConfigDict(
    from_attributes=True,
    populate_by_name=True)


# Codigo unico emitido por el servidor al abrir la pantalla (ver repository_numerador)
class CodigoUnico(BaseModel):
    codigo_unico: int = Field(alias="codigoUnico")

    model_config = ConfigDict(populate_by_name=True)


# --- Esquemas para el Detalle ---
class DetalleVenta(BaseModel):
    #llave compuesta
    id_trans: Optional[int] = Field(None,alias="idTrans")    
    linea: int = Field(alias="linea")
    #campos
    id_articulo: int = Field(alias="idArticulo") 
    id_codbarra: int = Field(alias="idCodBarra")
    # Optional: filas historicas guardadas antes de que se agregara esta columna
    # a td_facturas no tienen este dato (ver models_ventas.FacturaDetalle).
    referencia: Optional[str] = Field(None, alias="referencia", max_length=100)
    precio_unit : Decimal= Field(alias="precio")
    cantidad: int = Field(alias="cantidad")
    stock: int = Field(alias="stock")
    id_lote: int = Field(alias="idLote")
    stock: int = Field(alias="stock")
    # Solo respuesta (lo calcula get_venta_by_id): false = linea de servicio, sin stock. Se ignora al guardar.
    maneja_inventario: bool = Field(True, alias="manejaInventario")
    porc_dcto: Decimal = Field(alias="porcDcto")
    imp_dcto : Decimal= Field(alias="importeDcto")
    impuesto1 : str = Field(alias="impuesto1", max_length=6)
    id_tasaimp1 : int = Field(alias="idTasaimp1")
    valor_impuesto1 : Decimal= Field(alias="valorImpuesto1")
    impuesto2 : str = Field(alias="impuesto2", max_length=6)
    id_tasaimp2 : int = Field(alias="idTasaimp2")
    valor_impuesto2 : Decimal= Field(alias="valorImpuesto2")
    impuesto3 : str = Field(alias="impuesto3", max_length=6)
    id_tasaimp3 : int = Field(alias="idTasaimp3")
    valor_impuesto3 : Decimal= Field(alias="valorImpuesto3")
    imp_neto : Decimal= Field(alias="neto")
    imp_total : Decimal= Field(alias="importeTotal")

    model_config = ConfigDict(
    from_attributes=True,
    populate_by_name=True)


# --- Esquemas para las lineas de pago (mismo patron que td_cierreturno) ---
class MedioPagoSimple(BaseModel):
    tipo: str = Field(alias="tipo")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

class DetallePago(BaseModel):
    id: Optional[int] = Field(None, alias="id")
    id_mediopago: int = Field(alias="idMediopago")
    importe: Decimal = Field(alias="importe")
    mediopago: Optional[MedioPagoSimple] = None  # Solo lectura, para mostrar el tipo al editar/ver.

    model_config = ConfigDict(
    from_attributes=True,
    populate_by_name=True)

class ventaCreate(VentaBase):
    pass # id_trans se hereda de la cabecera al insertar

# ---- Datos de impresion de una venta (tirilla / carta): GET /comercial/ventas/impresion/{id_trans}
class ImpresionLinea(BaseModel):
    codigo: str
    descripcion: str
    unidad: str
    cantidad: Decimal
    precio: Decimal
    porc_dcto: Decimal = Field(alias="porcDcto")
    importe_dcto: Decimal = Field(alias="importeDcto")
    neto: Decimal                                  # base de la linea (ya con el descuento, sin IVA)
    tarifa_iva: Decimal = Field(alias="tarifaIva")   # % de IVA de la linea (0 si no tiene)
    excluido: bool = False
    exento: bool = False

    model_config = ConfigDict(populate_by_name=True)


class ImpresionImpuesto(BaseModel):
    tarifa: Decimal
    base: Decimal
    impuesto: Decimal

    model_config = ConfigDict(populate_by_name=True)


class ImpresionPago(BaseModel):
    medio: str
    importe: Decimal

    model_config = ConfigDict(populate_by_name=True)


class VentaImpresion(BaseModel):
    """Todo lo de la venta que hace falta para imprimirla, ya resuelto (codigos de articulo, unidades, % de IVA,
    cajero, caja, tipo de documento del cliente...). El estado de la factura electronica va aparte (`facturaElectronica`)."""
    id_trans: int = Field(alias="idTrans")
    id_sucursal: int = Field(alias="idSucursal")     # sucursal que factura (para los datos del emisor)
    clase: Optional[str] = None                      # clase del documento (Factura, ...)
    documento: str                                   # Contado / Credito...
    es_credito: bool = Field(alias="esCredito")
    numero: Optional[str] = None                     # serie + numero tal como esta en la cabecera (None si esta pendiente)
    fecha_hora: datetime = Field(alias="fechaHora")  # cuando se registro la venta
    fecha_venc: Optional[date] = Field(None, alias="fechaVenc")
    observacion: Optional[str] = None
    cliente_nombre: str = Field(alias="clienteNombre")
    cliente_identificacion: str = Field(alias="clienteIdentificacion")
    cliente_tipo_documento: Optional[str] = Field(None, alias="clienteTipoDocumento")
    caja: Optional[str] = None
    cajero: Optional[str] = None
    lineas: List[ImpresionLinea]
    subtotal: Decimal
    descuento: Decimal
    impuestos: List[ImpresionImpuesto]               # IVA discriminado por tarifa (solo tarifas > 0)
    total: Decimal
    pagos: List[ImpresionPago]
    recibido: Decimal
    vuelto: Decimal
    factura_electronica: Optional[dict] = Field(None, alias="facturaElectronica")

    model_config = ConfigDict(populate_by_name=True)


# Turno abierto al que se limita el listado de ventas POS
class TurnoListado(BaseModel):
    idTurno: int
    nomCaja: str
    fecDoc: Optional[date] = None
    enCierre: bool = False


# Esquema para paginacion
class PaginatedVentaResponse(BaseModel):
    content: List[VentaPaginacion]
    totalElements: int
    totalPages: int
    number: int
    size: int
    turnoAbierto: Optional[TurnoListado] = None

class VentaPaginacion(BaseModel):
    id_trans: int
    fec_doc: date = Field(alias="Fecha")
    nro_docum: Optional[int] = Field(None, alias="NumDocum")
    documento: str = Field(alias="Documento", max_length=16)
    imp_total: Decimal = Field(alias="Importe")
    cliente: ClienteSimple
    bodega: Optional[BodegaSimple] = None

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )

#Esquemas Auxiliares***********************
class ClienteSimple(BaseModel):
    nom_cliente: str = Field(alias="nombreCompleto")
    cod_tit: str = Field(alias="codTit")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

class BodegaSimple(BaseModel):
    nom_bodega: str = Field(alias="nomBodega", max_length=80)

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)
#Fin Esquemas Auxiliares***********************


# Respuesta de ventas_obtener_stock_precio_masivo - recalculo en lote de stock y
# precio de las lineas ya cargadas en la grilla cuando cambia bodega/estado/lista.
class VentaActualizacionDatos(BaseModel):
    idarticulo: int
    idcodbarra: int
    stock: int
    precio: Decimal
    idimpuesto: int
    porcentaje: Decimal
    # false = servicio: la venta no le pide ni valida stock
    maneja_inventario: bool = Field(True, alias="manejaInventario")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)