from sqlalchemy import BigInteger, Boolean, Column, DateTime, ForeignKey, Integer, SmallInteger, String, Text, func

from app.database import Base


class PlataformaMail(Base):
    """SMTP estandar de Nekoor: UNA sola fila (id = 1). Es el que usan las empresas que no activan su propio
    servidor. La clave va cifrada con SECRETS_KEY (app/core/cifrado.py) y nunca se devuelve por la API.
    Solo se cambia con la clave interna de administracion (X-Admin-Key), no desde las pantallas."""
    __tablename__ = "md_plataforma_mail"
    __table_args__ = {"schema": "public"}

    id = Column(SmallInteger, primary_key=True, default=1)
    host = Column(String(120), nullable=False)
    puerto = Column(Integer, nullable=False)
    seguridad = Column(String(8), nullable=False)               # SSL | STARTTLS
    usuario = Column(String(120), nullable=False)
    clave_cifrada = Column(Text, nullable=False)                # cifrar_json({"clave": ...})
    remitente = Column(String(120), nullable=False)             # p. ej. notificaciones@nekoor.com
    nombre_visible = Column(String(60), nullable=False, default="Nekoor")
    activo = Column(Boolean, nullable=False, default=True)
    verificado_en = Column(DateTime, nullable=True)
    ultimo_error = Column(Text, nullable=True)
    fecha_mod = Column(DateTime, nullable=False, server_default=func.now())


class EmpresaMail(Base):
    """Correo de la empresa (singleton por id_emp). Sin fila = la empresa usa el estandar de Nekoor.
    Siempre aporta el nombre visible y el correo de respuestas; los datos del servidor solo cuentan con
    `usar_propio` encendido (la base exige que entonces esten completos)."""
    __tablename__ = "md_empresa_mail"
    __table_args__ = {"schema": "public"}

    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp", ondelete="CASCADE"), primary_key=True)
    usar_propio = Column(Boolean, nullable=False, default=False)
    nombre_visible = Column(String(60), nullable=True)
    correo_respuesta = Column(String(120), nullable=True)
    copia_oculta = Column(String(120), nullable=True)
    host = Column(String(120), nullable=True)
    puerto = Column(Integer, nullable=True)
    seguridad = Column(String(8), nullable=True)
    usuario = Column(String(120), nullable=True)
    clave_cifrada = Column(Text, nullable=True)
    remitente = Column(String(120), nullable=True)
    # Se borra al cambiar servidor, puerto, seguridad, usuario, remitente o clave; la pone una prueba exitosa
    verificado_en = Column(DateTime, nullable=True)
    ultimo_error = Column(Text, nullable=True)
    fecha_mod = Column(DateTime, nullable=False, server_default=func.now())

    @property
    def tiene_clave(self) -> bool:
        return bool(self.clave_cifrada)


class CorreoPrueba(Base):
    """Cada prueba de envio: auditoria (quien probo y a donde) y base del limite por hora."""
    __tablename__ = "t_correo_prueba"
    __table_args__ = {"schema": "public"}

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    id_emp = Column(Integer, ForeignKey("public.md_empresas.id_emp", ondelete="CASCADE"), nullable=False)
    id_usuario = Column(Integer, nullable=False)
    destino = Column(String(120), nullable=False)
    origen = Column(String(8), nullable=False)                  # CENTRAL | PROPIO
    ok = Column(Boolean, nullable=False)
    error = Column(Text, nullable=True)
    fecha = Column(DateTime, nullable=False, server_default=func.now())
