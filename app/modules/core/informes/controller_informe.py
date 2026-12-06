from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.auth import security
from app.core.auth.permisos import verificar_permiso
from app.database import get_db
from . import repository_informe, schema_informe

router = APIRouter(prefix="/core/informes", tags=["Core - Informes"])

# Pantalla Administracion > Informes (repartir) e interruptor por informe en Administracion > Modulos
MENU_CODIGO = "ADM_REP"
MENU_CODIGO_MODULOS = "ADM_MOD"


def _permiso(db: Session, contexto: security.ContextoUsuario, menu: str, accion: str) -> None:
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, menu, accion)


@router.get("/mis-permisos", response_model=Dict[str, List[str]])
def mis_permisos(db: Session = Depends(get_db),
                 contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Informes y acciones que el usuario puede usar en la empresa activa. Sin permiso de menu: cada quien
    consulta lo suyo."""
    return repository_informe.permisos_efectivos(db, contexto.usuario.id_usuario, contexto.id_emp)


@router.get("/roles", response_model=List[schema_informe.RolInformes])
def listar_roles(db: Session = Depends(get_db),
                 contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    _permiso(db, contexto, MENU_CODIGO, "VER")
    return repository_informe.listar_roles(db, contexto.usuario.id_usuario, contexto.id_emp)


@router.get("/rol/{id_rol}", response_model=schema_informe.PlantillaRolResponse)
def obtener_plantilla(id_rol: int, db: Session = Depends(get_db),
                      contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    _permiso(db, contexto, MENU_CODIGO, "VER")
    return repository_informe.obtener_plantilla(db, id_rol, contexto.usuario.id_usuario, contexto.id_emp)


@router.put("/rol/{id_rol}")
def guardar_plantilla(id_rol: int, cambio: schema_informe.CambioPlantilla, db: Session = Depends(get_db),
                      contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Guarda la plantilla del rol y aplica solo la diferencia a los usuarios de `aplicarA`."""
    _permiso(db, contexto, MENU_CODIGO, "EDITAR")
    aplicados = repository_informe.guardar_plantilla(db, id_rol, cambio, contexto.usuario.id_usuario, contexto.id_emp)
    return {"status": "success", "message": "Plantilla guardada exitosamente",
            "data": {"usuariosActualizados": aplicados}}


@router.get("/usuarios", response_model=List[schema_informe.UsuarioInformes])
def listar_usuarios(id_rol: Optional[int] = Query(None), texto: Optional[str] = Query(None),
                    db: Session = Depends(get_db),
                    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    _permiso(db, contexto, MENU_CODIGO, "VER")
    return repository_informe.listar_usuarios(db, contexto.usuario.id_usuario, contexto.id_emp, id_rol, texto)


@router.get("/usuario/{id_usuario}", response_model=schema_informe.PermisosUsuarioResponse)
def obtener_permisos_usuario(id_usuario: int, db: Session = Depends(get_db),
                             contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    _permiso(db, contexto, MENU_CODIGO, "VER")
    return repository_informe.obtener_permisos_usuario(db, id_usuario, contexto.usuario.id_usuario, contexto.id_emp)


@router.put("/usuario/{id_usuario}")
def guardar_permisos_usuario(id_usuario: int, cambio: schema_informe.CambioPermisos, db: Session = Depends(get_db),
                             contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    _permiso(db, contexto, MENU_CODIGO, "EDITAR")
    repository_informe.guardar_permisos_usuario(db, id_usuario, cambio, contexto.usuario.id_usuario, contexto.id_emp)
    return {"status": "success", "message": "Permisos guardados exitosamente", "data": None}


@router.post("/usuario/{id_usuario}/restablecer")
def restablecer_usuario(id_usuario: int, db: Session = Depends(get_db),
                        contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Deja al usuario con la plantilla de su rol."""
    _permiso(db, contexto, MENU_CODIGO, "EDITAR")
    repository_informe.restablecer_usuario(db, id_usuario, contexto.usuario.id_usuario, contexto.id_emp)
    return {"status": "success", "message": "Permisos restablecidos a la plantilla del rol", "data": None}


@router.get("/empresa", response_model=List[schema_informe.InformeEmpresa])
def informes_empresa(db: Session = Depends(get_db),
                     contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Informes del sistema y si estan encendidos para la empresa activa."""
    _permiso(db, contexto, MENU_CODIGO_MODULOS, "VER")
    return repository_informe.listar_informes_empresa(db, contexto.id_emp)


@router.put("/empresa")
def cambiar_informe_empresa(obj: schema_informe.InformeEmpresaCambio, db: Session = Depends(get_db),
                            contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    _permiso(db, contexto, MENU_CODIGO_MODULOS, "EDITAR")
    repository_informe.cambiar_informe_empresa(db, obj, contexto.id_emp)
    mensaje = "Informe encendido" if obj.activo else "Informe apagado. Los permisos se conservan."
    return {"status": "success", "message": mensaje, "data": None}
