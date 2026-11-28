from pydantic import BaseModel, ConfigDict, Field, Json, model_validator
from typing import List, Optional, Dict, Any
from datetime import date, datetime
from decimal import Decimal

#Esquema para leer la varaiable Logs
class LogEntry(BaseModel):
    operacion: str
    usuario_mod: str
    fecha_mod: str

# Esquema Lista
class ArticulosBase(BaseModel):
    id_articulo: Optional[int] = Field(alias="id_articulo")
    # Se deriva de id_negocio.id_emp al crear/editar (ver repository_articulos);
    # no se selecciona ni se envia desde el formulario.
    id_emp: Optional[int] = Field(None, alias="idEmp")
    # Se autogenera desde el numerador de la empresa (ver CODIGO_NUMERADOR_ARTICULO);
    # opcional porque el formulario ya no lo tiene que enviar.
    cod_articulo: Optional[str] = Field(None, alias="codArticulo", max_length=30)
    nom_articulo: str = Field(alias="nomArticulo", max_length=100)    
    id_negocio: int = Field(alias="idNegocio") 
    id_categoria: int = Field(alias="idCategoria") 
    id_subcategoria: int = Field(alias="idsubCategoria") 
    id_unidad: int = Field(alias="idunidad") 
    id_tiposervicio: int = Field(alias="idTipoService") 
    id_impuesto: Optional[int] = Field(None, alias="idImpuesto")
    id_ref: Optional[int] = Field(None, alias="idRef")
    # En desuso: el cliente puede no mandarlo y el valor recibido se ignora (siempre se guarda false)
    activo_stock: bool = Field(False, alias="activoStock")
    # "Activo" del articulo en pantalla: true = se ofrece en venta
    activo_comercial: bool = Field(True, alias="activoComercial")
    # Solo servicios: precio de venta en la lista general activa de la empresa (en la convencion de la lista,
    # con o sin IVA segun m_confcomercial.precio_incluye_iva). Al guardar, un valor distinto al actual se registra
    # como ajuste de precio; vacio = no cambia nada ("precio por acuerdo"). Al leer trae el precio vigente.
    precio: Optional[Decimal] = Field(None, alias="precio", ge=0)
    maneja_lote: bool = Field(False, alias="manejaLote")
    stock_min: Optional[int]  = Field(alias="stockMin")
    stock_max: Optional[int]  = Field(alias="stockMax")
    id_grupocontable: Optional[int] = Field(None, alias="idGrupoContable")
    fecha_mod: Optional[datetime] = Field(alias="fechaMod",default=None)
    codigosBarra: List[CodigoBarraBase]
    logs: List[LogEntry]
    objnegocio: Optional[Negocio] = None # Aplicar para recuperar informacion del articulo

    model_config = ConfigDict(
        from_attributes=True,  
        populate_by_name=True   
    )

class CodigoBarraBase(BaseModel):
    id_codbarra: Optional[int] = Field(None,alias="idCodBarra") 
    id_articulo: Optional[int] = Field(None,alias="idArticulo") 
    cod_barra: str = Field(alias="codBarra", max_length=50)
    ref_barra: str = Field(alias="nomBarra", max_length=100)
    # Mismos defaults que el modelo ORM (m_artxcodigobarra / m_artxcodigobarramodel) y
    # que el frontend (form-articulo: `estado ?? true`, `registro_nuevo ?? true`): un
    # codigo de barra nace activo y como registro nuevo. Si el cliente los omite se
    # usan estos valores, nunca un default invalido.
    estado: bool = Field(True, alias="estado")
    registro_nuevo: bool = Field(True, alias="registro_nuevo")

    model_config = ConfigDict(
        from_attributes=True,  
        populate_by_name=True   
    )

# Esquema para crear (lo que recibe el POST)
class ArticuloCreate(ArticulosBase):
    pass


class Negocio(BaseModel):
    id: Optional[int] = Field(alias="idNegocio")
    cod_negocio:  str = Field(alias="Codnegocio", max_length=10)
    nom_negocio:  str = Field(alias="NomNegocio", max_length=100)

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )

class ArticuloSearchCodigoBarra(BaseModel):
    id_articulo: int = Field(alias="idArticulo")
    id_codbarra: int = Field(alias="idCodBarra")
    cod_articulo: str = Field(alias="codArticulo", max_length=20)
    nom_articulo: str = Field(alias="nomArticulo", max_length=80)
    maneja_lote: bool = Field(False, alias="manejaLote")
    # false = servicio: las pantallas de venta no le piden ni validan stock
    maneja_inventario: bool = Field(True, alias="manejaInventario")

    class Config:
        from_attributes = True

class ArticuloSearchCodigoStock(BaseModel):
    id_articulo: int = Field(alias="idArticulo")
    cod_articulo: str = Field(alias="codArticulo", max_length=20)
    nom_articulo: str = Field(alias="nomArticulo", max_length=80)
    maneja_lote: bool = Field(False, alias="manejaLote")
    maneja_inventario: bool = Field(True, alias="manejaInventario")

    class Config:
        from_attributes = True

class GeneracionCodigoBarra(BaseModel):        
    id_articulo: int = Field(alias="idArticulo") 
    id_codbarra: int = Field(alias="idCodBarra")     
    existe : bool = Field(alias="existe")  

    class Config:
        from_attributes = True

# Esquema para paginacion 
class PaginatedArticuloResponse(BaseModel):
    content: List[ArticuloPaginacion]
    totalElements: int
    totalPages: int
    number: int
    size: int

# Esquema para paginacion
class ArticuloPaginacion(BaseModel):
    id_articulo: int
    cod_articulo: str = Field(alias="codArticulo")
    nom_articulo: str = Field(alias="nomArticulo")
    activo_stock: bool = Field(False, alias="activoStock")
    activo_comercial: bool = Field(True, alias="activoComercial")
    maneja_lote: bool = Field(False, alias="manejaLote")

    # Campos aplanados
    nom_subcategoria: str = Field(alias="nomSubCategoria")
    nom_categoria: str = Field(alias="nomCategoria")
    nom_negocio: str= Field(alias="nomNegocio")

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )

    @model_validator(mode="before")
    @classmethod
    def flatten_categories(cls, data):
        # 'data' es la instancia de la clase 'Articulo' de SQLAlchemy
        if hasattr(data, 'subcategoria') and data.subcategoria:
            # Seteamos el nombre de la subcategoría
            setattr(data, 'nom_subcategoria', data.subcategoria.nom_subcategoria)
            
            # Navegamos un nivel más hacia la categoría (parent)
            if hasattr(data.subcategoria, 'parent') and data.subcategoria.parent:
                setattr(data, 'nom_categoria', data.subcategoria.parent.nom_categoria)
        
        # Procesar Negocio
        neg = getattr(data, 'objnegocio', None)
        if neg:
        # IMPORTANTE: Revisa si en tu tabla Negocio la columna se llama 'nom_negocio' o 'negocio'
        # Según tu código anterior, parece que el campo de texto se llama 'negocio'
         setattr(data, 'nom_negocio', getattr(neg, 'nom_negocio', ""))

        return data
    
class LoteDisponible(BaseModel):
    id_lote: int = Field(alias="idLote")
    codigo_lote: str = Field(alias="codigoLote")
    fec_vencimiento: Optional[date] = Field(None, alias="fecVencimiento")
    cantidad: float = Field(alias="cantidad")

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )

class LoteVenta(BaseModel):
    """Lote vendible: existencias reales en la bodega y estado de la venta (no el total del
    articulo). dias_para_vencer < 0 = lote vencido (se muestra pero no se puede vender)."""
    id_lote: int = Field(alias="idLote")
    codigo_lote: str = Field(alias="codigoLote")
    fec_vencimiento: date = Field(alias="fecVencimiento")
    cantidad: float = Field(alias="cantidad")
    dias_para_vencer: int = Field(alias="diasParaVencer")

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )

# Correccion de la fecha de vencimiento de un lote ya creado (solo la fecha; el codigo no cambia).
class LoteVencimientoUpdate(BaseModel):
    fec_vencimiento: date = Field(alias="fecVencimiento")

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )

class LoteReservado(BaseModel):
    id_articulo: int = Field(alias="idArticulo")
    id_lote: int = Field(alias="idLote")
    existe: bool = Field(alias="existe")

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )

# Esquema para actualizacion masiva de stock
class ArticuloActualizacionDatos(BaseModel):
    idcodbarra: int
    stock: int
    movimientos: int

    model_config = ConfigDict(
        from_attributes=True,  
        populate_by_name=True   
    )