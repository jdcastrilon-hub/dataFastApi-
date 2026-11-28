from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field
from datetime import datetime


class LogEntry(BaseModel):
    operacion: str
    usuario_mod: str
    fecha_mod: str


class MedioPagoSimple(BaseModel):
    tipo: str = Field(alias="tipo", max_length=20)

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class CajaSimple(BaseModel):
    nom_caja: str = Field(alias="nomCaja", max_length=100)

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


# --- Detalle agrupado (td_cierreturno) ---
class DetalleCierreTurno(BaseModel):
    id: Optional[int] = Field(None, alias="id")
    id_cierre: Optional[int] = Field(None, alias="idCierre")
    linea: Optional[int] = Field(None, alias="linea")
    concepto: str = Field(alias="concepto", max_length=15)
    id_mediopago: int = Field(alias="idMediopago")
    signo: int = Field(alias="signo")
    importe_sistema: Decimal = Field(alias="importeSistema")
    valor_usuario: Decimal = Field(alias="valorUsuario")
    # valor_usuario - importe_sistema: positivo = sobrante, negativo = faltante.
    diferencia: Decimal = Field(alias="diferencia")
    mediopago: Optional[MedioPagoSimple] = None  # Solo aplica al leer.

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


# --- Cabecera (t_cierreturno) ---
class CierreTurnoBase(BaseModel):
    id_trans: Optional[int] = Field(None, alias="idTrans")
    id_emp: int = Field(alias="idEmp")
    id_turno: int = Field(alias="idTurno")
    fecha_cierre: datetime = Field(alias="fechaCierre")
    observacion: Optional[str] = Field(None, alias="observacion", max_length=250)
    imp_base: Decimal = Field(alias="impBase")
    imp_total: Decimal = Field(alias="impTotal")
    descuadre: bool = Field(alias="descuadre")
    imp_descuadre: Decimal = Field(alias="impDescuadre")
    # Solo lectura: lo escribe el backend al cerrar (copia de t_abrirturno.imp_arqueo).
    imp_arqueo_ciego: Optional[Decimal] = Field(None, alias="impArqueoCiego")
    fecha_mod: Optional[datetime] = Field(None, alias="fechaMod")
    logs: List[LogEntry] = Field(default=[])
    detalles: List[DetalleCierreTurno] = Field(default=[], alias="detalles")
    turno: Optional["TurnoSimple"] = None  # Solo aplica al leer.

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class TurnoSimple(BaseModel):
    usuario: str = Field(alias="usuario", max_length=16)
    caja: Optional[CajaSimple] = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class CierreTurnoCreate(CierreTurnoBase):
    pass


# --- Resumen agrupado de td_abrirturno (preview antes de guardar el cierre) ---
class ResumenCierreLinea(BaseModel):
    concepto: str = Field(alias="concepto")
    id_mediopago: int = Field(alias="idMediopago")
    nombre_mediopago: str = Field(alias="nombreMediopago")
    signo: int = Field(alias="signo")
    importe_sistema: Decimal = Field(alias="importeSistema")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class ResumenCierre(BaseModel):
    id_turno: int = Field(alias="idTurno")
    imp_base: Decimal = Field(alias="impBase")
    nom_caja: str = Field(alias="nomCaja")
    # Arqueo ciego: mientras el turno no tenga arqueo, "lineas" va vacio y los
    # campos de abajo en None - el valor del sistema no sale del backend antes
    # de que el cajero entregue su conteo.
    arqueo_registrado: bool = Field(False, alias="arqueoRegistrado")
    imp_arqueo: Optional[Decimal] = Field(None, alias="impArqueo")
    # Lo que deberia haber fisicamente en caja: base + movimientos en efectivo.
    efectivo_sistema: Optional[Decimal] = Field(None, alias="efectivoSistema")
    diferencia_arqueo: Optional[Decimal] = Field(None, alias="diferenciaArqueo")
    lineas: List[ResumenCierreLinea] = Field(default=[])

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class ArqueoCreate(BaseModel):
    id_turno: int = Field(alias="idTurno")
    imp_arqueo: Decimal = Field(alias="impArqueo", ge=0)

    model_config = ConfigDict(populate_by_name=True)


# --- Datos resueltos para imprimir la tirilla del cierre ---
class ImpresionCierreMedio(BaseModel):
    medio: str
    importe: Decimal


class ImpresionCierreMovimiento(BaseModel):
    concepto: str
    # Con su signo: ingreso positivo, gasto negativo
    importe: Decimal
    observacion: Optional[str] = None


class CierreImpresion(BaseModel):
    id_trans: int = Field(alias="idTrans")
    id_turno: int = Field(alias="idTurno")
    numero_turno: int = Field(alias="numeroTurno")
    id_sucursal: int = Field(alias="idSucursal")
    nom_caja: str = Field(alias="nomCaja")
    # Nombre y usuario de quien tenia el turno
    cajero: str
    usuario: str
    # Quien guardo el cierre (None en cierres sin ese dato)
    cerrado_por: Optional[str] = Field(None, alias="cerradoPor")
    # Hora local (America/Bogota)
    fecha_apertura: datetime = Field(alias="fechaApertura")
    fecha_cierre: datetime = Field(alias="fechaCierre")
    observacion: Optional[str] = None
    facturas: int
    vendido: Decimal
    medios: List[ImpresionCierreMedio]
    base_apertura: Decimal = Field(alias="baseApertura")
    efectivo_ventas: Decimal = Field(alias="efectivoVentas")
    movimientos_caja: Decimal = Field(alias="movimientosCaja")
    # Detalle de ese neto: un renglon por movimiento de caja
    movimientos: List[ImpresionCierreMovimiento] = Field(default=[])
    efectivo_sistema: Decimal = Field(alias="efectivoSistema")
    # Arqueo ciego; None en cierres anteriores al arqueo
    efectivo_contado: Optional[Decimal] = Field(None, alias="efectivoContado")
    descuadre: Decimal
    devoluciones_valor: Decimal = Field(alias="devolucionesValor")
    devoluciones_cantidad: int = Field(alias="devolucionesCantidad")

    model_config = ConfigDict(populate_by_name=True)


# --- Paginacion (lista de cierres ya realizados) ---
class CierrePaginacion(BaseModel):
    id_trans: int = Field(alias="IdTrans")
    fecha_cierre: datetime = Field(alias="FechaCierre")
    imp_total: Decimal = Field(alias="ImpTotal")
    descuadre: bool = Field(alias="Descuadre")
    imp_descuadre: Decimal = Field(alias="ImpDescuadre")
    turno: Optional[TurnoSimple] = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


# --- Detalle de facturas dentro de un concepto/medio de pago (nivel 2 del
# drill-down de cierre - clic en una fila de la grilla principal). ---
class DetalleConceptoLinea(BaseModel):
    fecha: datetime = Field(alias="fecha")
    id_trans: int = Field(alias="idTrans")
    factura: str = Field(alias="factura")
    cliente: str = Field(alias="cliente")
    importe: Decimal = Field(alias="importe")
    # Solo distinto de "importe" cuando la factura se pago con mas de un medio
    # (pago mixto) - el frontend muestra "$X de $Y" unicamente en ese caso.
    importe_total_factura: Decimal = Field(alias="importeTotalFactura")
    # 'Factura' o 'MovimientoCaja' - el frontend usa esto para saber si tiene
    # sentido el boton de "ver detalle" (nivel 3, solo existe para facturas) y
    # que encabezados de columna mostrar (id_trans de un movimiento de caja NO
    # es un id_trans de venta real, no se debe intentar abrir ese modal).
    tipo: str = Field(alias="tipo")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class PaginatedCierreResponse(BaseModel):
    content: List[CierrePaginacion]
    totalElements: int
    totalPages: int
    number: int
    size: int
