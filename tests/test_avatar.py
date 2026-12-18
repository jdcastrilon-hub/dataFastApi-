"""El gato del usuario: cada quien guarda el suyo, solo de la lista, sin alterar la fecha de modificacion."""
from sqlalchemy import text

URL = "/core/usuarios/mi-avatar"


def _fila(db, id_usuario):
    return db.execute(text("select avatar, fecha_mod from md_usuarios where id_usuario = :u"),
                      {"u": id_usuario}).one()


def test_el_usuario_escoge_su_gato_y_no_cambia_el_de_otro(api, db, empresa, crear_usuario):
    yo = (empresa.id_superadmin, empresa.id_emp)
    otro = crear_usuario("otro", [empresa.id_emp])
    assert api.get(URL, yo).json() == {"avatar": None}
    fecha_antes = _fila(db, empresa.id_superadmin).fecha_mod

    r = api.put(URL, yo, json={"avatar": "naranja"})

    assert r.status_code == 200, r.text
    assert api.get(URL, yo).json() == {"avatar": "naranja"}
    assert _fila(db, empresa.id_superadmin).fecha_mod == fecha_antes
    assert _fila(db, otro).avatar is None


def test_solo_se_aceptan_los_gatos_de_la_lista(api, db, empresa):
    yo = (empresa.id_superadmin, empresa.id_emp)

    r = api.put(URL, yo, json={"avatar": "../../config.js"})

    assert r.status_code == 422, r.text
    assert _fila(db, empresa.id_superadmin).avatar is None
