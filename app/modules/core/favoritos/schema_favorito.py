from typing import List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field

TipoFavorito = Literal['LISTA', 'NUEVO']


class FavoritoCreate(BaseModel):
    id_menu: int = Field(alias="idMenu")
    tipo: TipoFavorito

    model_config = ConfigDict(populate_by_name=True)


class FavoritoResponse(BaseModel):
    id_menu: int = Field(alias="idMenu")
    tipo: TipoFavorito
    orden: int
    codigo: str
    nombre: str
    # Ruta a la que lleva el acceso: la de la lista, o la de "nuevo"
    ruta: str
    icono: Optional[str] = None

    model_config = ConfigDict(populate_by_name=True)


class FavoritosResponse(BaseModel):
    items: List[FavoritoResponse]
    # Cupos ocupados: incluye favoritos ocultos porque el usuario perdio el permiso de esa pantalla
    usados: int
    maximo: int
