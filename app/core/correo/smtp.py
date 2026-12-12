"""Adaptador de envio por SMTP (sin base de datos, sin FastAPI).

Recibe todo lo que necesita ya resuelto (`ConfigSmtp`) y **devuelve un resultado**, no lanza: un fallo de envio es un
resultado esperado (clave mala, servidor caido), y aqui se traduce a un mensaje claro para el usuario. Por eso este
modulo, a diferencia de un controller o un repository, SI captura excepciones.

Seguridad del servidor que escribe la empresa (SMTP propio): el VPS no debe conectarse "a donde le digan" (barrido de
puertos, servicios internos como la base de datos). Se exige un puerto de correo (465, 587 o 2525; nunca el 25),
un nombre de servidor publico y se verifica que **todas** sus direcciones sean publicas; la conexion se hace a la
direccion ya verificada (no se vuelve a resolver el nombre: evita que cambie entre la revision y la conexion) y el
certificado TLS siempre se valida contra el nombre del servidor.
"""
import html
import ipaddress
import re
import smtplib
import socket
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from typing import Optional

PUERTOS_PERMITIDOS = (465, 587, 2525)
SEGURIDADES = ("SSL", "STARTTLS")
TIMEOUT_SEG = 15
# Nombre con el que el cliente se presenta al servidor (EHLO); fijo para no depender del nombre de la maquina
NOMBRE_EHLO = "app.nekoor.com"

_HOST_VALIDO = re.compile(r"^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$")
_SUFIJOS_INTERNOS = (".local", ".localhost", ".internal", ".lan", ".home", ".intranet", ".corp")


@dataclass(frozen=True)
class ConfigSmtp:
    host: str
    puerto: int
    seguridad: str              # SSL | STARTTLS
    usuario: str
    clave: str
    remitente: str              # direccion del From
    nombre_visible: str         # nombre que ve quien recibe
    reply_to: Optional[str] = None


@dataclass
class ResultadoEnvio:
    ok: bool
    mensaje: str                # claro, para mostrar al usuario
    detalle: Optional[str] = None   # tecnico, para ultimo_error (nunca incluye la clave)


def validar_servidor_propio(host: str, puerto: int) -> Optional[str]:
    """Revisiones SIN red sobre el servidor que escribio la empresa. Devuelve el motivo del rechazo o None."""
    if puerto not in PUERTOS_PERMITIDOS:
        return "El puerto debe ser 465 (SSL), 587 (STARTTLS) o 2525."
    h = (host or "").strip().lower().rstrip(".")
    if not h or not _HOST_VALIDO.match(h):
        return "El nombre del servidor no es válido."
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        ip = None
    if ip is not None:
        if not ip.is_global:
            return "El servidor debe ser una dirección pública, no una interna."
    elif "." not in h or h == "localhost" or h.endswith(_SUFIJOS_INTERNOS):
        return "El servidor debe ser un nombre público completo (por ejemplo smtp.suempresa.com)."
    return None


def _resolver(host: str, puerto: int, exigir_publica: bool) -> str:
    """Direccion IP a la que se conectara. Con `exigir_publica`, todas las direcciones del nombre deben ser publicas."""
    infos = socket.getaddrinfo(host, puerto, type=socket.SOCK_STREAM)
    direcciones = [i[4][0] for i in infos]
    if exigir_publica and not all(ipaddress.ip_address(d).is_global for d in direcciones):
        raise _ServidorInterno()
    # Se prefiere IPv4: es la que mas servidores de correo tienen abierta
    ipv4 = [d for d in direcciones if ":" not in d]
    return (ipv4 or direcciones)[0]


class _ServidorInterno(Exception):
    pass


class _SMTPFijo(smtplib.SMTP):
    """SMTP que se conecta a una IP ya verificada (no vuelve a resolver el nombre)."""

    def __init__(self, ip: str, *args, **kwargs):
        self._ip = ip
        super().__init__(*args, **kwargs)

    def _get_socket(self, host, port, timeout):
        return socket.create_connection((self._ip, port), timeout, self.source_address)


class _SMTPFijoSSL(smtplib.SMTP_SSL):
    """SMTP con SSL implicito (465) que se conecta a una IP ya verificada y valida el certificado contra el nombre."""

    def __init__(self, ip: str, *args, **kwargs):
        self._ip = ip
        super().__init__(*args, **kwargs)

    def _get_socket(self, host, port, timeout):
        sock = socket.create_connection((self._ip, port), timeout, self.source_address)
        return self.context.wrap_socket(sock, server_hostname=self._host)


def armar_mensaje(cfg: ConfigSmtp, destino: str, asunto: str, texto: str, html_cuerpo: Optional[str] = None) -> EmailMessage:
    m = EmailMessage()
    m["From"] = formataddr((cfg.nombre_visible, cfg.remitente))
    m["To"] = destino
    if cfg.reply_to:
        m["Reply-To"] = cfg.reply_to
    m["Subject"] = asunto
    m["Date"] = formatdate(localtime=True)
    m["Message-ID"] = make_msgid(domain=cfg.remitente.rsplit("@", 1)[-1])
    m.set_content(texto)
    if html_cuerpo:
        m.add_alternative(html_cuerpo, subtype="html")
    return m


def enviar(cfg: ConfigSmtp, destino: str, asunto: str, texto: str, html_cuerpo: Optional[str] = None,
           *, servidor_de_empresa: bool = True, contexto_ssl: Optional[ssl.SSLContext] = None) -> ResultadoEnvio:
    """Envia UN correo. `servidor_de_empresa=True` aplica las restricciones de seguridad de arriba (servidor puesto por
    un usuario); el estandar de Nekoor lo configura el administrador de la plataforma y no las necesita.
    `contexto_ssl` solo se inyecta en las pruebas automaticas (certificado propio); en uso normal valida contra las
    autoridades del sistema."""
    if servidor_de_empresa:
        motivo = validar_servidor_propio(cfg.host, cfg.puerto)
        if motivo:
            return ResultadoEnvio(False, motivo, "servidor rechazado por seguridad")
    try:
        ip = _resolver(cfg.host, cfg.puerto, exigir_publica=servidor_de_empresa)
        ctx = contexto_ssl or ssl.create_default_context()
        mensaje = armar_mensaje(cfg, destino, asunto, texto, html_cuerpo)
        if cfg.seguridad == "SSL":
            cliente = _SMTPFijoSSL(ip, cfg.host, cfg.puerto, local_hostname=NOMBRE_EHLO, timeout=TIMEOUT_SEG, context=ctx)
        else:
            cliente = _SMTPFijo(ip, cfg.host, cfg.puerto, local_hostname=NOMBRE_EHLO, timeout=TIMEOUT_SEG)
        with cliente:
            if cfg.seguridad == "STARTTLS":
                cliente.ehlo()
                if not cliente.has_extn("starttls"):
                    return ResultadoEnvio(
                        False, "El servidor no ofrece conexión cifrada (STARTTLS). Revise la seguridad y el puerto.",
                        "sin extension STARTTLS")
                cliente.starttls(context=ctx)
                cliente.ehlo()
            cliente.login(cfg.usuario, cfg.clave)
            cliente.send_message(mensaje, from_addr=cfg.remitente, to_addrs=[destino])
        return ResultadoEnvio(True, "Correo aceptado por el servidor.")
    except Exception as e:                      # noqa: BLE001 - cualquier fallo de envio se traduce a un resultado
        mensaje_claro, detalle = _traducir(e, cfg)
        return ResultadoEnvio(False, mensaje_claro, detalle)


def _traducir(e: Exception, cfg: ConfigSmtp) -> "tuple[str, str]":
    """Mensaje claro para el usuario y detalle tecnico corto (sin datos sensibles) de un fallo de envio."""
    detalle = f"{type(e).__name__}: {e}"[:300]
    if isinstance(e, _ServidorInterno):
        return "El servidor debe ser una dirección pública, no una interna.", "servidor resuelve a direccion interna"
    if isinstance(e, smtplib.SMTPAuthenticationError):
        return "El servidor rechazó el usuario o la clave. Revise las credenciales de la cuenta de correo.", detalle
    if isinstance(e, smtplib.SMTPSenderRefused):
        return (f"El servidor no aceptó el remitente «{cfg.remitente}». Normalmente debe ser la misma cuenta "
                "con la que se inicia sesión."), detalle
    if isinstance(e, smtplib.SMTPRecipientsRefused):
        return "El servidor rechazó la dirección de destino. Revise que esté bien escrita.", detalle
    if isinstance(e, smtplib.SMTPNotSupportedError):
        return "El servidor no admite la autenticación o el cifrado indicados. Revise la seguridad y el puerto.", detalle
    if isinstance(e, smtplib.SMTPServerDisconnected):
        return ("El servidor cerró la conexión. Revise el puerto y la seguridad "
                "(SSL normalmente va con el 465 y STARTTLS con el 587)."), detalle
    if isinstance(e, ssl.SSLCertVerificationError):
        return f"El certificado del servidor no es válido para «{cfg.host}». Revise el nombre del servidor.", detalle
    if isinstance(e, ssl.SSLError):
        return ("No se pudo establecer la conexión cifrada. Revise que la seguridad coincida con el puerto "
                "(SSL normalmente va con el 465 y STARTTLS con el 587)."), detalle
    if isinstance(e, socket.gaierror):
        return f"No se encontró el servidor «{cfg.host}». Revise el nombre.", detalle
    if isinstance(e, (TimeoutError, socket.timeout)):
        return "El servidor no respondió a tiempo. Revise el nombre del servidor y el puerto.", detalle
    if isinstance(e, ConnectionRefusedError):
        return f"El servidor rechazó la conexión en el puerto {cfg.puerto}. Revise el puerto.", detalle
    if isinstance(e, smtplib.SMTPResponseException):
        texto = e.smtp_error.decode(errors="replace") if isinstance(e.smtp_error, bytes) else str(e.smtp_error)
        return f"El servidor respondió {e.smtp_code}: {texto[:150]}", detalle
    if isinstance(e, smtplib.SMTPException):
        return "El servidor de correo no pudo completar el envío.", detalle
    if isinstance(e, OSError):
        return "No se pudo conectar con el servidor de correo. Revise el nombre y el puerto.", detalle
    return "No se pudo enviar el correo por un error inesperado.", detalle


def cuerpo_prueba(nombre_empresa: str, origen: str) -> "tuple[str, str, str]":
    """Asunto, texto y HTML FIJOS del correo de prueba. Solo se inserta el nombre de la empresa y el origen:
    el usuario no puede escribir el contenido (el boton de prueba no es un servicio de envio libre)."""
    via = ("por el servidor estándar de Nekoor" if origen == "CENTRAL"
           else "por el servidor de correo de su empresa")
    asunto = f"Prueba de correo — {nombre_empresa}"
    texto = (f"Hola,\n\nEste es un correo de prueba enviado desde Nekoor para la empresa {nombre_empresa}, {via}.\n\n"
             "Si lo está leyendo, la configuración funciona. Puede ignorar este mensaje.\n")
    cuerpo = (f"<p>Hola,</p><p>Este es un correo de prueba enviado desde <b>Nekoor</b> para la empresa "
              f"<b>{html.escape(nombre_empresa)}</b>, {via}.</p>"
              "<p>Si lo está leyendo, la configuración funciona. Puede ignorar este mensaje.</p>")
    return asunto, texto, cuerpo
