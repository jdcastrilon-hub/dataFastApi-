"""Relacion usuario-empresa (md_empresaxuser). Modulo aparte, sin dependencias de
otros repositorios, porque lo usan la sesion (security), los permisos y los
maestros de usuarios, roles y sucursales sin crear importaciones circulares."""
from typing import Iterable

from sqlalchemy.orm import Session

from app.modules.core.empresas.model_empresa import EmpresaXUser


def tiene_acceso_activo(db: Session, id_usuario: int, id_emp: int) -> bool:
    return db.query(EmpresaXUser.id_usuario).filter(
        EmpresaXUser.id_usuario == id_usuario,
        EmpresaXUser.id_emp == id_emp,
        EmpresaXUser.activo == True,
    ).first() is not None


def es_compartido(db: Session, id_usuario: int) -> bool:
    """Tiene relacion con mas de una empresa. Cuentan tambien las inactivas: esa
    empresa sigue dependiendo de la misma cuenta si reactiva el acceso."""
    return db.query(EmpresaXUser.id_emp).filter(EmpresaXUser.id_usuario == id_usuario).count() > 1


def ids_con_relacion(db: Session, ids_usuario: Iterable[int], id_emp: int) -> set[int]:
    """De los ids recibidos, los que tienen relacion con la empresa."""
    return {
        fila.id_usuario for fila in
        db.query(EmpresaXUser.id_usuario).filter(
            EmpresaXUser.id_emp == id_emp, EmpresaXUser.id_usuario.in_(list(ids_usuario)))
    }
