from sqlalchemy.orm import Session

from . import model_moneda


# Monedas activas de la empresa activa (catalogo per-empresa directo, sin capa
# de opt-in como periodicidad/formula).
def get_activas(db: Session, id_emp: int):
    return (
        db.query(model_moneda.Moneda)
        .filter(model_moneda.Moneda.id_emp == id_emp, model_moneda.Moneda.activo == True)
        .order_by(model_moneda.Moneda.codigo)
        .all()
    )
