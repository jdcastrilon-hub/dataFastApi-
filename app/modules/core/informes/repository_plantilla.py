"""Copia de la plantilla de informes de un rol a sus usuarios.

La usan los dos caminos que asignan roles (pantalla de Usuarios y pantalla de Roles). Solo importa modelos,
para que ambos repositorios puedan llamarla sin dependencias circulares. No hace commit: lo hace quien guarda.

Regla: los informes solo se tocan cuando el rol del usuario CAMBIA DE VERDAD. Los dos caminos borran y
reinsertan la asignacion en cada guardado, asi que hay que comparar el rol anterior con el nuevo.
Spec: docs/tecnica/specs/core/permisos-de-informes.md (R08 a R11)
"""
from typing import Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.core.roles.model_rol import Rol, RolXUsuario


def rol_de_informes(db: Session, id_usuario: int, id_emp: int) -> Optional[int]:
    """El rol del usuario que define su plantilla en esta empresa. El superadmin no cuenta: no usa
    permisos de informes. Un usuario tiene como maximo un rol de este tipo por empresa."""
    fila = db.query(Rol.id_rol)\
        .join(RolXUsuario, RolXUsuario.id_rol == Rol.id_rol)\
        .filter(RolXUsuario.id_usuario == id_usuario, Rol.id_emp == id_emp, Rol.es_superadmin == False)\
        .order_by(Rol.id_rol)\
        .first()
    return fila.id_rol if fila else None


def reemplazar_por_plantilla(db: Session, id_usuario: int, id_emp: int, id_rol: Optional[int],
                             id_actor: Optional[int]) -> None:
    """Deja al usuario exactamente con la plantilla del rol (vacio si no tiene rol). Es una copia del
    sistema: usa la plantilla completa aunque quien guarda no tenga todo, porque ya fue autorizada."""
    # La sesion no hace autoflush: al crear un usuario, su fila en md_empresaxuser debe existir antes
    db.flush()
    db.execute(text("DELETE FROM md_usuario_reporte WHERE id_usuario = :u AND id_emp = :e"),
               {"u": id_usuario, "e": id_emp})
    if id_rol is not None:
        db.execute(text("""
            INSERT INTO md_usuario_reporte (id_usuario, id_emp, id_reporte_accion, otorgado_por)
            SELECT :u, :e, id_reporte_accion, :actor FROM md_rol_reporte
            WHERE id_rol = :rol
              AND EXISTS (SELECT 1 FROM md_empresaxuser WHERE id_usuario = :u AND id_emp = :e)
        """), {"u": id_usuario, "e": id_emp, "rol": id_rol, "actor": id_actor})


def aplicar_cambio_de_rol(db: Session, id_usuario: int, id_emp: int, rol_anterior: Optional[int],
                          rol_nuevo: Optional[int], id_actor: Optional[int]) -> None:
    if rol_anterior == rol_nuevo:
        return   # guardar sin cambiar de rol no toca los ajustes del usuario
    reemplazar_por_plantilla(db, id_usuario, id_emp, rol_nuevo, id_actor)
