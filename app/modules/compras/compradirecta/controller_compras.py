from fastapi import APIRouter, Depends, HTTPException, Response, status,Query
from decimal import Decimal
from sqlalchemy import text
from sqlalchemy.orm import Session
from typing import List
from app.database import get_db
from . import repository_compras, schema_compras
from app.modules.core.usuarios import model_usuario
from app.core.auth import security
from app.modules.stock.bodegas import repository_bodega
from app.core.auth.permisos import verificar_permiso
from app.core.configuracion.validador import requerir_configurado
from app.modules.compras.confcompras import repository_confcompras

# Codigo del formulario en md_menu (matriz de permisos)
MENU_CODIGO = "COM_COMPRA"

router = APIRouter(
    prefix="/compras/compradirecta",
    tags=["Compras - Proveedor"])


# Precio de venta por linea: si la empresa no activo m_confcompras.act_precio_compra,
# se ignora cualquier valor que mande el cliente (mismo criterio que id_emp/id_estado
# mas abajo). Si esta activo, valida que ningun precio > 0 quede por debajo de su
# propio costo - el frontend ya valida esto mismo (feedback inmediato), esto es la
# defensa del lado del servidor para que un request directo no se salte la regla.
#
# Ademas, el MARGEN que deja ese precio sobre el costo CON IVA (misma base que la
# utilidad de la grilla) no puede ser menor a la utilidad general de la empresa
# (m_confcompras.porc_utilidad_general); sin utilidad general configurada no se
# exige minimo. La utilidad en Nekoor siempre es margen sobre el precio:
#   margen = (precio - costo) / precio  ->  precio_minimo = costo / (1 - minimo/100)
# Tolerancia de 1 centavo por redondeo del precio.
def _validar_y_ajustar_precio_venta(compra: schema_compras.CompraCreate, conf, db: Session) -> None:
    usar_precio_venta = bool(conf and conf.act_precio_compra)
    utilidad_minima = conf.porc_utilidad_general if conf else None
    tasas: dict[int, Decimal] = {}

    for det in compra.detalles:
        if not usar_precio_venta:
            det.imp_precio_vta = 0
        elif det.imp_precio_vta and det.imp_precio_vta > 0:
            if det.imp_precio_vta < det.costo_unit:
                raise HTTPException(
                    status_code=400,
                    detail=f"El precio de venta de '{det.ref_compras}' no puede ser menor al costo (${det.costo_unit})."
                )
            if utilidad_minima is not None and utilidad_minima < 100 and det.costo_unit > 0:
                if det.id_tasaimp1 not in tasas:
                    tasas[det.id_tasaimp1] = db.execute(
                        text("SELECT porc_tasa FROM m_impuesto WHERE id = :id AND id_emp = :id_emp"),
                        {"id": det.id_tasaimp1, "id_emp": compra.id_emp}
                    ).scalar() or Decimal("0")
                costo_con_iva = det.costo_unit * (1 + tasas[det.id_tasaimp1] / 100)
                precio_minimo = costo_con_iva / (1 - utilidad_minima / 100)
                if det.imp_precio_vta < precio_minimo - Decimal("0.01"):
                    utilidad_actual = (1 - costo_con_iva / det.imp_precio_vta) * 100
                    raise HTTPException(
                        status_code=400,
                        detail=(f"La utilidad de '{det.ref_compras}' ({utilidad_actual:.2f}%) es menor a la "
                                f"utilidad mínima general ({utilidad_minima:.2f}%).")
                    )

#Buscar Compras por ID
@router.get("/search", response_model=schema_compras.CompraBase)
def obtener_compra(transaccion: int, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Busca una compra específica x ID."""
    bd_compra = repository_compras.get_compras_by_id(db, transaccion=transaccion)
    if bd_compra is None or bd_compra.id_emp != contexto.id_emp:
        raise HTTPException(status_code=404, detail="Compra no encontrada")
    return bd_compra

@router.get("/pagination", response_model=schema_compras.PaginatedCompraResponse)
def list_bodegas_paginacion(
    page: int = Query(0, ge=0),
    size: int = Query(10, ge=1),
    texto: str = Query(None),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    return repository_compras.get_compras_paginated(db, page, size, contexto.id_emp, texto)

@router.post("/save")
def crear_compra(compra: schema_compras.CompraCreate, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Crea una nueva compra y retorna el objeto con su ID generado.
    No se atrapa la excepción aquí a propósito: así los errores del SP o de integridad
    los resuelve el manejador global correspondiente (TransaccionValidationError/IntegrityError)
    con un mensaje amigable, en una sola llamada."""
    compra.id_emp = contexto.id_emp  # ignora el id_emp que mande el cliente en el body
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "CREAR")

    # El estado de la mercancia ya no lo elige el usuario: se toma del valor
    # configurado en Compras > Configuracion (m_confcompras.id_estado_comp),
    # ignorando lo que mande el cliente en el body.
    conf = repository_confcompras.get_confcompras(db, contexto.id_emp)
    compra.id_estado = requerir_configurado(
        conf.id_estado_comp if conf else None,
        "Falta configurar el estado de mercancía por defecto en Compras > "
        "Configuración antes de registrar una compra."
    )
    _validar_y_ajustar_precio_venta(compra, conf, db)

    repository_compras.create_compra(db=db, obj=compra)
    return {
        "status": "success",
        "message": "Compra creada exitosamente",
        "data": None
    }

@router.put("/edit/{id_trans}")
def actualizar_compra(id_trans: int,compra: schema_compras.CompraCreate, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Editar una compra y retorna el objeto con su ID generado (ver nota en crear_compra sobre el manejo de errores)."""
    db_actual = repository_compras.get_compras_by_id(db, transaccion=id_trans)
    if db_actual is None:
        raise HTTPException(status_code=404, detail="Compra no encontrada")
    if db_actual.id_emp != contexto.id_emp:
        # No es de la empresa activa de la sesión: se trata como si no existiera
        raise HTTPException(status_code=404, detail="Compra no encontrada")
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "EDITAR")

    compra.id_emp = contexto.id_emp  # ignora el id_emp que mande el cliente en el body
    # El estado (id_estado) NO se toca en edicion: se conserva el valor historico
    # que ya trae la compra (ver ModoEdicion en el frontend), a diferencia de
    # crear_compra que lo resuelve de cero desde la configuracion.
    conf = repository_confcompras.get_confcompras(db, contexto.id_emp)
    _validar_y_ajustar_precio_venta(compra, conf, db)

    repository_compras.update_compra(db=db,id_trans=id_trans, obj=compra)
    return {
        "status": "success",
        "message": "Compra editada exitosamente",
        "data": None
    }

@router.delete("/delete/{id_trans}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_compra(id_trans: int, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Elimina una compra del sistema."""
    db_actual = repository_compras.get_compras_by_id(db, transaccion=id_trans)
    if db_actual is None:
        raise HTTPException(status_code=404, detail="Compra no encontrada")
    if db_actual.id_emp != contexto.id_emp:
        raise HTTPException(status_code=404, detail="Compra no encontrada")
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "ELIMINAR")

    repository_compras.delete_compra(db, id_trans=id_trans)
    return None

@router.get("/stock-masivo", response_model=List[schema_compras.CompraActualizacionDatos])
def get_stock_masivo(cadena: str, id_bodega: int, id_estado: int, db: Session = Depends(get_db), contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    repository_bodega.validar_bodega_de_empresa(db, id_bodega, contexto.id_emp)
    return repository_compras.consultar_stock_lote(db, cadena, id_bodega, id_estado)