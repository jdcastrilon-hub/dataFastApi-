from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.auth import security
from app.core.auth.permisos import verificar_permiso
from app.database import get_db

from . import repository_correo, schema_correo, smtp

# Codigo del formulario en md_menu: el bloque «Correo de la empresa» vive en Administracion > Mi empresa
MENU_CODIGO = "ADM_EMP"

# Correo de cada empresa (Mi empresa). La empresa sale del token, nunca de un parametro.
router = APIRouter(
    prefix="/core/empresas/correo",
    tags=["Core - Correo de la empresa"])

# Correo estandar de Nekoor: mantenimiento de plataforma. Solo con la clave interna (X-Admin-Key, desde Postman);
# no lo llama el frontend ni hay sesion de usuario de por medio.
router_plataforma = APIRouter(
    prefix="/core/plataforma/correo",
    tags=["Core - Correo estandar de la plataforma"],
    dependencies=[Depends(security.verificar_clave_admin_interna)])


# ---------------------------------------------------------------- empresa

@router.get("", response_model=schema_correo.CorreoEmpresaRespuesta)
def obtener_correo_empresa(
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Correo de la empresa activa. Sin configuracion guardada devuelve los valores por defecto (usa el estandar de
    Nekoor). La clave NUNCA se devuelve, solo si ya hay una guardada."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "VER")
    return repository_correo.respuesta_empresa(db, contexto.id_emp)


@router.put("", response_model=schema_correo.CorreoEmpresaRespuesta)
def guardar_correo_empresa(
        obj: schema_correo.CorreoEmpresaGuardar,
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Guarda el correo de la empresa. `clave` vacia conserva la guardada. Cambiar los datos del servidor o la clave
    deja la configuracion sin verificar hasta una prueba exitosa."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "EDITAR")
    motivo = obj.motivo_invalido()
    if motivo:
        raise HTTPException(status_code=422, detail=motivo)
    repository_correo.guardar_empresa(db, contexto.id_emp, obj)
    return repository_correo.respuesta_empresa(db, contexto.id_emp)


@router.post("/probar", response_model=schema_correo.ResultadoPrueba)
def probar_correo_empresa(
        obj: schema_correo.ProbarCorreo,
        db: Session = Depends(get_db),
        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Envia un correo de prueba a la direccion indicada con lo que esta GUARDADO: por el servidor propio si la empresa
    lo tiene encendido, y si no por el estandar de Nekoor (solo cambia la cuenta de origen). Un fallo de envio no es un
    error de la API: llega como `ok=false` con el motivo. Contenido fijo, y con limite por hora."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "EDITAR")
    if repository_correo.pruebas_ultima_hora(db, contexto.id_emp) >= repository_correo.LIMITE_PRUEBAS_POR_HORA:
        raise HTTPException(status_code=429, detail=(
            f"Se alcanzó el límite de {repository_correo.LIMITE_PRUEBAS_POR_HORA} pruebas por hora. Intente más tarde."))

    destino = str(obj.destino)
    envio = repository_correo.resolver_envio(db, contexto.id_emp)
    if envio.config is None:
        return schema_correo.ResultadoPrueba(ok=False, origen=envio.origen, destino=destino, mensaje=envio.motivo or "")

    nombre_empresa, _ = repository_correo.get_datos_empresa(db, contexto.id_emp)
    asunto, texto, cuerpo = smtp.cuerpo_prueba(nombre_empresa, envio.origen or "CENTRAL")
    # El envio tiene un tiempo maximo corto (smtp.TIMEOUT_SEG), asi que retener la conexion a la base mientras se espera es aceptable
    resultado = smtp.enviar(envio.config, destino, asunto, texto, cuerpo, servidor_de_empresa=envio.origen == "PROPIO")
    verificado_en = repository_correo.registrar_prueba_empresa(
        db, contexto.id_emp, contexto.usuario.id_usuario, destino, envio.origen or "CENTRAL", resultado)

    mensaje = (f"Correo enviado a {destino} desde {envio.config.remitente}. Revise la bandeja de entrada y la carpeta de spam."
               if resultado.ok else resultado.mensaje)
    return schema_correo.ResultadoPrueba(
        ok=resultado.ok, origen=envio.origen, remitente=envio.config.remitente, destino=destino,
        mensaje=mensaje, verificado_en=verificado_en)


# ---------------------------------------------------------------- estandar de Nekoor (X-Admin-Key)

@router_plataforma.get("", response_model=schema_correo.CorreoPlataformaRespuesta)
def obtener_correo_plataforma(db: Session = Depends(get_db)):
    """Estandar de Nekoor, sin la clave."""
    return repository_correo.respuesta_plataforma(db)


@router_plataforma.put("", response_model=schema_correo.CorreoPlataformaRespuesta)
def guardar_correo_plataforma(obj: schema_correo.CorreoPlataformaGuardar, db: Session = Depends(get_db)):
    """Crea o actualiza el SMTP estandar de Nekoor (una sola fila). La clave se guarda cifrada; vacia conserva la anterior
    (obligatoria la primera vez). Cambiar cualquier dato de conexion lo deja sin verificar."""
    repository_correo.guardar_plataforma(db, obj)
    return repository_correo.respuesta_plataforma(db)


@router_plataforma.post("/probar", response_model=schema_correo.ResultadoPrueba)
def probar_correo_plataforma(obj: schema_correo.ProbarCorreo, db: Session = Depends(get_db)):
    """Envia una prueba por el estandar de Nekoor y, si sale bien, lo marca como verificado."""
    destino = str(obj.destino)
    envio = repository_correo.resolver_estandar(db)
    if envio.config is None:
        return schema_correo.ResultadoPrueba(ok=False, origen="CENTRAL", destino=destino, mensaje=envio.motivo or "")
    asunto, texto, cuerpo = smtp.cuerpo_prueba("Nekoor", "CENTRAL")
    resultado = smtp.enviar(envio.config, destino, asunto, texto, cuerpo, servidor_de_empresa=False)
    verificado_en = repository_correo.registrar_prueba_estandar(db, resultado)
    mensaje = (f"Correo enviado a {destino} desde {envio.config.remitente}." if resultado.ok else resultado.mensaje)
    return schema_correo.ResultadoPrueba(
        ok=resultado.ok, origen="CENTRAL", remitente=envio.config.remitente, destino=destino,
        mensaje=mensaje, verificado_en=verificado_en)
