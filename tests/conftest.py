"""Base de las pruebas: piezas reutilizables ("fixtures") que cualquier prueba puede pedir por su nombre.

Idea central: las pruebas corren contra la base de desarrollo REAL (así prueban tambien los
procedimientos y triggers), pero dentro de una transaccion que se DESCARTA al terminar cada prueba.
Nada de lo que una prueba cree o cambie queda guardado.

Orden en que se arman las piezas, de lo mas basico a lo mas completo:

    db  ->  api  ->  empresa  ->  crear_usuario / dar_permiso
"""
import secrets
from dataclasses import dataclass
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.auth import security
from app.database import SessionLocal, get_db
from app.main import app


# ---------------------------------------------------------------------------
# 1. db: la conexion a la base, con la transaccion que se descarta
# ---------------------------------------------------------------------------
@pytest.fixture
def db():
    sesion = SessionLocal()
    # La aplicacion llama db.commit() para guardar. Aqui "commit" solo ENVIA los cambios a la base
    # (flush) pero no los confirma: asi se ven dentro de la prueba y luego se descartan.
    sesion.commit = sesion.flush
    yield sesion
    sesion.rollback()
    sesion.close()


# ---------------------------------------------------------------------------
# 2. api: llamar a las rutas de la aplicacion como si fuera el navegador
# ---------------------------------------------------------------------------
class Api:
    """Hace peticiones HTTP a la aplicacion. Se indica QUIEN llama con como=(id_usuario, id_empresa):
    la prueba fabrica su propia credencial, no hace falta iniciar sesion."""

    def __init__(self, cliente: TestClient, db):
        self.cliente = cliente
        self.db = db

    def llamar(self, metodo: str, url: str, como: tuple[int, int], **kw):
        id_usuario, id_emp = como
        cabeceras = {"Authorization": "Bearer " + security.crear_token_acceso(id_usuario, id_emp)}
        # Cada peticion va en un "punto de guardado": si la aplicacion responde con error, se deshace
        # solo esa peticion y la prueba puede seguir usando la misma transaccion.
        punto = self.db.begin_nested()
        respuesta = self.cliente.request(metodo, url, headers=cabeceras, **kw)
        if respuesta.status_code < 400 and punto.is_active:
            punto.commit()
        else:
            punto.rollback()
        self.db.expunge_all()  # fuerza a leer de nuevo lo que la peticion haya cambiado
        return respuesta

    def get(self, url, como, **kw):
        return self.llamar("GET", url, como, **kw)

    def post(self, url, como, **kw):
        return self.llamar("POST", url, como, **kw)

    def put(self, url, como, **kw):
        return self.llamar("PUT", url, como, **kw)

    def delete(self, url, como, **kw):
        return self.llamar("DELETE", url, como, **kw)


@pytest.fixture
def api(db):
    app.dependency_overrides[get_db] = lambda: db  # la aplicacion usa NUESTRA conexion
    yield Api(TestClient(app, raise_server_exceptions=False), db)
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 3. empresa: una empresa nueva y limpia para cada prueba
# ---------------------------------------------------------------------------
@dataclass
class Empresa:
    id_emp: int
    id_superadmin: int      # su usuario superadministrador (tiene todos los permisos)
    id_sucursal: int
    id_rol_administrador: int


@pytest.fixture
def crear_usuario(db):
    """Devuelve una funcion que crea un usuario de prueba con su persona, ligado a las empresas dadas."""

    def _crear(nombre: str, empresas: list[int], id_rol: int | None = None) -> int:
        uno = lambda sql, **p: db.execute(text(sql), p).scalar()
        personas = {
            e: uno("""INSERT INTO m_personas (id_emp, id_tipodoc, cod_tit, nombres, apellidos, nombre_completo,
                                              id_ciudad, tipo_persona, sexo, fecha_mod, logs)
                      SELECT :e, id_tipodoc, :d, 'Prueba', :n, :n, id_ciudad, 'N', 'M', now(), '[]'
                      FROM m_personas LIMIT 1 RETURNING id_persona""", e=e, d=f"DOC-{nombre}", n=nombre)
            for e in empresas
        }
        id_usuario = uno("""INSERT INTO md_usuarios (usuario, clave, id_persona, nom_usuario, activo, fecha_mod, logs)
                            VALUES (:n, :c, :p, :n, true, now(), '[]') RETURNING id_usuario""",
                         n=nombre, c=security.obtener_password_hash(secrets.token_urlsafe(12)), p=personas[empresas[0]])
        for e in empresas:
            db.execute(text("INSERT INTO md_empresaxuser (id_usuario, id_emp, activo, id_persona) VALUES (:u, :e, true, :p)"),
                       {"u": id_usuario, "e": e, "p": personas[e]})
        if id_rol:
            db.execute(text("INSERT INTO md_usuarioxrol (id_usuario, id_rol) VALUES (:u, :r)"), {"u": id_usuario, "r": id_rol})
        return id_usuario

    return _crear


@pytest.fixture
def empresa(db, api, crear_usuario) -> Empresa:
    """Crea una empresa completa con el mismo alta que usa la plataforma (rol superadmin, rol
    Administrador vacio, catalogos base, una sucursal). Es el punto de partida de casi toda prueba."""
    uno = lambda sql, **p: db.execute(text(sql), p).scalar()

    # El alta recibe el usuario del superadministrador, que ya debe existir
    id_super = crear_usuario(f"su_{secrets.token_hex(3)}", [1])
    usuario = uno("SELECT usuario FROM md_usuarios WHERE id_usuario = :u", u=id_super)
    respuesta = api.cliente.post(
        "/core/empresas/save",
        headers={"x-admin-key": security.CLAVE_ADMIN_INTERNA},
        json={"nomEmp": "Empresa de prueba", "razonSocial": "Empresa de prueba SAS", "codDoc": "NIT",
              "nit": f"9{secrets.randbelow(10**8):08d}-1", "direccion": "Calle 1",
              "codCiudad": uno("SELECT cod_ciudad FROM md_empresas WHERE id_emp = 1"),
              "telefono": "3000000000", "correo": "prueba@ejemplo.test", "usuario": usuario})
    assert respuesta.status_code == 200, respuesta.text
    db.expunge_all()

    id_emp = respuesta.json()["data"]["idEmp"]
    return Empresa(
        id_emp=id_emp,
        id_superadmin=id_super,
        id_sucursal=uno("SELECT id FROM m_sucursales WHERE id_emp = :e ORDER BY id LIMIT 1", e=id_emp),
        id_rol_administrador=uno("SELECT id_rol FROM md_rol WHERE id_emp = :e AND nombre = 'Administrador'", e=id_emp),
    )


# ---------------------------------------------------------------------------
# 4. dar_permiso: otorgar una accion de una pantalla a un rol
# ---------------------------------------------------------------------------
@pytest.fixture
def dar_permiso(db):
    def _dar(id_rol: int, menu: str, accion: str) -> None:
        db.execute(text("""
            INSERT INTO md_rol_permiso (id_rol, id_menu_permiso)
            SELECT :r, mp.id_menu_permiso
            FROM md_menu_permisos mp
            JOIN md_menu m ON m.id_menu = mp.id_menu
            JOIN md_permisos p ON p.id_permiso = mp.id_permiso
            WHERE m.codigo = :m AND p.codigo = :a"""), {"r": id_rol, "m": menu, "a": accion})
    return _dar
