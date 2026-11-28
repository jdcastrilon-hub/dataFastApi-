from sqlalchemy import Column, DateTime, ForeignKey, Integer, SmallInteger, String
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database import Base


# Accesos rapidos de un usuario en una empresa. La base limita a 8 (orden 1..8 sin repetir) y la pertenencia
# usuario-empresa la valida una llave compuesta hacia md_empresaxuser (ver la migracion a7c2e9f4b318).
class UsuarioFavorito(Base):
    __tablename__ = "md_usuariofavorito"
    __table_args__ = {"schema": "public"}

    id_usuario = Column(Integer, primary_key=True)
    id_emp = Column(Integer, primary_key=True)
    # "md_menu" sin "public.": Menu no declara schema (ver el mismo caso en MenuPermiso.id_menu)
    id_menu = Column(Integer, ForeignKey("md_menu.id_menu"), primary_key=True)
    tipo = Column(String(5), primary_key=True)   # 'LISTA' | 'NUEVO'
    orden = Column(SmallInteger, nullable=False)
    fecha_mod = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    menu = relationship("Menu")
