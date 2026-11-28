from fastapi import APIRouter, FastAPI, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.database import get_db
from app.core.auth import security
from app.modules.stock.articulos import repository_articulos
from app.modules.stock.bodegas import repository_bodega
from . import schema_serviciosIni , repository_serviciosIni

# Todos los endpoints exigen sesion y trabajan sobre la empresa del token: sin esto cualquiera, sin iniciar
# sesion, podia consultar stock, costo y precio de los articulos de cualquier empresa. El articulo y la
# bodega que llegan por query se validan contra la empresa activa (404 si no son suyos).

router = APIRouter(
    prefix="/core/services/ini",
    tags=["Core - Services"])

@router.get("/numerador/next", response_model=schema_serviciosIni.NumeradorResponse)
def listar_empresas(
    numerador : str,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Obtiene Numerador siguiente"""
    result =repository_serviciosIni.NumeradorNext(db,numerador)
    if not result:
        raise HTTPException(
            status_code=404, 
            detail=f"La secuencia '{numerador}' no existe en la base de datos."
        )
    return {"next_value": result["next_value"]}

#db: Session, id_articulo: int,id_codbarra: int, bodega_id: int, estado_id: int , id_proveedor : int
@router.get("/compraDisponiblexBodega", response_model=list[schema_serviciosIni.StockDisponibleCompraResponse])
def get_compra_disponible(
    idArticulo: int ,
    idACodBarra: int ,
    idBodega: int ,
    idEstado: int ,
    idProveedor: int ,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)
):
    repository_articulos.validar_articulo_de_empresa(db, idArticulo, contexto.id_emp)
    repository_bodega.validar_bodega_de_empresa(db, idBodega, contexto.id_emp)
    return repository_serviciosIni.get_compra_disponible(db,idArticulo,idACodBarra, idBodega, idEstado,idProveedor) 

@router.get("/ventaDisponiblexBodega", response_model=list[schema_serviciosIni.StockDisponibleResponse])
def get_venta_disponible(
    idArticulo: int ,
    idACodBarra: int ,
    idBodega: int ,
    idEstado: int ,
    # 0 = sin lista resuelta todavia por el llamador - la funcion SQL cae sola
    # a la lista general de la empresa duena del articulo en ese caso.
    idLista: int = 0,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)
):
    repository_articulos.validar_articulo_de_empresa(db, idArticulo, contexto.id_emp)
    repository_bodega.validar_bodega_de_empresa(db, idBodega, contexto.id_emp)
    return repository_serviciosIni.get_venta_disponible(db,idArticulo,idACodBarra, idBodega, idEstado, idLista)