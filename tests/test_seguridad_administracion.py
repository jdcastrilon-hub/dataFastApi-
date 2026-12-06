"""Primeras pruebas, sencillas a proposito: para ver como se arma una.

Cada prueba es una funcion cuyo nombre empieza por "test_". Pide por nombre las piezas que necesita
(empresa, api, crear_usuario...) y pytest se las entrega ya armadas.

Estructura de toda prueba:   1. PREPARAR el escenario   2. ACTUAR (llamar a la aplicacion)   3. VERIFICAR
"""
from datetime import datetime

AHORA = datetime.now().isoformat()
BITACORA = [{"operacion": "N", "usuario_mod": "prueba", "fecha_mod": AHORA}]


def cuerpo_rol(id_emp: int, codigo: str = "CAJ") -> dict:
    return {"idEmp": id_emp, "codigo": codigo, "nombre": "Cajero de prueba", "activo": True,
            "fechaMod": AHORA, "logs": BITACORA, "usuarios": []}


def test_sin_permiso_no_se_puede_crear_un_rol(empresa, api, crear_usuario):
    # 1. PREPARAR: un usuario de la empresa SIN ningun rol
    sin_rol = crear_usuario("sin_rol", [empresa.id_emp])

    # 2. ACTUAR: intenta crear un rol
    respuesta = api.post("/core/roles/save", como=(sin_rol, empresa.id_emp), json=cuerpo_rol(empresa.id_emp))

    # 3. VERIFICAR: la aplicacion lo rechaza
    assert respuesta.status_code == 403


def test_sin_permiso_si_puede_consultar_los_roles(empresa, api, crear_usuario):
    sin_rol = crear_usuario("sin_rol", [empresa.id_emp])

    respuesta = api.get("/core/roles/pagination", como=(sin_rol, empresa.id_emp))

    # Consultar no exige permiso de administracion (solo las escrituras)
    assert respuesta.status_code == 200


def test_con_permiso_si_se_puede_crear_un_rol(empresa, api, crear_usuario, dar_permiso):
    # 1. PREPARAR: un usuario con el rol Administrador, al que se le da el permiso de crear roles
    dar_permiso(empresa.id_rol_administrador, "ADM_ROL", "CREAR")
    administrador = crear_usuario("administrador", [empresa.id_emp], id_rol=empresa.id_rol_administrador)

    # 2. ACTUAR
    respuesta = api.post("/core/roles/save", como=(administrador, empresa.id_emp), json=cuerpo_rol(empresa.id_emp))

    # 3. VERIFICAR: se creo, y el rol quedo en SU empresa (no en otra)
    assert respuesta.status_code == 200, respuesta.text
    consulta = api.get("/core/roles/pagination", como=(administrador, empresa.id_emp), params={"texto": "CAJ"})
    assert [r["codigo"] for r in consulta.json()["content"]] == ["CAJ"]
