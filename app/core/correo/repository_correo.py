import datetime
from dataclasses import dataclass
from typing import Optional, Tuple

from fastapi import HTTPException
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.core.cifrado import cifrar_json, descifrar_json

from . import schema_correo as schemas
from .model_correo import CorreoPrueba, EmpresaMail, PlataformaMail
from .smtp import ConfigSmtp, ResultadoEnvio

# Pruebas de envio permitidas por empresa en la ultima hora (el boton no es un servicio de envio libre)
LIMITE_PRUEBAS_POR_HORA = 10


@dataclass
class EnvioResuelto:
    """Con que servidor y que remitente saldra un correo de una empresa. `config` es None si no se puede enviar,
    y `motivo` explica por que."""
    origen: Optional[str]                    # CENTRAL | PROPIO
    config: Optional[ConfigSmtp] = None
    motivo: Optional[str] = None


# ---------------------------------------------------------------- lectura

def get_plataforma(db: Session) -> Optional[PlataformaMail]:
    return db.get(PlataformaMail, 1)


def get_empresa_mail(db: Session, id_emp: int) -> Optional[EmpresaMail]:
    return db.get(EmpresaMail, id_emp)


def get_datos_empresa(db: Session, id_emp: int) -> Tuple[str, str]:
    """(nombre, correo) de la empresa, de md_empresas."""
    fila = db.execute(text("SELECT nom_emp, correo FROM md_empresas WHERE id_emp = :e"), {"e": id_emp}).first()
    if fila is None:
        raise HTTPException(status_code=404, detail="Empresa no encontrada")
    return (fila[0] or "").strip(), (fila[1] or "").strip()


def respuesta_plataforma(db: Session) -> schemas.CorreoPlataformaRespuesta:
    fila = get_plataforma(db)
    if fila is None:
        return schemas.CorreoPlataformaRespuesta()
    return schemas.CorreoPlataformaRespuesta(
        configurado=True, host=fila.host, puerto=fila.puerto, seguridad=fila.seguridad, usuario=fila.usuario,
        tiene_clave=bool(fila.clave_cifrada), remitente=fila.remitente, nombre_visible=fila.nombre_visible,
        activo=fila.activo, verificado_en=fila.verificado_en, ultimo_error=fila.ultimo_error)


def respuesta_empresa(db: Session, id_emp: int) -> schemas.CorreoEmpresaRespuesta:
    """Lo que ve la pantalla. Sin fila devuelve los valores por defecto (usa el estandar). La clave nunca sale."""
    nombre_empresa, correo_empresa = get_datos_empresa(db, id_emp)
    estandar = get_plataforma(db)
    comunes = dict(
        nombre_empresa=nombre_empresa, correo_empresa=correo_empresa,
        estandar_configurado=bool(estandar and estandar.activo),
        remitente_estandar=estandar.remitente if estandar and estandar.activo else None)
    fila = get_empresa_mail(db, id_emp)
    if fila is None:
        return schemas.CorreoEmpresaRespuesta(**comunes)
    return schemas.CorreoEmpresaRespuesta(
        usar_propio=fila.usar_propio, nombre_visible=fila.nombre_visible, correo_respuesta=fila.correo_respuesta,
        copia_oculta=fila.copia_oculta, host=fila.host, puerto=fila.puerto, seguridad=fila.seguridad,
        usuario=fila.usuario, remitente=fila.remitente, tiene_clave=fila.tiene_clave,
        verificado_en=fila.verificado_en, ultimo_error=fila.ultimo_error, **comunes)


# ---------------------------------------------------------------- escritura

def guardar_plataforma(db: Session, obj: schemas.CorreoPlataformaGuardar) -> None:
    fila = get_plataforma(db)
    nueva = fila is None
    if nueva:
        if not obj.clave:
            raise HTTPException(status_code=400, detail="La clave de la cuenta es obligatoria la primera vez.")
        fila = PlataformaMail(id=1)
        db.add(fila)
    cambio = nueva or bool(obj.clave) or any(
        getattr(fila, c) != v for c, v in (("host", obj.host), ("puerto", obj.puerto), ("seguridad", obj.seguridad),
                                           ("usuario", obj.usuario), ("remitente", str(obj.remitente))))
    fila.host, fila.puerto, fila.seguridad, fila.usuario = obj.host, obj.puerto, obj.seguridad, obj.usuario
    fila.remitente, fila.nombre_visible, fila.activo = str(obj.remitente), obj.nombre_visible, obj.activo
    if obj.clave:
        fila.clave_cifrada = cifrar_json({"clave": obj.clave})
    if cambio:
        fila.verificado_en, fila.ultimo_error = None, None
    fila.fecha_mod = datetime.datetime.now()
    db.commit()


def guardar_empresa(db: Session, id_emp: int, obj: schemas.CorreoEmpresaGuardar) -> None:
    """Guarda el correo de la empresa (crea la fila si no existe). Los datos del servidor solo se tocan con el
    servidor propio encendido: apagarlo no borra lo configurado, y asi se puede volver a encender. Cambiar cualquier
    dato de la conexion, o la clave, deja la configuracion sin verificar."""
    fila = get_empresa_mail(db, id_emp)
    nueva = fila is None
    if nueva:
        fila = EmpresaMail(id_emp=id_emp)
        db.add(fila)
    if obj.usar_propio and not obj.clave and not fila.clave_cifrada:
        raise HTTPException(status_code=400, detail="Para usar su propio servidor de correo debe ingresar la clave de la cuenta.")

    fila.usar_propio = obj.usar_propio
    fila.nombre_visible = obj.nombre_visible
    fila.correo_respuesta = str(obj.correo_respuesta) if obj.correo_respuesta else None
    fila.copia_oculta = str(obj.copia_oculta) if obj.copia_oculta else None
    if obj.usar_propio:
        nuevos = (("host", obj.host), ("puerto", obj.puerto), ("seguridad", obj.seguridad),
                  ("usuario", obj.usuario), ("remitente", str(obj.remitente)))
        cambio = bool(obj.clave) or any(getattr(fila, c) != v for c, v in nuevos)
        for columna, valor in nuevos:
            setattr(fila, columna, valor)
        if obj.clave:
            fila.clave_cifrada = cifrar_json({"clave": obj.clave})
        if cambio:
            fila.verificado_en, fila.ultimo_error = None, None
    fila.fecha_mod = datetime.datetime.now()
    db.commit()


# ---------------------------------------------------------------- resolver con que se envia

def _clave(cifrada: str) -> Optional[str]:
    """Clave descifrada, o None si SECRETS_KEY cambio desde que se guardo."""
    try:
        return descifrar_json(cifrada).get("clave")
    except RuntimeError:
        return None


def resolver_envio(db: Session, id_emp: int) -> EnvioResuelto:
    """Decide con que servidor y remitente sale un correo de la empresa:
      - `usar_propio` encendido  -> su servidor, con su remitente.
      - en cualquier otro caso   -> el estandar de Nekoor, con el nombre de la empresa «vía Nekoor».
    En ambos, las respuestas van al correo de respuestas de la empresa (o, si no lo definio, al de md_empresas).
    NO exige que el propio este verificado: lo usa la prueba, que es justo lo que lo verifica."""
    nombre_empresa, correo_empresa = get_datos_empresa(db, id_emp)
    fila = get_empresa_mail(db, id_emp)
    nombre = (fila.nombre_visible if fila and fila.nombre_visible else nombre_empresa)
    reply_to = (fila.correo_respuesta if fila and fila.correo_respuesta else correo_empresa) or None

    if fila is not None and fila.usar_propio:
        clave = _clave(fila.clave_cifrada)
        if clave is None:
            return EnvioResuelto("PROPIO", motivo="No se pudo leer la clave guardada del correo. Vuelva a ingresarla y guarde.")
        return EnvioResuelto("PROPIO", ConfigSmtp(
            host=fila.host, puerto=fila.puerto, seguridad=fila.seguridad, usuario=fila.usuario, clave=clave,
            remitente=fila.remitente, nombre_visible=nombre, reply_to=reply_to))

    estandar = get_plataforma(db)
    if estandar is None or not estandar.activo:
        return EnvioResuelto("CENTRAL", motivo="El correo estándar de Nekoor no está configurado. Comuníquese con soporte.")
    clave = _clave(estandar.clave_cifrada)
    if clave is None:
        return EnvioResuelto("CENTRAL", motivo="El correo estándar de Nekoor necesita volver a configurarse. Comuníquese con soporte.")
    return EnvioResuelto("CENTRAL", ConfigSmtp(
        host=estandar.host, puerto=estandar.puerto, seguridad=estandar.seguridad, usuario=estandar.usuario,
        clave=clave, remitente=estandar.remitente, nombre_visible=f"{nombre} vía Nekoor", reply_to=reply_to))


def resolver_estandar(db: Session) -> EnvioResuelto:
    """El estandar de Nekoor tal cual (prueba hecha por mantenimiento, sin empresa de por medio)."""
    estandar = get_plataforma(db)
    if estandar is None:
        return EnvioResuelto("CENTRAL", motivo="El correo estándar de Nekoor todavía no está configurado.")
    clave = _clave(estandar.clave_cifrada)
    if clave is None:
        return EnvioResuelto("CENTRAL", motivo="No se pudo leer la clave guardada: SECRETS_KEY cambió. Vuelva a guardarla.")
    return EnvioResuelto("CENTRAL", ConfigSmtp(
        host=estandar.host, puerto=estandar.puerto, seguridad=estandar.seguridad, usuario=estandar.usuario,
        clave=clave, remitente=estandar.remitente, nombre_visible=estandar.nombre_visible))


# ---------------------------------------------------------------- pruebas de envio

def pruebas_ultima_hora(db: Session, id_emp: int) -> int:
    return db.query(func.count(CorreoPrueba.id)).filter(
        CorreoPrueba.id_emp == id_emp,
        CorreoPrueba.fecha > func.now() - datetime.timedelta(hours=1)).scalar() or 0


def _anotar_resultado(fila: Optional[PlataformaMail | EmpresaMail], resultado: ResultadoEnvio) -> None:
    """Una prueba exitosa verifica la configuracion; una fallida la deja sin verificar y guarda el motivo."""
    if fila is None:
        return
    if resultado.ok:
        fila.verificado_en, fila.ultimo_error = datetime.datetime.now(), None
    else:
        fila.verificado_en, fila.ultimo_error = None, (resultado.detalle or resultado.mensaje)


def registrar_prueba_empresa(db: Session, id_emp: int, id_usuario: int, destino: str, origen: str,
                             resultado: ResultadoEnvio) -> Optional[datetime.datetime]:
    """Guarda la prueba y actualiza el estado de la configuracion probada. Devuelve su `verificado_en`."""
    db.add(CorreoPrueba(id_emp=id_emp, id_usuario=id_usuario, destino=destino, origen=origen,
                        ok=resultado.ok, error=None if resultado.ok else (resultado.detalle or resultado.mensaje)))
    fila = get_empresa_mail(db, id_emp) if origen == "PROPIO" else get_plataforma(db)
    _anotar_resultado(fila, resultado)
    db.commit()
    return fila.verificado_en if fila is not None else None


def registrar_prueba_estandar(db: Session, resultado: ResultadoEnvio) -> Optional[datetime.datetime]:
    fila = get_plataforma(db)
    _anotar_resultado(fila, resultado)
    db.commit()
    return fila.verificado_en if fila is not None else None
