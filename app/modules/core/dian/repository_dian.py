from typing import List

from sqlalchemy.orm import Session

from . import model_dian


# Valores activos de un tipo del catalogo (global: no filtra por empresa, no es una
# entidad de negocio). Un tipo desconocido devuelve lista vacia.
def get_catalogo_combo(db: Session, tipo: str) -> List[model_dian.DianCatalogo]:
    return db.query(model_dian.DianCatalogo)\
        .filter(model_dian.DianCatalogo.tipo == tipo, model_dian.DianCatalogo.activo.is_(True))\
        .order_by(model_dian.DianCatalogo.nombre)\
        .all()
