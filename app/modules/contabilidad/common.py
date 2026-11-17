"""Utilidades compartidas por los catalogos contables (fase 0).

No es una capa de servicios: solo helpers de validacion y de auditoria que usan los
repositorios de auxiliares, rubros, cuentas, centros de costo, tipos de comprobante,
grupos contables y la configuracion. Las validaciones lanzan HTTPException(400) con un
mensaje en espanol, que es lo que el frontend muestra tal cual.
"""
from datetime import datetime
from typing import List, Optional, Type

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

MAX_LOGS_AUDITORIA = 10
MAX_NIVELES_JERARQUIA = 50


class LogEntry(BaseModel):
    operacion: str
    usuario_mod: str
    fecha_mod: str


def limitar_logs(logs: Optional[list]) -> Optional[list]:
    """Conserva solo las ultimas MAX_LOGS_AUDITORIA entradas de auditoria."""
    if not logs:
        return logs
    return logs[-MAX_LOGS_AUDITORIA:]


def ahora() -> datetime:
    return datetime.utcnow()


def error_validacion(mensaje: str) -> HTTPException:
    return HTTPException(status_code=400, detail=mensaje)


def obtener_en_empresa(db: Session, modelo: Type, id_emp: int, id_valor: Optional[int],
                       etiqueta: str, solo_activos: bool = False):
    """Devuelve la fila `id_valor` de `modelo` si pertenece a la empresa; si no, 400.
    Un id_valor None devuelve None (campos opcionales)."""
    if id_valor is None:
        return None
    fila = db.query(modelo).filter(modelo.id == id_valor, modelo.id_emp == id_emp).first()
    if fila is None:
        raise error_validacion(f"{etiqueta} no existe.")
    if solo_activos and hasattr(fila, "activo") and not fila.activo:
        raise error_validacion(f"{etiqueta} esta inactivo.")
    return fila


def validar_cuenta_imputable(db: Session, id_emp: int, id_cuenta: Optional[int],
                             etiqueta: str = "La cuenta contable") -> None:
    """Valida un selector de cuenta contable en un maestro de otro modulo (articulo, impuesto,
    motivo, banco, caja, medio de pago): la cuenta existe en la empresa, esta activa y es imputable
    (recibe movimiento). Un id_cuenta None significa "sin cuenta" y es valido."""
    if id_cuenta is None:
        return
    from app.modules.contabilidad.cuentas.model_cuenta import CuentaContable  # evita import circular
    cuenta = obtener_en_empresa(db, CuentaContable, id_emp, id_cuenta, etiqueta, solo_activos=True)
    if not cuenta.imputable:
        raise error_validacion(f"{etiqueta} debe ser imputable (una cuenta que reciba movimiento).")


def validar_grupo_contable(db: Session, id_emp: int, id_grupo: Optional[int]) -> None:
    """Valida el selector de grupo contable del articulo (existe en la empresa y esta activo)."""
    if id_grupo is None:
        return
    from app.modules.contabilidad.gruposcontables.model_grupocontable import GrupoContable
    obtener_en_empresa(db, GrupoContable, id_emp, id_grupo, "El grupo contable", solo_activos=True)


def validar_padre(db: Session, modelo: Type, id_emp: int, id_padre: Optional[int],
                  id_actual: Optional[int], etiqueta: str):
    """Valida el padre de un registro jerarquico: existe en la empresa, no es el propio
    registro y no es uno de sus descendientes (evita ciclos). Devuelve el padre o None."""
    if id_padre is None:
        return None
    if id_actual is not None and id_padre == id_actual:
        raise error_validacion(f"{etiqueta} no puede ser su propio padre.")
    padre = obtener_en_empresa(db, modelo, id_emp, id_padre, etiqueta)
    if id_actual is not None:
        # Subir desde el padre propuesto: si pasa por el registro actual, seria un ciclo.
        visitado = padre
        for _ in range(MAX_NIVELES_JERARQUIA):
            if visitado.id_padre is None:
                break
            if visitado.id_padre == id_actual:
                raise error_validacion(f"{etiqueta} no puede ser un descendiente del propio registro.")
            visitado = db.query(modelo).filter(modelo.id == visitado.id_padre, modelo.id_emp == id_emp).first()
            if visitado is None:
                break
    return padre


def tiene_hijos(db: Session, modelo: Type, id_emp: int, id_registro: int) -> bool:
    return db.query(modelo.id).filter(modelo.id_emp == id_emp, modelo.id_padre == id_registro).first() is not None


def recalcular_niveles(db: Session, modelo: Type, id_emp: int, id_raiz: int, nivel_raiz: int) -> None:
    """Actualiza `nivel` de todos los descendientes de `id_raiz` (se llama al cambiar de padre)."""
    pendientes: List[tuple] = [(id_raiz, nivel_raiz)]
    for _ in range(MAX_NIVELES_JERARQUIA * 1000):
        if not pendientes:
            return
        id_padre, nivel = pendientes.pop()
        for hijo in db.query(modelo).filter(modelo.id_emp == id_emp, modelo.id_padre == id_padre).all():
            hijo.nivel = nivel + 1
            pendientes.append((hijo.id, hijo.nivel))
