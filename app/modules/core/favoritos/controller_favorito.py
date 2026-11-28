from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.auth import security
from app.database import get_db
from . import repository_favorito, schema_favorito

router = APIRouter(prefix="/core/favoritos", tags=["Core - Favoritos"])

# Preferencia personal: no hay permiso de menu propio. El usuario y la empresa salen SIEMPRE del token, y el
# repositorio solo deja marcar pantallas que ese usuario ve en su menu.


@router.get("", response_model=schema_favorito.FavoritosResponse)
def listar_favoritos(db: Session = Depends(get_db),
                     contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Accesos rapidos del usuario en la empresa activa."""
    return repository_favorito.listar(db, contexto.usuario.id_usuario, contexto.id_emp)


@router.post("")
def agregar_favorito(obj: schema_favorito.FavoritoCreate, db: Session = Depends(get_db),
                     contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Marca una pantalla; entra al final de la lista. Devuelve la lista actualizada."""
    lista = repository_favorito.agregar(db, contexto.usuario.id_usuario, contexto.id_emp, obj)
    return {"status": "success", "message": "Agregado a tus accesos rápidos",
            "data": lista.model_dump(by_alias=True)}


@router.delete("/{id_menu}")
def quitar_favorito(id_menu: int, tipo: schema_favorito.TipoFavorito = Query(...), db: Session = Depends(get_db),
                    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Quita una pantalla; las que venian despues suben un puesto. Devuelve la lista actualizada."""
    lista = repository_favorito.quitar(db, contexto.usuario.id_usuario, contexto.id_emp, id_menu, tipo)
    return {"status": "success", "message": "Quitado de tus accesos rápidos",
            "data": lista.model_dump(by_alias=True)}
