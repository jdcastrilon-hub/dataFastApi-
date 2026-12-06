from sqlalchemy import Boolean, Column, ForeignKey, ForeignKeyConstraint, Integer, LargeBinary, PrimaryKeyConstraint, String, JSON, DateTime
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database import Base

class Empresa(Base):
    __tablename__ = "md_empresas"
    __table_args__ = {'schema': 'public'}

    # Definición de columnas basadas en tu script SQL
    id_emp = Column(Integer, primary_key=True, autoincrement=True)
    # Servidor de base de datos donde viven los datos de negocio de esta
    # empresa. Hoy todas apuntan al único servidor existente (1) - preparación
    # para cuando se divida en varios servidores (sharding), sin que eso
    # implique ningún cambio de comportamiento todavía.
    id_shard = Column(Integer, nullable=False, server_default="1", default=1)
    nom_emp = Column(String(50), nullable=False)
    razon_social = Column(String(50), nullable=False)
    cod_doc = Column(String(5), nullable=False)
    nit = Column(String(20), nullable=False)
    direccion = Column(String(50), nullable=False)
    cod_ciudad = Column(Integer, nullable=False)
    telefono = Column(String(15), nullable=False)
    correo = Column(String(50), nullable=False)
    # Datos fiscales que la tirilla imprime si la empresa lo decide (m_confimpresion.mostrar_regimen / mostrar_ciiu)
    regimen_fiscal = Column(String(60), nullable=True)
    codigo_ciiu = Column(String(10), nullable=True)

    # Bloqueo comercial de la empresa completa (ej. mora) - no editable desde
    # el CRUD estandar de empresas, ver docs/tecnica/specs/core/creacion-empresa.md
    activa = Column(Boolean, nullable=False, server_default="true", default=True)

    # Campo para almacenar la lista de objetos JSON (logs)
    logs = Column(JSON, nullable=True)
    
    # Campo de fecha que se actualiza automáticamente
    fecha_mod = Column(DateTime, onupdate=func.now())

    # Relacion de Negocio -> Empresa
    negocios = relationship("Negocio", back_populates="empresa")
    compras = relationship("Compra", back_populates="empresa")
    proveedor = relationship("Proveedor", back_populates="empresa")
    sucursales = relationship("Sucursal", back_populates="empresa")
    usuarios = relationship("EmpresaXUser", back_populates="empresa")

class EmpresaLogo(Base):
    """Logo de la empresa para la tirilla: PNG ya normalizado (blanco y negro, ancho maximo 576 px) guardado
    como binario. Tabla aparte para no arrastrar los bytes en cada consulta de la empresa. `huella` es el
    SHA-256 de la imagen: el navegador la usa para saber si su copia en cache sigue vigente."""
    __tablename__ = "md_empresa_logo"
    __table_args__ = {'schema': 'public'}

    id_emp = Column(Integer, ForeignKey('public.md_empresas.id_emp'), primary_key=True)
    imagen = Column(LargeBinary, nullable=False)
    tipo_mime = Column(String(30), nullable=False, default="image/png")
    ancho = Column(Integer, nullable=False)
    alto = Column(Integer, nullable=False)
    huella = Column(String(64), nullable=False)
    fecha_mod = Column(DateTime, nullable=False, server_default=func.now())


class EmpresaXUser(Base):
    __tablename__ = 'md_empresaxuser'
    __table_args__ = (
        PrimaryKeyConstraint('id_usuario', 'id_emp', name='md_empresaxuser_pkey'),
        # La persona del usuario EN esta empresa: tiene que ser de la misma empresa (como clientes y proveedores)
        ForeignKeyConstraint(['id_emp', 'id_persona'], ['public.m_personas.id_emp', 'public.m_personas.id_persona'],
                             name='fk_empresaxuser_persona_emp'),
        {'schema': 'public'}  # Opcional: define el esquema si es necesario
    )

    id_usuario = Column(Integer, ForeignKey('public.md_usuarios.id_usuario', onupdate='NO ACTION', ondelete='NO ACTION'), nullable=False)
    id_emp = Column(Integer, ForeignKey('public.md_empresas.id_emp', onupdate='NO ACTION', ondelete='NO ACTION'), nullable=False)
    activo = Column(Boolean, default=True)
    id_persona = Column(Integer, nullable=False)

    empresa = relationship("Empresa", back_populates="usuarios")