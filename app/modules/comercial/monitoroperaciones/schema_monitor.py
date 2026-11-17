from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field
from typing import List, Optional


class CajaComboSchema(BaseModel):
    id: int = Field(alias="idCaja")
    cod_caja: str = Field(alias="codCaja", max_length=15)
    nom_caja: str = Field(alias="nomCaja", max_length=100)

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )


class SucursalCajasSchema(BaseModel):
    id: int = Field(alias="id")
    id_emp: int = Field(alias="idEmpresa")
    cod_sucursal: str = Field(alias="codSucursal")
    nom_sucursal: str = Field(alias="nomSucursal")
    cajas: List[CajaComboSchema] = Field(default=[], alias="cajas", validation_alias="caja")

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )


class NegocioSchema(BaseModel):
    id: Optional[int] = Field(alias="idNegocio")
    cod_negocio: str = Field(alias="CodNegocio", max_length=10)
    nom_negocio: str = Field(alias="NomNegocio", max_length=100)

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class SubcategoriaSchema(BaseModel):
    id: Optional[int] = Field(alias="id")
    cod_subcategoria: str = Field(alias="codSubCategoria", max_length=20)
    nom_subcategoria: str = Field(alias="nomSubCategoria", max_length=50)

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class CategoriaSchema(BaseModel):
    id: Optional[int] = Field(alias="id")
    cod_categoria: str = Field(alias="codCategoria", max_length=20)
    nom_categoria: str = Field(alias="nomCategoria", max_length=20)
    subcategorias: List[SubcategoriaSchema] = Field(default=[], alias="subCategorias")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


# Solo listas base (id_cliente IS NULL) - una lista de cliente nunca se
# monitorea/ajusta desde esta pantalla, ver get_filtros.
class ListaPrecioSchema(BaseModel):
    id_lista: int = Field(alias="idLista")
    nombre: str = Field(alias="nombre", max_length=100)

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class filtrosgenerales(BaseModel):
    idEmpresa: int
    listsucursales: List[SucursalCajasSchema] = []
    listnegocio: List[NegocioSchema] = []
    listCategorias: List[CategoriaSchema] = []
    listListaPrecio: List[ListaPrecioSchema] = []

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )


# ****************************************************** INICIO Ventas Realizadas
class KPICard(BaseModel):
    titulo: str
    valor: str
    icono: str
    color: str


class EstadoDian(BaseModel):
    """Estado de la factura electronica de una venta (None en la venta = sin factura electronica)."""
    estado: str                                   # VALIDADA | PENDIENTE | ENVIANDO | ERROR_DATOS | RECHAZADA
    codigo: Optional[str] = None                  # DATOS_INCOMPLETOS, TRANSITORIO, INCIERTO, EN_DIAN...
    mensaje: Optional[str] = None                 # ultimo error en lenguaje del usuario
    reenviable: bool = False                      # se puede pedir un reintento desde el monitor

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class VentaRealizada(BaseModel):
    id_trans: int
    nombre_sucursal: str = Field(alias="sucursal", max_length=80)
    tipo_documento: str = Field(alias="documento", max_length=50)
    # Concatenacion serie_docum+nro_docum (ej. "FE52"), mismo calculo que
    # previsualizarNumerador()/ModoEdicion() usan en el formulario de venta.
    factura: str = Field(alias="factura", max_length=30)
    fecha: date = Field(alias="fecha")
    nombre_cliente: str = Field(alias="cliente", max_length=100)
    # Nullable: una venta sin turno ni caja manual (dato historico inconsistente)
    # deja este campo sin resolver.
    nombre_caja: Optional[str] = Field(None, alias="caja", max_length=100)
    importe: Decimal = Field(alias="importe")
    # 'VentaPOS' o 'VentaDirect' (t_facturas.vista): el monitor la usa para abrir el formulario
    # correcto al ver el detalle de la factura.
    vista: Optional[str] = Field(None, alias="vista")
    # Factura electronica: None si la venta no la tiene (empresa sin facturacion electronica o venta anterior a activarla)
    dian: Optional[EstadoDian] = None

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )


class MonitorVentasRealizadas(BaseModel):
    totalElements: int
    totalPages: int
    number: int
    size: int
    kpis: List[KPICard]
    detalles: List[VentaRealizada]

    class Config:
        from_attributes = True
# ****************************************************** FIN Ventas Realizadas

# ****************************************************** INICIO Reporte de Turnos
class TurnoMedioPago(BaseModel):
    medio: str
    importe: Decimal

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class TurnoTablero(BaseModel):
    """Una tarjeta del Reporte de turnos: un turno de una caja con lo vendido y el efectivo que movio."""
    id_turno: int = Field(alias="idTurno")
    id_caja: int = Field(alias="idCaja")
    nom_caja: str = Field(alias="nomCaja")
    id_sucursal: int = Field(alias="idSucursal")
    nom_sucursal: str = Field(alias="nomSucursal")
    # Orden de apertura de ese turno entre los de su caja en ese dia (Turno 1, Turno 2...)
    numero_turno: int = Field(alias="numeroTurno")
    cajero: str
    fec_doc: date = Field(alias="fecDoc")
    # Hora local (America/Bogota)
    fecha_apertura: datetime = Field(alias="fechaApertura")
    fecha_cierre: Optional[datetime] = Field(None, alias="fechaCierre")
    abierto: bool
    # Turno de un dia anterior que sigue abierto: no suma en los indicadores del dia
    dia_anterior: bool = Field(alias="diaAnterior")
    facturas: int
    vendido: Decimal
    medios: List[TurnoMedioPago]
    base_apertura: Decimal = Field(alias="baseApertura")
    efectivo_ventas: Decimal = Field(alias="efectivoVentas")
    # Ingresos menos gastos de caja pagados en efectivo (ya vienen con su signo)
    movimientos_caja: Decimal = Field(alias="movimientosCaja")
    total_final: Decimal = Field(alias="totalFinal")
    # Informativas: no se restan del total final (la nota credito aun no registra el medio de pago)
    devoluciones_valor: Decimal = Field(alias="devolucionesValor")
    devoluciones_cantidad: int = Field(alias="devolucionesCantidad")
    descuadre: Optional[Decimal] = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class TurnoOpcion(BaseModel):
    """Opcion del filtro "Turno" (se arma sin importar el filtro de turno aplicado)."""
    id_turno: int = Field(alias="idTurno")
    nom_caja: str = Field(alias="nomCaja")
    id_sucursal: int = Field(alias="idSucursal")
    numero_turno: int = Field(alias="numeroTurno")
    cajero: str
    fec_doc: date = Field(alias="fecDoc")
    fecha_apertura: datetime = Field(alias="fechaApertura")
    dia_anterior: bool = Field(alias="diaAnterior")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class TurnosKpis(BaseModel):
    # Solo turnos de hoy: los turnos abiertos de dias anteriores no entran aqui
    vendido_hoy: Decimal = Field(alias="vendidoHoy")
    facturas: int
    ultima_venta: Optional[datetime] = Field(None, alias="ultimaVenta")
    turnos_abiertos: int = Field(alias="turnosAbiertos")
    turnos_cerrados: int = Field(alias="turnosCerrados")
    anteriores_sin_cerrar: int = Field(alias="anterioresSinCerrar")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class MonitorTurnos(BaseModel):
    hoy: date
    generado_en: datetime = Field(alias="generadoEn")
    kpis: TurnosKpis
    turnos: List[TurnoTablero]
    opciones: List[TurnoOpcion]

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)
# ****************************************************** FIN Reporte de Turnos

# ****************************************************** INICIO Reporte Precios
class DetallePrecios(BaseModel):
    negocio: str = Field(alias="negocio")
    idlista: int = Field(alias="idlista")
    lista: str = Field(alias="lista")
    categoria: str = Field(alias="categoria")
    subcategoria: str = Field(alias="subcategoria")
    idarticulo: int = Field(alias="idarticulo")
    cod_articulo: str = Field(alias="codarticulo")
    nom_articulo: str = Field(alias="nomarticulo")
    precio: Decimal = Field(alias="precio")

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )


class MonitorPrecio(BaseModel):
    totalElements: int
    totalPages: int
    number: int
    size: int
    kpis: List[KPICard]
    detalles: List[DetallePrecios]

    class Config:
        from_attributes = True


# Historial de un articulo en una lista: lee p_precios directo (ya es el
# ledger completo, sin necesidad de una tabla "kardex" aparte como en costos -
# p_precios no promedia, cada fila ya es un movimiento real de precio).
class PrecioHistorialLinea(BaseModel):
    fecha_mod: datetime = Field(alias="fechaMod")
    documento: Optional[str] = Field(None, alias="documento")
    nro_docum: Optional[int] = Field(None, alias="nroDocum")
    origen: str = Field(alias="origen")
    precio_anterior: Optional[Decimal] = Field(None, alias="precioAnterior")
    precio_nuevo: Decimal = Field(alias="precioNuevo")
    usuario_mod: Optional[str] = Field(None, alias="usuarioMod")

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )
# ****************************************************** FIN Reporte Precios
