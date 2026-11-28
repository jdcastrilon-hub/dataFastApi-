from sqlalchemy import Boolean, Column, Integer, String, JSON, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database import Base

class Articulo(Base):
    __tablename__ = "m_articulos"
    __table_args__ = {'schema': 'public'}

    # Llave primaria y campos básicos
    id_articulo = Column(Integer, primary_key=True, index=True)
    cod_articulo = Column(String(30), nullable=False)
    nom_articulo = Column(String(100), nullable=False)
    
    # Empresa dueña del articulo (derivada de id_negocio.id_emp al crear/editar, no
    # se selecciona ni se recibe del frontend, ver repository_articulos._obtener_id_emp_de_negocio)
    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), nullable=False)

    # Llaves foráneas (Relaciones)
    id_negocio = Column(Integer, ForeignKey("public.m_negocios.id"), nullable=False)
    id_categoria = Column(Integer, nullable=False) # Si no tienes m_categorias.id como FK formal, queda así
    id_subcategoria = Column(Integer, ForeignKey("public.m_subcategorias.id"), nullable=False)
    id_unidad = Column(Integer, ForeignKey("public.m_unidades.id"), nullable=False)
    id_tiposervicio = Column(Integer, ForeignKey("public.m_tiposervicio.id"), nullable=False)
    id_impuesto = Column(Integer, ForeignKey("public.m_impuesto.id"), nullable=True)
    id_ref = Column(Integer, nullable=True)

    # Configuración de Stock
    # EN DESUSO: siempre false (el interruptor "Activo" del articulo es activo_comercial). La columna se
    # conserva porque es NOT NULL en la base; ver migracion d2f6a9c3e517.
    activo_stock = Column(Boolean, default=False)
    # "Se vende": false = solo uso interno (insumo, materia prima); la busqueda de venta no lo ofrece
    activo_comercial = Column(Boolean, nullable=False, default=True)
    maneja_lote = Column(Boolean, nullable=False, default=False)
    stock_min = Column(Integer, nullable=True)
    stock_max = Column(Integer, nullable=True)

    # Configuración Comercial y Contable
    # Perfil contable del articulo (cuentas por rol: inventario, ingreso, costo...). Opcional.
    # FK compuesta (id_emp, id_grupocontable) -> m_grupocontable en la BD.
    id_grupocontable = Column(Integer, nullable=True)

    # Auditoría
    fecha_mod = Column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)
    logs = Column(JSON, nullable=True)

    #Relaciones FK
    objnegocio = relationship("Negocio", back_populates="articulo")
    subcategoria = relationship("Subcategoria", back_populates="articulos")
    unidad = relationship("Unidad", back_populates="articulos") 
    impuesto = relationship("Impuesto", back_populates="articulos") 
    codigosBarra = relationship("CodigosBarra", back_populates="articulo")
    codigosBarraM = relationship("CodigosBarraModel", back_populates="articulo")


    #ToString
    def __repr__(self):
        return f"<Articulo(nom='{self.nom_articulo}', cod='{self.cod_articulo}')>"
    

class CodigosBarra(Base): 
    __tablename__ = "m_artxcodigobarra"
    __table_args__ = {'schema': 'public'}

    # Definimos los campos que forman la clave primaria compuesta
    id_codbarra = Column(Integer,primary_key=True,index=True)
    id_articulo = Column(Integer,ForeignKey("public.m_articulos.id_articulo"),primary_key=True,nullable=False)    
    
    # Otros campos
    cod_barra = Column(String(50), nullable=True)
    ref_barra = Column(String(100), nullable=True)
    estado = Column(Boolean, default=True)
    registro_nuevo = Column(Boolean, default=True)

    # Referecia para articulo
    articulo = relationship("Articulo", back_populates="codigosBarra")
    # Referencia para compras
    compras = relationship("DetalleCompra", back_populates="articulo")
    ajustes = relationship("DetalleAjusteStock", back_populates="articulo")
    traslados = relationship("DetalleTrasladoStock", back_populates="articulo")

    @property
    def maneja_lote(self):
        # Proxy hacia el articulo dueño de este codigo de barra - permite que
        # schemas que serializan CodigosBarra directamente (ej. ArticuloSimple en
        # compras) expongan manejaLote sin tener que reestructurar esa consulta.
        return self.articulo.maneja_lote if self.articulo else False

class CodigosBarraModel(Base): 
    __tablename__ = "m_artxcodigobarramodel"
    __table_args__ = {'schema': 'public'}

    # Definimos los campos que forman la clave primaria compuesta
    id_codbarra = Column(Integer,primary_key=True,nullable=False)
    id_articulo = Column(Integer,ForeignKey("public.m_articulos.id_articulo"),primary_key=True,nullable=False)    
    linea = Column(Integer,primary_key=True,nullable=False)  
    
    # Otros campos
    cod_barra = Column(String(50), nullable=True)
    ref_barra = Column(String(100), nullable=True)
    estado = Column(Boolean, default=True)
    registro_nuevo = Column(Boolean, default=True)

    # Referecia para articulo
    articulo = relationship("Articulo", back_populates="codigosBarraM")


