"""Permisos de informes de los monitores: catalogo, interruptor por empresa, plantilla por rol y permisos
por usuario. Spec: docs/tecnica/specs/core/permisos-de-informes.md

- El superadministrador tiene todo, tambien lo apagado (igual que hoy con los modulos).
- Techo de delegacion: quien no es superadministrador solo ve y cambia lo que el mismo tiene, y nunca ve
  informes apagados ni de modulos apagados.
- Los guardados reciben diferencias (agregar / quitar): lo que no se muestra no se puede borrar por omision.
"""
from typing import Dict, List, Optional, Set

from fastapi import HTTPException
from sqlalchemy import func, text
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.auth.permisos import usuario_tiene_permiso
from app.modules.core.empresas.model_empresa import EmpresaXUser
from app.modules.core.menus.model_menu import Menu
from app.modules.core.permisos.model_permiso import MenuPermiso, Permiso, RolPermiso
from app.modules.core.permisos.repository_permiso import get_mis_permisos, modulo_habilitado_para_empresa
from app.modules.core.roles.model_rol import Rol, RolXUsuario
from app.modules.core.roles.repository_rol import usuario_es_superadmin
from app.modules.core.usuarios.model_usuario import Usuario
from . import repository_plantilla, schema_informe
from .model_informe import EmpresaXReporte, Reporte, ReporteAccion, RolReporte, UsuarioReporte

ACCION_VER = 'VER'
MENSAJE_SIN_VER = 'Para otorgar una acción hay que otorgar también «Ver» del informe.'


# ---------------------------------------------------------------- lecturas base

def _catalogo(db: Session) -> List[Reporte]:
    return db.query(Reporte)\
        .options(joinedload(Reporte.menu), selectinload(Reporte.acciones))\
        .filter(Reporte.activo == True)\
        .order_by(Reporte.orden)\
        .all()


def _ids_apagados(db: Session, id_emp: int) -> Set[int]:
    return {f.id_reporte for f in db.query(EmpresaXReporte.id_reporte).filter(
        EmpresaXReporte.id_emp == id_emp, EmpresaXReporte.activo == False)}


def _otorgados_usuario(db: Session, id_usuario: int, id_emp: int) -> Set[int]:
    return {f.id_reporte_accion for f in db.query(UsuarioReporte.id_reporte_accion).filter(
        UsuarioReporte.id_usuario == id_usuario, UsuarioReporte.id_emp == id_emp)}


def _plantilla(db: Session, id_rol: Optional[int]) -> Set[int]:
    if id_rol is None:
        return set()
    return {f.id_reporte_accion for f in db.query(RolReporte.id_reporte_accion).filter(RolReporte.id_rol == id_rol)}


def _techo(db: Session, catalogo: List[Reporte], id_actor: int, id_emp: int, es_superadmin: bool) -> Set[int]:
    """Lo que quien consulta puede ver y cambiar."""
    if es_superadmin:
        return {a.id_reporte_accion for r in catalogo for a in r.acciones}
    propios = _otorgados_usuario(db, id_actor, id_emp)
    apagados = _ids_apagados(db, id_emp)
    return {a.id_reporte_accion
            for r in catalogo
            if r.id_reporte not in apagados and modulo_habilitado_para_empresa(db, id_emp, r.menu.id_modulo)
            for a in r.acciones if a.id_reporte_accion in propios}


def permisos_efectivos(db: Session, id_usuario: int, id_emp: int) -> Dict[str, List[str]]:
    """Lo que el usuario puede usar de verdad, por codigo de informe. Cumple los cuatro niveles: monitor por
    rol, modulo activo, informe encendido y accion otorgada (con VER del informe)."""
    catalogo = _catalogo(db)
    if usuario_es_superadmin(db, id_usuario, id_emp):
        return {r.codigo: [a.codigo for a in r.acciones] for r in catalogo}

    otorgados = _otorgados_usuario(db, id_usuario, id_emp)
    if not otorgados:
        return {}
    apagados = _ids_apagados(db, id_emp)
    # get_mis_permisos ya deja por fuera los modulos apagados
    menus = get_mis_permisos(db, id_usuario, id_emp)

    resultado: Dict[str, List[str]] = {}
    for r in catalogo:
        if r.id_reporte in apagados or ACCION_VER not in menus.get(r.menu.codigo, []):
            continue
        acciones = [a.codigo for a in r.acciones if a.id_reporte_accion in otorgados]
        if ACCION_VER in acciones:
            resultado[r.codigo] = acciones
    return resultado


# ---------------------------------------------------------------- validacion de cada consulta u operacion

# El informe encendido para la empresa, con la accion y "Ver" otorgados al usuario. Devuelve el monitor.
_SQL_PUEDE = text("""
    SELECT m.codigo
    FROM md_reporte r
    JOIN md_menu m ON m.id_menu = r.id_menu
    WHERE r.codigo = :reporte AND r.activo
      AND NOT EXISTS (SELECT 1 FROM md_empresaxreporte x
                      WHERE x.id_emp = :id_emp AND x.id_reporte = r.id_reporte AND NOT x.activo)
      AND (SELECT count(DISTINCT a.codigo)
           FROM md_reporte_accion a
           JOIN md_usuario_reporte u ON u.id_reporte_accion = a.id_reporte_accion
           WHERE a.id_reporte = r.id_reporte AND u.id_usuario = :id_usuario AND u.id_emp = :id_emp
             AND a.codigo IN (:accion, 'VER')) = CASE WHEN :accion = 'VER' THEN 1 ELSE 2 END
""")

MENSAJE_SIN_PERMISO = "No tienes permiso para realizar esta acción"


def puede_informe(db: Session, id_usuario: int, id_emp: int, reporte: str, accion: str) -> bool:
    """Una accion de un informe, con los cuatro niveles. El superadministrador siempre puede."""
    if usuario_es_superadmin(db, id_usuario, id_emp):
        return True
    monitor = db.execute(_SQL_PUEDE, {"reporte": reporte, "accion": accion,
                                      "id_usuario": id_usuario, "id_emp": id_emp}).scalar()
    # usuario_tiene_permiso incluye el modulo apagado y el VER del monitor por rol
    return monitor is not None and usuario_tiene_permiso(db, id_usuario, id_emp, monitor, ACCION_VER)


def verificar_informe(db: Session, id_usuario: int, id_emp: int, *alternativas: str) -> None:
    """Cada alternativa es "CODIGO_INFORME.ACCION" y basta con una: asi las consultas que comparten varios
    informes sirven a quien tenga la accion en cualquiera de ellos."""
    for alternativa in alternativas:
        reporte, accion = alternativa.split('.')
        if puede_informe(db, id_usuario, id_emp, reporte, accion):
            return
    raise HTTPException(status_code=403, detail=MENSAJE_SIN_PERMISO)


def _menus_con_acceso(db: Session, id_rol: Optional[int]) -> Set[int]:
    """id_menu de las pantallas a las que el rol puede entrar (VER en la matriz de Permisos)."""
    if id_rol is None:
        return set()
    filas = db.query(MenuPermiso.id_menu)\
        .join(RolPermiso, RolPermiso.id_menu_permiso == MenuPermiso.id_menu_permiso)\
        .join(Permiso, Permiso.id_permiso == MenuPermiso.id_permiso)\
        .filter(RolPermiso.id_rol == id_rol, Permiso.codigo == ACCION_VER)
    return {f.id_menu for f in filas}


def _arbol(db: Session, id_emp: int, catalogo: List[Reporte], visibles: Set[int], otorgados: Set[int],
           id_rol: Optional[int], plantilla: Optional[Set[int]] = None) -> List[schema_informe.MonitorArbol]:
    apagados = _ids_apagados(db, id_emp)
    accesos = _menus_con_acceso(db, id_rol)
    monitores: Dict[int, schema_informe.MonitorArbol] = {}

    for r in catalogo:
        acciones = [
            schema_informe.AccionInforme(
                id_reporte_accion=a.id_reporte_accion, codigo=a.codigo, nombre=a.nombre, modifica=a.modifica,
                otorgado=a.id_reporte_accion in otorgados,
                en_plantilla=None if plantilla is None else a.id_reporte_accion in plantilla)
            for a in r.acciones if a.id_reporte_accion in visibles]
        if not acciones:
            continue
        menu: Menu = r.menu
        if menu.id_menu not in monitores:
            monitores[menu.id_menu] = schema_informe.MonitorArbol(
                codigo=menu.codigo, nombre=menu.nombre, id_modulo=menu.id_modulo,
                modulo_activo=modulo_habilitado_para_empresa(db, id_emp, menu.id_modulo),
                acceso_rol=menu.id_menu in accesos, informes=[])
        monitores[menu.id_menu].informes.append(schema_informe.InformeArbol(
            id_reporte=r.id_reporte, codigo=r.codigo, nombre=r.nombre,
            apagado=r.id_reporte in apagados, acciones=acciones))
    return list(monitores.values())


# ---------------------------------------------------------------- quien se puede editar

def _ids_superadmin(db: Session, id_emp: int) -> Set[int]:
    filas = db.query(RolXUsuario.id_usuario).join(Rol, Rol.id_rol == RolXUsuario.id_rol)\
        .filter(Rol.id_emp == id_emp, Rol.es_superadmin == True, Rol.activo == True)
    return {f.id_usuario for f in filas}


def _usuarios_editables(db: Session, id_emp: int, id_actor: int, id_rol: Optional[int] = None,
                        texto: Optional[str] = None) -> List[Usuario]:
    """Usuarios activos de la empresa, sin superadministradores ni quien consulta."""
    consulta = db.query(Usuario)\
        .join(EmpresaXUser, EmpresaXUser.id_usuario == Usuario.id_usuario)\
        .filter(EmpresaXUser.id_emp == id_emp, EmpresaXUser.activo == True, Usuario.activo == True,
                Usuario.id_usuario != id_actor)
    excluidos = _ids_superadmin(db, id_emp)
    if excluidos:
        consulta = consulta.filter(Usuario.id_usuario.notin_(excluidos))
    if id_rol is not None:
        consulta = consulta.join(RolXUsuario, RolXUsuario.id_usuario == Usuario.id_usuario)\
            .filter(RolXUsuario.id_rol == id_rol)
    if texto:
        patron = f"%{texto}%"
        consulta = consulta.filter(Usuario.usuario.ilike(patron) | Usuario.nom_usuario.ilike(patron))
    return consulta.order_by(func.lower(Usuario.nom_usuario), Usuario.id_usuario).all()


def _rol_de_la_empresa(db: Session, id_rol: int, id_emp: int) -> Rol:
    rol = db.query(Rol).filter(Rol.id_rol == id_rol, Rol.id_emp == id_emp, Rol.es_superadmin == False).first()
    if rol is None:
        raise HTTPException(status_code=404, detail="Rol no encontrado")
    return rol


def _usuario_destino(db: Session, id_usuario: int, id_emp: int) -> Usuario:
    usuario = db.query(Usuario)\
        .join(EmpresaXUser, EmpresaXUser.id_usuario == Usuario.id_usuario)\
        .filter(Usuario.id_usuario == id_usuario, EmpresaXUser.id_emp == id_emp, EmpresaXUser.activo == True)\
        .first()
    if usuario is None or id_usuario in _ids_superadmin(db, id_emp):
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    return usuario


def _es_mi_rol(db: Session, id_actor: int, id_emp: int, id_rol: int) -> bool:
    return repository_plantilla.rol_de_informes(db, id_actor, id_emp) == id_rol


# ---------------------------------------------------------------- diferencias

def _diferencia(catalogo: List[Reporte], actual: Set[int], cambio: schema_informe.CambioPermisos,
                techo: Set[int]) -> tuple[Set[int], Set[int]]:
    """(agregados, quitados) reales sobre `actual`, limitados al techo. Lo que se pida fuera del techo se
    ignora (mismo criterio que la matriz de Permisos). Quitar «Ver» arrastra las demas acciones del informe."""
    agregados = (set(cambio.agregar) & techo) - actual
    quitados = set(cambio.quitar) & techo & actual

    for r in catalogo:
        ids = {a.id_reporte_accion for a in r.acciones}
        ver = {a.id_reporte_accion for a in r.acciones if a.codigo == ACCION_VER}
        if ver & quitados:
            quitados |= ids & actual & techo

    resultado = (actual | agregados) - quitados
    for r in catalogo:
        ids = {a.id_reporte_accion for a in r.acciones}
        ver = {a.id_reporte_accion for a in r.acciones if a.codigo == ACCION_VER}
        if agregados & ids and not ver & resultado:
            raise HTTPException(status_code=400, detail=MENSAJE_SIN_VER)
    return agregados, quitados


def _grabar_usuario(db: Session, id_usuario: int, id_emp: int, agregar: Set[int], quitar: Set[int],
                    id_actor: int) -> None:
    if quitar:
        db.query(UsuarioReporte).filter(
            UsuarioReporte.id_usuario == id_usuario, UsuarioReporte.id_emp == id_emp,
            UsuarioReporte.id_reporte_accion.in_(quitar)).delete(synchronize_session=False)
    for id_accion in agregar:
        db.add(UsuarioReporte(id_usuario=id_usuario, id_emp=id_emp, id_reporte_accion=id_accion,
                              otorgado_por=id_actor))


def _aplicar_diferencia_a_usuario(db: Session, catalogo: List[Reporte], id_usuario: int, id_emp: int,
                                  agregados: Set[int], quitados: Set[int], techo: Set[int], id_actor: int) -> None:
    """Lleva a un usuario lo que cambio en la plantilla, sin tocar sus demas ajustes."""
    actual = _otorgados_usuario(db, id_usuario, id_emp)
    quitar = quitados & actual
    agregar = agregados - actual
    for r in catalogo:
        ids = {a.id_reporte_accion for a in r.acciones}
        ver = {a.id_reporte_accion for a in r.acciones if a.codigo == ACCION_VER}
        if ver & quitar:
            quitar |= ids & actual & techo
        # Si al usuario le quitaron este informe, no se le agregan acciones sueltas que no podria usar
        if not ver & ((actual | agregar) - quitar):
            agregar -= ids
    _grabar_usuario(db, id_usuario, id_emp, agregar, quitar, id_actor)


# ---------------------------------------------------------------- plantilla por rol

def listar_roles(db: Session, id_actor: int, id_emp: int) -> List[schema_informe.RolInformes]:
    superadmin = usuario_es_superadmin(db, id_actor, id_emp)
    mi_rol = repository_plantilla.rol_de_informes(db, id_actor, id_emp)
    roles = db.query(Rol).filter(Rol.id_emp == id_emp, Rol.activo == True, Rol.es_superadmin == False)\
        .order_by(Rol.nombre).all()
    return [schema_informe.RolInformes(
        id_rol=r.id_rol, nombre=r.nombre,
        usuarios=len(_usuarios_editables(db, id_emp, id_actor, id_rol=r.id_rol)),
        puede_editar_plantilla=superadmin or r.id_rol != mi_rol) for r in roles]


def obtener_plantilla(db: Session, id_rol: int, id_actor: int, id_emp: int) -> schema_informe.PlantillaRolResponse:
    rol = _rol_de_la_empresa(db, id_rol, id_emp)
    superadmin = usuario_es_superadmin(db, id_actor, id_emp)
    catalogo = _catalogo(db)
    techo = _techo(db, catalogo, id_actor, id_emp, superadmin)
    return schema_informe.PlantillaRolResponse(
        id_rol=rol.id_rol, nombre=rol.nombre,
        puede_editar=superadmin or not _es_mi_rol(db, id_actor, id_emp, id_rol),
        monitores=_arbol(db, id_emp, catalogo, techo, _plantilla(db, id_rol), id_rol),
        usuarios=[schema_informe.UsuarioDeRol(id_usuario=u.id_usuario, usuario=u.usuario, nombre=u.nom_usuario)
                  for u in _usuarios_editables(db, id_emp, id_actor, id_rol=id_rol)])


def guardar_plantilla(db: Session, id_rol: int, cambio: schema_informe.CambioPlantilla, id_actor: int,
                      id_emp: int) -> int:
    """Guarda la plantilla y lleva la diferencia a los usuarios elegidos. Devuelve a cuantos se aplico."""
    # Serializa los cambios de la plantilla de este rol hasta el commit
    db.query(Rol.id_rol).filter(Rol.id_rol == id_rol).with_for_update().all()
    _rol_de_la_empresa(db, id_rol, id_emp)
    superadmin = usuario_es_superadmin(db, id_actor, id_emp)
    if not superadmin and _es_mi_rol(db, id_actor, id_emp, id_rol):
        raise HTTPException(status_code=403, detail="No puedes cambiar la plantilla de tu propio rol.")

    catalogo = _catalogo(db)
    techo = _techo(db, catalogo, id_actor, id_emp, superadmin)
    agregados, quitados = _diferencia(catalogo, _plantilla(db, id_rol), cambio, techo)

    if quitados:
        db.query(RolReporte).filter(RolReporte.id_rol == id_rol, RolReporte.id_reporte_accion.in_(quitados))\
            .delete(synchronize_session=False)
    for id_accion in agregados:
        db.add(RolReporte(id_rol=id_rol, id_reporte_accion=id_accion, otorgado_por=id_actor))

    elegidos: Set[int] = set()
    if agregados or quitados:
        miembros = {u.id_usuario for u in _usuarios_editables(db, id_emp, id_actor, id_rol=id_rol)}
        elegidos = set(cambio.aplicar_a) & miembros
        for id_usuario in sorted(elegidos):
            _aplicar_diferencia_a_usuario(db, catalogo, id_usuario, id_emp, agregados, quitados, techo, id_actor)

    db.commit()
    return len(elegidos)


# ---------------------------------------------------------------- permisos por usuario

def _rol_y_nombre(db: Session, id_usuario: int, id_emp: int) -> tuple[Optional[int], Optional[str]]:
    id_rol = repository_plantilla.rol_de_informes(db, id_usuario, id_emp)
    nombre = db.query(Rol.nombre).filter(Rol.id_rol == id_rol).scalar() if id_rol is not None else None
    return id_rol, nombre


def listar_usuarios(db: Session, id_actor: int, id_emp: int, id_rol: Optional[int] = None,
                    texto: Optional[str] = None) -> List[schema_informe.UsuarioInformes]:
    catalogo = _catalogo(db)
    techo = _techo(db, catalogo, id_actor, id_emp, usuario_es_superadmin(db, id_actor, id_emp))
    resultado = []
    for u in _usuarios_editables(db, id_emp, id_actor, id_rol=id_rol, texto=texto):
        rol, nombre_rol = _rol_y_nombre(db, u.id_usuario, id_emp)
        propios = _otorgados_usuario(db, u.id_usuario, id_emp) & techo
        if not propios:
            estado = 'SIN_INFORMES'
        else:
            estado = 'IGUAL_AL_ROL' if propios == _plantilla(db, rol) & techo else 'CON_AJUSTES'
        resultado.append(schema_informe.UsuarioInformes(
            id_usuario=u.id_usuario, usuario=u.usuario, nombre=u.nom_usuario, id_rol=rol,
            nom_rol=nombre_rol, estado=estado))
    return resultado


def obtener_permisos_usuario(db: Session, id_usuario: int, id_actor: int,
                             id_emp: int) -> schema_informe.PermisosUsuarioResponse:
    if id_usuario == id_actor:
        raise HTTPException(status_code=403, detail="No puedes cambiar tus propios permisos de informes.")
    usuario = _usuario_destino(db, id_usuario, id_emp)
    catalogo = _catalogo(db)
    techo = _techo(db, catalogo, id_actor, id_emp, usuario_es_superadmin(db, id_actor, id_emp))
    id_rol, nom_rol = _rol_y_nombre(db, id_usuario, id_emp)
    return schema_informe.PermisosUsuarioResponse(
        id_usuario=usuario.id_usuario, usuario=usuario.usuario, nombre=usuario.nom_usuario,
        id_rol=id_rol, nom_rol=nom_rol,
        monitores=_arbol(db, id_emp, catalogo, techo, _otorgados_usuario(db, id_usuario, id_emp), id_rol,
                         plantilla=_plantilla(db, id_rol)))


def _bloquear_usuario(db: Session, id_usuario: int, id_emp: int) -> None:
    """Serializa los cambios de informes de este usuario en esta empresa hasta el commit."""
    db.query(EmpresaXUser.id_usuario).filter(
        EmpresaXUser.id_usuario == id_usuario, EmpresaXUser.id_emp == id_emp).with_for_update().all()


def guardar_permisos_usuario(db: Session, id_usuario: int, cambio: schema_informe.CambioPermisos,
                             id_actor: int, id_emp: int) -> None:
    if id_usuario == id_actor:
        raise HTTPException(status_code=403, detail="No puedes cambiar tus propios permisos de informes.")
    _bloquear_usuario(db, id_usuario, id_emp)
    _usuario_destino(db, id_usuario, id_emp)
    catalogo = _catalogo(db)
    techo = _techo(db, catalogo, id_actor, id_emp, usuario_es_superadmin(db, id_actor, id_emp))
    agregados, quitados = _diferencia(catalogo, _otorgados_usuario(db, id_usuario, id_emp), cambio, techo)
    _grabar_usuario(db, id_usuario, id_emp, agregados, quitados, id_actor)
    db.commit()


def restablecer_usuario(db: Session, id_usuario: int, id_actor: int, id_emp: int) -> None:
    if id_usuario == id_actor:
        raise HTTPException(status_code=403, detail="No puedes cambiar tus propios permisos de informes.")
    _bloquear_usuario(db, id_usuario, id_emp)
    _usuario_destino(db, id_usuario, id_emp)
    id_rol = repository_plantilla.rol_de_informes(db, id_usuario, id_emp)
    if id_rol is None:
        raise HTTPException(status_code=400, detail="El usuario no tiene rol: no hay plantilla para restablecer.")
    repository_plantilla.reemplazar_por_plantilla(db, id_usuario, id_emp, id_rol, id_actor)
    db.commit()


# ---------------------------------------------------------------- interruptor por empresa

def listar_informes_empresa(db: Session, id_emp: int) -> List[schema_informe.InformeEmpresa]:
    apagados = _ids_apagados(db, id_emp)
    return [schema_informe.InformeEmpresa(
        id_reporte=r.id_reporte, codigo=r.codigo, nombre=r.nombre, id_modulo=r.menu.id_modulo,
        activo=r.id_reporte not in apagados) for r in _catalogo(db)]


def cambiar_informe_empresa(db: Session, obj: schema_informe.InformeEmpresaCambio, id_emp: int) -> None:
    """Apaga o enciende un informe completo. No borra permisos ni plantillas."""
    if db.query(Reporte.id_reporte).filter(Reporte.id_reporte == obj.id_reporte, Reporte.activo == True).first() is None:
        raise HTTPException(status_code=404, detail="Informe no encontrado")
    fila = db.query(EmpresaXReporte).filter(
        EmpresaXReporte.id_emp == id_emp, EmpresaXReporte.id_reporte == obj.id_reporte).first()
    if fila is None:
        db.add(EmpresaXReporte(id_emp=id_emp, id_reporte=obj.id_reporte, activo=obj.activo))
    else:
        fila.activo = obj.activo
    db.commit()
