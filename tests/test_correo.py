"""Correo: adaptador SMTP, configuracion del correo de la empresa y boton «Probar correo».
Spec: docs/tecnica/specs/core/notificaciones.md (fase 1A)

No se envia nada real: un servidor SMTP local de captura (SSL y STARTTLS, con un certificado propio de pruebas)
recibe los correos. Las pruebas de la API usan la base de desarrollo dentro de la transaccion que se descarta.
"""
import base64
import datetime
import socket
import socketserver
import ssl
import threading
from dataclasses import dataclass, field
from email import message_from_bytes, policy
from functools import partial
from typing import List

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from sqlalchemy import text

from app.core import cifrado
from app.core.auth import security
from app.core.correo import schema_correo, smtp
from app.core.correo.smtp import ConfigSmtp

USUARIO, CLAVE = "sistema@ejemplo.com", "clave-secreta-123"


# ---------------------------------------------------------------------------
# Servidor SMTP de captura
# ---------------------------------------------------------------------------
class _Manejador(socketserver.StreamRequestHandler):
    timeout = 10

    def _decir(self, linea: str) -> None:
        self.wfile.write((linea + "\r\n").encode())
        self.wfile.flush()

    def handle(self) -> None:
        srv: "_ServidorSmtp" = self.server  # type: ignore[assignment]
        tls = srv.modo == "ssl"
        autenticado, remitente, destinos = False, None, []
        self._decir("220 captura ESMTP")
        while True:
            crudo = self.rfile.readline()
            if not crudo:
                return
            cmd = crudo.decode(errors="replace").strip()
            clave = cmd.upper()
            if clave.startswith("EHLO") or clave.startswith("HELO"):
                self._decir("250-captura")
                if srv.modo == "starttls" and not tls:
                    self._decir("250-STARTTLS")
                self._decir("250 AUTH PLAIN")
            elif clave == "STARTTLS":
                self._decir("220 listo para TLS")
                self.request = srv.ctx.wrap_socket(self.request, server_side=True)
                self.rfile = self.request.makefile("rb")
                self.wfile = self.request.makefile("wb")
                tls = True
            elif clave.startswith("AUTH PLAIN"):
                parte = cmd.split(" ", 2)
                datos = base64.b64decode(parte[2]).split(b"\0") if len(parte) > 2 else []
                if len(datos) == 3 and datos[1].decode() == USUARIO and datos[2].decode() == CLAVE:
                    autenticado = True
                    self._decir("235 autenticado")
                else:
                    self._decir("535 5.7.8 credenciales incorrectas")
            elif clave.startswith("MAIL FROM"):
                if not autenticado:
                    self._decir("530 autenticacion requerida")
                    continue
                remitente = cmd.split(":", 1)[1].strip().strip("<>").split(" ")[0].strip("<>")
                self._decir("250 ok")
            elif clave.startswith("RCPT TO"):
                destino = cmd.split(":", 1)[1].strip().strip("<>")
                if "rechazado" in destino:
                    self._decir("550 5.1.1 el buzon no existe")
                else:
                    destinos.append(destino)
                    self._decir("250 ok")
            elif clave == "DATA":
                self._decir("354 adelante")
                cuerpo = b""
                while True:
                    linea = self.rfile.readline()
                    if linea in (b".\r\n", b""):
                        break
                    cuerpo += linea
                srv.mensajes.append(Recibido(remitente=remitente, destinos=list(destinos), crudo=cuerpo))
                self._decir("250 aceptado")
            elif clave == "QUIT":
                self._decir("221 adios")
                return
            else:
                self._decir("250 ok")


@dataclass
class Recibido:
    remitente: str
    destinos: List[str]
    crudo: bytes

    @property
    def mensaje(self):
        return message_from_bytes(self.crudo, policy=policy.default)


class _ServidorSmtp(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, modo: str, ctx: ssl.SSLContext):
        super().__init__(("127.0.0.1", 0), _Manejador)
        self.modo, self.ctx = modo, ctx
        self.mensajes: List[Recibido] = []
        self.conexiones = 0

    def handle_error(self, request, client_address):
        pass        # un cliente que corta (p. ej. rechaza el certificado) es lo esperado en las pruebas: no ensuciar la salida

    def get_request(self):
        sock, direccion = super().get_request()
        self.conexiones += 1
        if self.modo == "ssl":
            sock = self.ctx.wrap_socket(sock, server_side=True)
        return sock, direccion


@dataclass
class Captura:
    servidor: _ServidorSmtp
    contexto_cliente: ssl.SSLContext
    modo: str = field(init=False)

    def __post_init__(self):
        self.modo = self.servidor.modo

    @property
    def puerto(self) -> int:
        return self.servidor.server_address[1]

    @property
    def mensajes(self) -> List[Recibido]:
        return self.servidor.mensajes

    def config(self, **cambios) -> ConfigSmtp:
        base = dict(host="localhost", puerto=self.puerto, seguridad="SSL" if self.modo == "ssl" else "STARTTLS",
                    usuario=USUARIO, clave=CLAVE, remitente=USUARIO, nombre_visible="Acme vía Nekoor",
                    reply_to="contacto@acme.com")
        return ConfigSmtp(**{**base, **cambios})


def _certificado(carpeta):
    llave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nombre = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    ahora = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(nombre).issuer_name(nombre).public_key(llave.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(ahora - datetime.timedelta(minutes=5)).not_valid_after(ahora + datetime.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(llave.public_key()), critical=False)
            .sign(llave, hashes.SHA256()))
    ruta_cert, ruta_llave = carpeta / "cert.pem", carpeta / "llave.pem"
    ruta_cert.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    ruta_llave.write_bytes(llave.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()))
    return ruta_cert, ruta_llave


@pytest.fixture
def crear_captura(tmp_path):
    abiertos = []

    def _crear(modo: str = "ssl") -> Captura:
        ruta_cert, ruta_llave = _certificado(tmp_path)
        ctx_servidor = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx_servidor.load_cert_chain(ruta_cert, ruta_llave)
        ctx_cliente = ssl.create_default_context(cafile=str(ruta_cert))
        ctx_cliente.verify_flags &= ~ssl.VERIFY_X509_STRICT
        servidor = _ServidorSmtp(modo, ctx_servidor)
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        abiertos.append(servidor)
        return Captura(servidor, ctx_cliente)

    yield _crear
    for s in abiertos:
        s.shutdown()
        s.server_close()


def _enviar(captura: Captura, cfg: ConfigSmtp, destino: str = "cliente@correo.com"):
    return smtp.enviar(cfg, destino, "Asunto de prueba", "Texto", "<p>Texto</p>",
                       servidor_de_empresa=False, contexto_ssl=captura.contexto_cliente)


# ---------------------------------------------------------------------------
# Adaptador SMTP
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("modo", ["ssl", "starttls"])
def test_envia_con_ssl_y_con_starttls(crear_captura, modo):
    captura = crear_captura(modo)
    resultado = _enviar(captura, captura.config())
    assert resultado.ok, resultado.detalle
    assert len(captura.mensajes) == 1
    recibido = captura.mensajes[0]
    assert recibido.remitente == USUARIO and recibido.destinos == ["cliente@correo.com"]
    m = recibido.mensaje
    assert m["Subject"] == "Asunto de prueba"
    assert m["Reply-To"] == "contacto@acme.com"
    assert "Acme vía Nekoor" in str(m["From"]) and USUARIO in str(m["From"])
    assert m.get_body(("html",)) is not None and m.get_body(("plain",)) is not None


def test_clave_incorrecta_se_explica_sin_mostrar_la_clave(crear_captura):
    captura = crear_captura()
    resultado = _enviar(captura, captura.config(clave="otra-clave"))
    assert not resultado.ok
    assert "usuario o la clave" in resultado.mensaje
    assert "otra-clave" not in resultado.mensaje and "otra-clave" not in (resultado.detalle or "")
    assert captura.mensajes == []


def test_destino_rechazado_se_explica(crear_captura):
    captura = crear_captura()
    resultado = _enviar(captura, captura.config(), destino="rechazado@correo.com")
    assert not resultado.ok and "dirección de destino" in resultado.mensaje


def test_servidor_que_no_escucha_se_explica():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto_libre = s.getsockname()[1]
    cfg = ConfigSmtp(host="localhost", puerto=puerto_libre, seguridad="SSL", usuario="u", clave="c",
                     remitente="u@ejemplo.com", nombre_visible="X")
    resultado = smtp.enviar(cfg, "a@correo.com", "A", "T", servidor_de_empresa=False)
    assert not resultado.ok and "rechazó la conexión" in resultado.mensaje


def test_certificado_no_confiable_se_rechaza(crear_captura):
    """Sin inyectar el certificado de prueba, el certificado propio del servidor NO se acepta."""
    captura = crear_captura("ssl")
    resultado = smtp.enviar(captura.config(), "a@correo.com", "A", "T", servidor_de_empresa=False)
    assert not resultado.ok and "certificado" in resultado.mensaje
    assert captura.mensajes == []


def test_seguridad_que_no_coincide_con_el_servidor_falla_con_mensaje_claro(crear_captura):
    captura = crear_captura("starttls")
    resultado = _enviar(captura, captura.config(seguridad="SSL"))
    assert not resultado.ok and resultado.mensaje


def test_nombre_visible_con_tildes_y_enie(crear_captura):
    captura = crear_captura()
    assert _enviar(captura, captura.config(nombre_visible="Cigüeña Ñandú vía Nekoor")).ok
    assert "Cigüeña Ñandú vía Nekoor" in str(captura.mensajes[0].mensaje["From"])


# ---------------------------------------------------------------------------
# Seguridad del servidor que escribe la empresa
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("host,puerto", [
    ("smtp.suempresa.com", 25),           # el 25 nunca
    ("smtp.suempresa.com", 22),
    ("localhost", 587),
    ("127.0.0.1", 587),
    ("10.0.0.5", 587),
    ("192.168.1.10", 465),
    ("169.254.169.254", 587),
    ("postgres", 587),                    # nombre interno de un servicio, sin punto
    ("servidor.internal", 587),
    ("equipo.local", 587),
    ("host con espacios.com", 587),
])
def test_servidor_propio_no_permitido(host, puerto):
    assert smtp.validar_servidor_propio(host, puerto)


@pytest.mark.parametrize("host,puerto", [("smtp.hostinger.com", 465), ("smtp.suempresa.com", 587), ("mail.ejemplo.co", 2525), ("8.8.8.8", 587)])
def test_servidor_propio_permitido(host, puerto):
    assert smtp.validar_servidor_propio(host, puerto) is None


def test_servidor_de_empresa_interno_no_llega_a_conectarse(crear_captura):
    captura = crear_captura()
    resultado = smtp.enviar(captura.config(), "a@correo.com", "A", "T", servidor_de_empresa=True,
                            contexto_ssl=captura.contexto_cliente)
    assert not resultado.ok
    assert captura.servidor.conexiones == 0     # ni siquiera se abrio la conexion


def test_nombre_publico_que_resuelve_a_direccion_interna_se_rechaza(monkeypatch):
    monkeypatch.setattr(smtp.socket, "getaddrinfo",
                        lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.1.2.3", 587))])
    cfg = ConfigSmtp(host="smtp.ejemplo.com", puerto=587, seguridad="STARTTLS", usuario="u", clave="c",
                     remitente="u@ejemplo.com", nombre_visible="X")
    resultado = smtp.enviar(cfg, "a@correo.com", "A", "T", servidor_de_empresa=True)
    assert not resultado.ok and "pública" in resultado.mensaje


def test_el_contenido_de_la_prueba_es_fijo_y_escapa_el_nombre():
    asunto, texto, cuerpo = smtp.cuerpo_prueba("<script>x</script> SAS", "PROPIO")
    assert "<script>" not in cuerpo and "&lt;script&gt;" in cuerpo
    assert "servidor de correo de su empresa" in texto
    assert "servidor estándar de Nekoor" in smtp.cuerpo_prueba("Acme", "CENTRAL")[1]


# ---------------------------------------------------------------------------
# API: configuracion y prueba
# ---------------------------------------------------------------------------
@pytest.fixture
def conectar_captura(monkeypatch, crear_captura):
    """Hace que la API envie al servidor de captura: confia en su certificado y deja pasar el servidor local
    (el codigo real exige un servidor publico; aqui no hay otro)."""
    captura = crear_captura("ssl")
    original = smtp.enviar
    monkeypatch.setattr(smtp, "enviar", lambda cfg, *a, **k: original(
        cfg, *a, **{**k, "servidor_de_empresa": False, "contexto_ssl": captura.contexto_cliente}))
    monkeypatch.setattr(schema_correo, "validar_servidor_propio", lambda host, puerto: None)
    return captura


def _como(empresa):
    return (empresa.id_superadmin, empresa.id_emp)


def _estandar(api, db, captura, **cambios):
    cuerpo = {"host": "localhost", "puerto": captura.puerto, "seguridad": "SSL", "usuario": USUARIO, "clave": CLAVE,
              "remitente": USUARIO, "nombreVisible": "Nekoor", "activo": True, **cambios}
    r = api.cliente.put("/core/plataforma/correo", headers={"x-admin-key": security.CLAVE_ADMIN_INTERNA}, json=cuerpo)
    db.expunge_all()
    return r


def _propio(captura, **cambios):
    return {"usarPropio": True, "nombreVisible": "Acme SAS", "correoRespuesta": "contacto@acme.com",
            "host": "localhost", "puerto": captura.puerto, "seguridad": "SSL", "usuario": USUARIO, "clave": CLAVE,
            "remitente": USUARIO, **cambios}


def test_sin_configuracion_devuelve_valores_por_defecto(api, empresa):
    r = api.get("/core/empresas/correo", _como(empresa))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["usarPropio"] is False and d["tieneClave"] is False and d["verificadoEn"] is None
    assert d["nombreEmpresa"] == "Empresa de prueba" and d["correoEmpresa"] == "prueba@ejemplo.test"
    assert "clave" not in d and "claveCifrada" not in d


def test_probar_sin_estandar_configurado_lo_explica_sin_fallar(api, empresa):
    r = api.post("/core/empresas/correo/probar", _como(empresa), json={"destino": "yo@correo.com"})
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is False and "no está configurado" in r.json()["mensaje"]


def test_estandar_primera_vez_exige_clave(api, db, conectar_captura):
    r = _estandar(api, db, conectar_captura, clave=None)
    assert r.status_code == 400 and "clave" in r.text.lower()


def test_estandar_solo_con_la_clave_interna(api, empresa):
    sin_clave = api.cliente.get("/core/plataforma/correo")
    assert sin_clave.status_code == 422
    mala = api.cliente.get("/core/plataforma/correo", headers={"x-admin-key": "no-es-la-clave"})
    assert mala.status_code == 403
    # una sesion de usuario normal tampoco sirve
    como_usuario = api.get("/core/plataforma/correo", _como(empresa))
    assert como_usuario.status_code in (403, 422)


def test_estandar_se_guarda_cifrado_y_no_se_devuelve(api, db, conectar_captura):
    r = _estandar(api, db, conectar_captura)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["configurado"] and d["tieneClave"] and d["verificadoEn"] is None
    assert "clave" not in d and CLAVE not in r.text
    guardada = db.execute(text("SELECT clave_cifrada FROM md_plataforma_mail")).scalar()
    assert guardada != CLAVE and CLAVE not in guardada
    assert cifrado.descifrar_json(guardada)["clave"] == CLAVE
    # clave vacia = conservar la anterior
    assert _estandar(api, db, conectar_captura, clave="").json()["tieneClave"] is True
    assert cifrado.descifrar_json(db.execute(text("SELECT clave_cifrada FROM md_plataforma_mail")).scalar())["clave"] == CLAVE


def test_prueba_sin_servidor_propio_sale_por_el_estandar(api, db, empresa, conectar_captura):
    assert _estandar(api, db, conectar_captura).status_code == 200
    r = api.post("/core/empresas/correo/probar", _como(empresa), json={"destino": "yo@correo.com"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ok"] and d["origen"] == "CENTRAL" and d["remitente"] == USUARIO and d["verificadoEn"]
    m = conectar_captura.mensajes[0].mensaje
    assert "Empresa de prueba vía Nekoor" in str(m["From"])
    assert m["Reply-To"] == "prueba@ejemplo.test"                # el correo de la empresa en md_empresas
    assert "estándar" in m.get_body(("plain",)).get_content()
    assert db.execute(text("SELECT origen, ok, destino FROM t_correo_prueba WHERE id_emp = :e"), {"e": empresa.id_emp}).all() \
        == [("CENTRAL", True, "yo@correo.com")]
    assert db.execute(text("SELECT verificado_en FROM md_plataforma_mail")).scalar() is not None


def test_prueba_con_servidor_propio_solo_cambia_la_cuenta_de_origen(api, db, empresa, conectar_captura):
    r = api.put("/core/empresas/correo", _como(empresa), json=_propio(conectar_captura))
    assert r.status_code == 200, r.text
    assert r.json()["usarPropio"] and r.json()["tieneClave"] and r.json()["verificadoEn"] is None
    assert CLAVE not in r.text

    r = api.post("/core/empresas/correo/probar", _como(empresa), json={"destino": "yo@correo.com"})
    d = r.json()
    assert r.status_code == 200 and d["ok"] and d["origen"] == "PROPIO" and d["verificadoEn"], r.text
    m = conectar_captura.mensajes[0].mensaje
    assert "Acme SAS" in str(m["From"]) and "vía Nekoor" not in str(m["From"])
    assert m["Reply-To"] == "contacto@acme.com"
    assert api.get("/core/empresas/correo", _como(empresa)).json()["verificadoEn"] is not None


def test_cambiar_el_servidor_o_la_clave_quita_la_verificacion(api, db, empresa, conectar_captura):
    api.put("/core/empresas/correo", _como(empresa), json=_propio(conectar_captura))
    api.post("/core/empresas/correo/probar", _como(empresa), json={"destino": "yo@correo.com"})
    # solo cambia el nombre visible: sigue verificado y la clave se conserva (vacia)
    r = api.put("/core/empresas/correo", _como(empresa), json=_propio(conectar_captura, nombreVisible="Otro nombre", clave=""))
    assert r.json()["verificadoEn"] is not None and r.json()["tieneClave"] is True
    # cambia el usuario: queda sin verificar
    r = api.put("/core/empresas/correo", _como(empresa), json=_propio(conectar_captura, usuario="otro@ejemplo.com", clave=""))
    assert r.json()["verificadoEn"] is None


def test_prueba_fallida_deja_sin_verificar_y_guarda_el_motivo(api, db, empresa, conectar_captura):
    api.put("/core/empresas/correo", _como(empresa), json=_propio(conectar_captura, clave="clave-equivocada"))
    r = api.post("/core/empresas/correo/probar", _como(empresa), json={"destino": "yo@correo.com"})
    assert r.status_code == 200 and r.json()["ok"] is False and "usuario o la clave" in r.json()["mensaje"]
    d = api.get("/core/empresas/correo", _como(empresa)).json()
    assert d["verificadoEn"] is None and d["ultimoError"]
    assert "clave-equivocada" not in d["ultimoError"]
    assert db.execute(text("SELECT ok FROM t_correo_prueba WHERE id_emp = :e"), {"e": empresa.id_emp}).scalar() is False


def test_apagar_el_propio_conserva_lo_configurado_y_usa_el_estandar(api, db, empresa, conectar_captura):
    _estandar(api, db, conectar_captura)
    api.put("/core/empresas/correo", _como(empresa), json=_propio(conectar_captura))
    r = api.put("/core/empresas/correo", _como(empresa), json={"usarPropio": False, "nombreVisible": "Acme SAS"})
    assert r.status_code == 200 and r.json()["usarPropio"] is False
    assert r.json()["host"] == "localhost" and r.json()["tieneClave"] is True
    assert api.post("/core/empresas/correo/probar", _como(empresa), json={"destino": "yo@correo.com"}).json()["origen"] == "CENTRAL"


def test_propio_exige_clave_la_primera_vez(api, empresa, conectar_captura):
    r = api.put("/core/empresas/correo", _como(empresa), json=_propio(conectar_captura, clave=None))
    assert r.status_code == 400 and "clave" in r.text.lower()


def test_propio_incompleto_se_rechaza(api, empresa):
    r = api.put("/core/empresas/correo", _como(empresa), json={"usarPropio": True, "host": "smtp.suempresa.com"})
    assert r.status_code == 422


@pytest.mark.parametrize("cambios", [
    {"host": "localhost"}, {"host": "10.0.0.5"}, {"host": "postgres"}, {"puerto": 25}, {"puerto": 5432},
])
def test_propio_apuntando_a_un_lugar_no_permitido_se_rechaza(api, empresa, cambios):
    cuerpo = {"usarPropio": True, "host": "smtp.suempresa.com", "puerto": 587, "seguridad": "STARTTLS",
              "usuario": "u@suempresa.com", "clave": "x", "remitente": "u@suempresa.com", **cambios}
    r = api.put("/core/empresas/correo", _como(empresa), json=cuerpo)
    assert r.status_code == 422, r.text


def test_destino_invalido_se_rechaza(api, empresa):
    for destino in ("no-es-un-correo", "", "a@b"):
        assert api.post("/core/empresas/correo/probar", _como(empresa), json={"destino": destino}).status_code == 422


def test_limite_de_pruebas_por_hora(api, db, empresa, conectar_captura):
    _estandar(api, db, conectar_captura)
    for _ in range(10):
        db.execute(text("INSERT INTO t_correo_prueba (id_emp, id_usuario, destino, origen, ok) VALUES (:e, :u, 'a@correo.com', 'CENTRAL', true)"),
                   {"e": empresa.id_emp, "u": empresa.id_superadmin})
    r = api.post("/core/empresas/correo/probar", _como(empresa), json={"destino": "yo@correo.com"})
    assert r.status_code == 429
    assert conectar_captura.mensajes == []               # no se envio nada
    # una prueba de hace mas de una hora no cuenta
    db.execute(text("UPDATE t_correo_prueba SET fecha = now() - interval '2 hours' WHERE id_emp = :e"), {"e": empresa.id_emp})
    assert api.post("/core/empresas/correo/probar", _como(empresa), json={"destino": "yo@correo.com"}).status_code == 200


def test_sin_permiso_no_ve_ni_edita_ni_prueba(api, empresa, crear_usuario):
    sin_permiso = (crear_usuario("sin_permiso_correo", [empresa.id_emp]), empresa.id_emp)
    assert api.get("/core/empresas/correo", sin_permiso).status_code == 403
    assert api.put("/core/empresas/correo", sin_permiso, json={"usarPropio": False}).status_code == 403
    assert api.post("/core/empresas/correo/probar", sin_permiso, json={"destino": "yo@correo.com"}).status_code == 403


def test_solo_ve_el_correo_de_su_empresa(api, db, empresa, conectar_captura):
    api.put("/core/empresas/correo", _como(empresa), json=_propio(conectar_captura))
    # la empresa 1 (otra) no ve nada de esa configuracion
    otra = db.execute(text("SELECT id_emp FROM md_empresas WHERE id_emp <> :e ORDER BY id_emp LIMIT 1"), {"e": empresa.id_emp}).scalar()
    fila = db.execute(text("SELECT count(*) FROM md_empresa_mail WHERE id_emp = :o"), {"o": otra}).scalar()
    assert fila == 0
    assert api.get("/core/empresas/correo", _como(empresa)).json()["usarPropio"] is True


def test_un_error_de_validacion_no_devuelve_la_clave_escrita(api, empresa):
    cuerpo = {"usarPropio": True, "host": "localhost", "puerto": 587, "seguridad": "STARTTLS",
              "usuario": "u@suempresa.com", "clave": "clave-que-no-debe-volver", "remitente": "u@suempresa.com"}
    r = api.put("/core/empresas/correo", _como(empresa), json=cuerpo)
    assert r.status_code == 422
    assert "clave-que-no-debe-volver" not in r.text
