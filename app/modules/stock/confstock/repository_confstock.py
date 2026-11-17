from datetime import datetime
from fastapi import HTTPException
from sqlalchemy.orm import Session
from app.exceptions import TransaccionValidationError
from app.modules.stock.articulos import repository_articulos
from app.modules.stock.estados.model_estado import Estado
from app.modules.stock.motivosStock.model_motivoajuste import MotivoAjuste
from . import model_confstock, schema_confstock

MAX_LOGS_AUDITORIA = 10


def _limitar_logs(logs):
    if not logs:
        return logs
    return logs[-MAX_LOGS_AUDITORIA:]


def get_confstock(db: Session, id_emp: int) -> schema_confstock.ConfStockBase:
    """Configuracion de Stock de la empresa; sin fila guardada devuelve los valores por defecto."""
    fila = db.query(model_confstock.ConfStock).filter(
        model_confstock.ConfStock.id_emp == id_emp).first()
    if fila is None:
        data = schema_confstock.ConfStockBase(idEmp=id_emp)
    else:
        data = schema_confstock.ConfStockBase.model_validate(fila)
    # Con articulos que manejan lote el interruptor no se puede apagar (ver upsert).
    data.maneja_lotes_bloqueado = repository_articulos.existe_articulo_con_lote(db, id_emp)
    return data


def _validar_estado(db: Session, id_emp: int, id_estado: int | None) -> None:
    if id_estado is None:
        return
    existe = db.query(Estado.id).filter(
        Estado.id == id_estado, Estado.id_emp == id_emp, Estado.activo == True).first()
    if existe is None:
        raise HTTPException(status_code=400, detail="El estado por defecto no existe o no esta activo.")


def _validar_motivo(db: Session, id_emp: int, id_motivo: int | None, signo: int, nombre: str) -> None:
    if id_motivo is None:
        return
    motivo = db.query(MotivoAjuste).filter(
        MotivoAjuste.id == id_motivo, MotivoAjuste.id_emp == id_emp, MotivoAjuste.activo == True).first()
    if motivo is None:
        raise HTTPException(status_code=400, detail=f"El motivo de {nombre} no existe o no esta activo.")
    if motivo.signo != signo:
        esperado = "suma (+)" if signo > 0 else "resta (-)"
        raise HTTPException(status_code=400, detail=f"El motivo de {nombre} debe ser un motivo que {esperado} stock.")


def upsert_confstock(db: Session, id_emp: int, obj: schema_confstock.ConfStockBase):
    existente = db.query(model_confstock.ConfStock).filter(
        model_confstock.ConfStock.id_emp == id_emp).first()

    # Apagar el interruptor con articulos que manejan lote dejaria lotes con stock sin UI
    # para operarlos: se obliga a quitarles el manejo de lote primero.
    valor_actual = bool(existente.maneja_lotes) if existente else False
    if valor_actual and not obj.maneja_lotes and repository_articulos.existe_articulo_con_lote(db, id_emp):
        raise TransaccionValidationError(
            "ERR_VAL: No se puede apagar el manejo de lotes: la empresa tiene articulos que manejan lote."
        )

    _validar_estado(db, id_emp, obj.id_estado_default)
    _validar_motivo(db, id_emp, obj.inv_id_motivo_sobrante, 1, "sobrante")
    _validar_motivo(db, id_emp, obj.inv_id_motivo_faltante, -1, "faltante")

    if existente is None:
        existente = model_confstock.ConfStock(id_emp=id_emp)
        db.add(existente)

    existente.maneja_lotes = obj.maneja_lotes
    existente.id_estado_default = obj.id_estado_default
    existente.inv_conteo_ciego = obj.inv_conteo_ciego
    existente.inv_tolerancia_pct = obj.inv_tolerancia_pct
    existente.inv_tolerancia_valor = obj.inv_tolerancia_valor
    existente.inv_id_motivo_sobrante = obj.inv_id_motivo_sobrante
    existente.inv_id_motivo_faltante = obj.inv_id_motivo_faltante
    existente.logs = _limitar_logs([log.model_dump() for log in obj.logs])
    existente.fecha_mod = obj.fecha_mod or datetime.utcnow()

    db.commit()
    db.refresh(existente)
    return existente
