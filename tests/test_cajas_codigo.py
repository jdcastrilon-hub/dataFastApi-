"""El codigo de caja lo genera el sistema por empresa (01, 02, 03...) y no cambia al editar.
Spec: docs/tecnica/specs/core/autonumeracion-catalogos.md"""
import importlib.util
from pathlib import Path

from sqlalchemy import text

_RUTA_MIGRACION = Path(__file__).parent.parent / "alembic" / "versions" / "d4a7c1e9b352_cajas_sembrar_numerador.py"


def _migracion():
    spec = importlib.util.spec_from_file_location("migracion_cajas", _RUTA_MIGRACION)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _caja(empresa, nombre: str, **cambios) -> dict:
    # Lo que manda el formulario al crear una caja sin POS: sin codigo
    datos = {"idEmp": empresa.id_emp, "idSucursal": empresa.id_sucursal, "nomCaja": nombre, "cajaPos": False,
             "status": True, "idCliente": 0, "idBodega": 0, "idEstado": 0, "documento": "FAC",
             "fechaMod": "2026-12-10T10:00:00", "logs": [], "usuarios": []}
    return {**datos, **cambios}


def _crear(api, empresa, nombre: str, **cambios) -> None:
    respuesta = api.post("/comercial/cajas/save", (empresa.id_superadmin, empresa.id_emp),
                         json=_caja(empresa, nombre, **cambios))
    assert respuesta.status_code == 200, respuesta.text


def _codigo(db, empresa, nombre: str) -> str:
    return db.execute(text("SELECT cod_caja FROM m_cajas WHERE id_emp = :e AND nom_caja = :n"),
                      {"e": empresa.id_emp, "n": nombre}).scalar_one()


def test_dos_cajas_seguidas_reciben_codigos_consecutivos(db, api, empresa):
    _crear(api, empresa, "Caja General")
    _crear(api, empresa, "Caja Dos", codCaja=None)  # tras resetForm el formulario manda null

    assert [_codigo(db, empresa, n) for n in ("Caja General", "Caja Dos")] == ["01", "02"]


def test_editar_no_cambia_el_codigo(db, api, empresa):
    _crear(api, empresa, "Caja General")
    id_caja = db.execute(text("SELECT id FROM m_cajas WHERE id_emp = :e AND nom_caja = 'Caja General'"),
                         {"e": empresa.id_emp}).scalar_one()

    respuesta = api.put(f"/comercial/cajas/edit/{id_caja}", (empresa.id_superadmin, empresa.id_emp),
                        json=_caja(empresa, "Caja Principal", codCaja="99"))

    assert respuesta.status_code == 200, respuesta.text
    assert _codigo(db, empresa, "Caja Principal") == "01"


def test_sin_consecutivo_se_respeta_el_codigo_recibido(db, api, empresa):
    db.execute(text("INSERT INTO md_numeradores (id_emp, codigo, ultimo_valor, requiere_consecutivo, prefijo, longitud) "
                    "VALUES (:e, 'CAJA', 0, false, '', 6)"), {"e": empresa.id_emp})

    _crear(api, empresa, "Caja Manual", codCaja="MAN-1")

    assert _codigo(db, empresa, "Caja Manual") == "MAN-1"


def test_la_migracion_sigue_desde_el_mayor_codigo_numerico_existente(db, api, empresa):
    # Cajas de antes del cambio: codigos escritos a mano, numericos y de texto, en la misma sucursal
    for codigo in ("01", "03", "Caj001", "General"):
        db.execute(text("""
            INSERT INTO m_cajas (id_emp, id_sucursal_emp, cod_caja, nom_caja, cajapos, status,
                                 id_cliente, id_bodega, id_estado, documento, fecha_mod)
            VALUES (:e, :s, :c, :c, false, true, 0, 0, 0, 'FAC', now())"""),
                   {"e": empresa.id_emp, "s": empresa.id_sucursal, "c": codigo})

    _migracion().aplicar(db.connection())
    _crear(api, empresa, "Caja Nueva")

    assert _codigo(db, empresa, "Caja Nueva") == "04"
