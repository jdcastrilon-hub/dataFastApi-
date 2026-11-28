"""Accesos rapidos del usuario en la empresa activa.

El "orden" queda siempre seguido (1, 2, 3...): al agregar entra al final y al quitar uno los siguientes suben
un puesto. Cada accion es individual (no se guarda la lista completa) para que dos pestanas abiertas no se
pisen. Spec: docs/tecnica/specs/core/inicio-y-favoritos.md
"""
from fastapi import HTTPException
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.core.auth.permisos import usuario_tiene_permiso
from app.modules.core.menus.repositoty_menu import obtener_menu
from . import schema_favorito
from .model_favorito import UsuarioFavorito

MAXIMO_FAVORITOS = 8
SUFIJO_NUEVO = "/new"


def ruta_de_favorito(ruta_menu: str, tipo: str) -> str:
    """En md_menu algunas opciones apuntan a la lista ("/articulos") y otras directo al alta
    ("/ventapos/new"). La lista es la ruta sin "/new"; "nuevo" es la lista mas "/new"."""
    base = ruta_menu[:-len(SUFIJO_NUEVO)] if ruta_menu.endswith(SUFIJO_NUEVO) else ruta_menu
    return base + SUFIJO_NUEVO if tipo == 'NUEVO' else base


def _pantallas_visibles(db: Session, id_usuario: int, id_emp: int) -> dict:
    """Pantallas (con ruta) que el usuario ve en su menu, por id. Se reusa el armado del menu para que las
    reglas (permisos, modulos apagados, superadmin) sean exactamente las mismas."""
    pantallas: dict = {}
    pendientes = list(obtener_menu(db, id_usuario=id_usuario, id_emp=id_emp))
    while pendientes:
        nodo = pendientes.pop()
        if nodo.ruta:
            pantallas[nodo.id_menu] = nodo
        pendientes.extend(nodo.children)
    return pantallas


def _filas(db: Session, id_usuario: int, id_emp: int):
    return db.query(UsuarioFavorito).filter(
        UsuarioFavorito.id_usuario == id_usuario, UsuarioFavorito.id_emp == id_emp)


def _esta_visible(db: Session, id_usuario: int, id_emp: int, fila: UsuarioFavorito, pantallas: dict) -> bool:
    """False si el usuario perdio el permiso de la pantalla (o de crear en ella) o si dejo de admitir favoritos."""
    pantalla = pantallas.get(fila.id_menu)
    if pantalla is None or not pantalla.permite_favorito:
        return False
    return fila.tipo != 'NUEVO' or usuario_tiene_permiso(db, id_usuario, id_emp, pantalla.codigo, 'CREAR')


def _eliminar_y_compactar(db: Session, id_usuario: int, id_emp: int, fila: UsuarioFavorito) -> None:
    posicion_libre = fila.orden
    db.delete(fila)
    db.flush()
    # Los que venian despues suben un puesto (un solo UPDATE; la restriccion unica es deferrable)
    _filas(db, id_usuario, id_emp).filter(UsuarioFavorito.orden > posicion_libre).update(
        {UsuarioFavorito.orden: UsuarioFavorito.orden - 1, UsuarioFavorito.fecha_mod: func.now()},
        synchronize_session=False)


def listar(db: Session, id_usuario: int, id_emp: int) -> schema_favorito.FavoritosResponse:
    filas = _filas(db, id_usuario, id_emp).order_by(UsuarioFavorito.orden).all()
    pantallas = _pantallas_visibles(db, id_usuario, id_emp) if filas else {}

    items = []
    for fila in filas:
        # Un favorito sin permiso se oculta, no se borra: reaparece si el permiso vuelve
        if not _esta_visible(db, id_usuario, id_emp, fila, pantallas):
            continue
        pantalla = pantallas[fila.id_menu]
        items.append(schema_favorito.FavoritoResponse(
            id_menu=fila.id_menu, tipo=fila.tipo, orden=fila.orden, codigo=pantalla.codigo,
            nombre=pantalla.nombre, ruta=ruta_de_favorito(pantalla.ruta, fila.tipo), icono=pantalla.icono))

    return schema_favorito.FavoritosResponse(items=items, usados=len(filas), maximo=MAXIMO_FAVORITOS)


def _bloquear_favoritos_del_usuario(db: Session, id_usuario: int, id_emp: int) -> None:
    """Serializa los cambios de favoritos de ESTE usuario en ESTA empresa hasta el fin de la transaccion:
    dos pestanas que marcan a la vez no pueden calcular la misma posicion. No afecta a nadie mas."""
    db.execute(text("SELECT 1 FROM md_empresaxuser WHERE id_usuario = :u AND id_emp = :e FOR UPDATE"),
               {"u": id_usuario, "e": id_emp})


def agregar(db: Session, id_usuario: int, id_emp: int,
            obj: schema_favorito.FavoritoCreate) -> schema_favorito.FavoritosResponse:
    _bloquear_favoritos_del_usuario(db, id_usuario, id_emp)

    pantallas = _pantallas_visibles(db, id_usuario, id_emp)
    pantalla = pantallas.get(obj.id_menu)
    if pantalla is None:
        raise HTTPException(status_code=403, detail="No tienes acceso a esa pantalla.")
    if not pantalla.permite_favorito:
        raise HTTPException(status_code=400,
                            detail="Los monitores y reportes no se pueden agregar a los accesos rápidos.")
    if obj.tipo == 'NUEVO' and not usuario_tiene_permiso(db, id_usuario, id_emp, pantalla.codigo, 'CREAR'):
        raise HTTPException(status_code=403, detail="No tienes permiso para crear en esa pantalla.")

    # Ya era favorito (doble clic, otra pestana): no es un error
    ya_existe = _filas(db, id_usuario, id_emp).filter(
        UsuarioFavorito.id_menu == obj.id_menu, UsuarioFavorito.tipo == obj.tipo).first()
    if ya_existe is None:
        filas = _filas(db, id_usuario, id_emp).order_by(UsuarioFavorito.orden).all()
        if len(filas) >= MAXIMO_FAVORITOS:
            # Sin salida si no: los ocultos ocupan cupo y el usuario no los ve para quitarlos. Solo cuando
            # hace falta espacio se libera el ultimo de ellos; si todos estan a la vista, se rechaza.
            ocultos = [f for f in filas if not _esta_visible(db, id_usuario, id_emp, f, pantallas)]
            if not ocultos:
                raise HTTPException(
                    status_code=400,
                    detail=f"Ya tienes {MAXIMO_FAVORITOS} accesos rápidos. Quita uno para agregar otro.")
            _eliminar_y_compactar(db, id_usuario, id_emp, ocultos[-1])
            filas.remove(ocultos[-1])
        db.add(UsuarioFavorito(id_usuario=id_usuario, id_emp=id_emp, id_menu=obj.id_menu,
                               tipo=obj.tipo, orden=len(filas) + 1))

    db.commit()
    return listar(db, id_usuario, id_emp)


def quitar(db: Session, id_usuario: int, id_emp: int, id_menu: int,
           tipo: str) -> schema_favorito.FavoritosResponse:
    _bloquear_favoritos_del_usuario(db, id_usuario, id_emp)

    fila = _filas(db, id_usuario, id_emp).filter(
        UsuarioFavorito.id_menu == id_menu, UsuarioFavorito.tipo == tipo).first()
    if fila is not None:   # ya no estaba (otra pestana): no es un error
        _eliminar_y_compactar(db, id_usuario, id_emp, fila)

    db.commit()
    return listar(db, id_usuario, id_emp)
