from sqlalchemy import Boolean, Column, ForeignKey, Integer, String
from app.database import Base

class Numerador(Base):
    __tablename__ = "md_numeradores"
    __table_args__ = {'schema': 'public'}

    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp"), primary_key=True)
    codigo = Column(String(30), primary_key=True)
    ultimo_valor = Column(Integer, nullable=False, default=0)
    requiere_consecutivo = Column(Boolean, nullable=False, default=True)
    # Formato del codigo: texto previo al consecutivo ('' = sin prefijo) y cantidad de digitos.
    # Solo los numeradores que lo adoptan los leen (hoy SERVICIO).
    prefijo = Column(String(10), nullable=False, default='')
    longitud = Column(Integer, nullable=False, default=6)

    def __repr__(self):
        return f"<Numerador(emp={self.id_emp}, codigo='{self.codigo}', ultimo={self.ultimo_valor})>"
