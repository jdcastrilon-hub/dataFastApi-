"""Registro de adaptadores y armado de la conexion de una empresa.

Un proveedor nuevo = una clase que cumple `ProveedorFE`, una fila en `m_proveedor_fe` (migracion) y su
entrada aqui. El resto del sistema pide el adaptador por el codigo del proveedor de la empresa.
"""
import os
from typing import Dict, Optional, Tuple, Type

from fastapi import HTTPException
from sqlalchemy.orm import Session

from . import repository_facturacionelectronica as repo
from .proveedor_base import ConexionProveedor, ProveedorFE
from .proveedor_factus import ProveedorFactus
from .proveedor_falso import ProveedorFalso

ADAPTADORES: Dict[str, Type[ProveedorFE]] = {
    "FACTUS": ProveedorFactus,
}

# Variable de entorno que fuerza el proveedor falso (desarrollo sin red)
VARIABLE_PROVEEDOR_FALSO = "FE_PROVEEDOR_FALSO"


def obtener_adaptador(codigo: str) -> ProveedorFE:
    if os.getenv(VARIABLE_PROVEEDOR_FALSO) == "1":
        return ProveedorFalso()
    adaptador = ADAPTADORES.get(codigo)
    if adaptador is None:
        raise HTTPException(status_code=400, detail=f"No hay un adaptador de facturación electrónica para '{codigo}'.")
    return adaptador()


def conexion_con(proveedor, ambiente: str, credenciales: Dict[str, str], id_emp: int,
                  timeout_lectura: Optional[float] = None) -> Tuple[ProveedorFE, ConexionProveedor]:
    """(adaptador, conexion) para un proveedor (fila de m_proveedor_fe), un ambiente y unas credenciales dadas."""
    url = proveedor.url_produccion if ambiente == "PRODUCCION" else proveedor.url_sandbox
    cx = ConexionProveedor(
        clave_cuenta=f"emp-{id_emp}-{proveedor.codigo}-{ambiente}", url_base=url, credenciales=credenciales,
        **({"timeout_lectura": timeout_lectura} if timeout_lectura else {}))
    return obtener_adaptador(proveedor.codigo), cx


def conexion_de_empresa(db: Session, id_emp: int, timeout_lectura: Optional[float] = None) -> Tuple[ProveedorFE, ConexionProveedor, str]:
    """(adaptador, conexion, ambiente) de la empresa, con las credenciales ya descifradas. Falla con un
    mensaje claro si la empresa no tiene configuracion o credenciales."""
    conf = repo.get_conf(db, id_emp)
    if conf is None:
        raise HTTPException(status_code=400, detail="La empresa no tiene configurada la facturación electrónica.")
    credenciales = repo.get_credenciales(db, id_emp)
    if not credenciales:
        raise HTTPException(status_code=400, detail="La empresa no tiene credenciales del proveedor guardadas.")
    adaptador, cx = conexion_con(conf.proveedor, conf.ambiente, credenciales, id_emp, timeout_lectura)
    return adaptador, cx, conf.ambiente
