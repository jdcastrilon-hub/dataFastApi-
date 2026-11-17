from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from app.database import get_db
from app.core.auth import security
from app.core.auth.permisos import verificar_permiso
from . import repository_confcontable, schema_confcontable

# Codigos de formulario en md_menu (matriz de permisos)
MENU_CODIGO = "CON_CONF"
# Cerrar/reabrir periodos es un permiso aparte (formulario oculto en el sidebar) para
# poder dejarlo solo en manos del contador.
MENU_CIERRE = "CON_CIERRE"

router = APIRouter(
    prefix="/contabilidad/confcontable",
    tags=["Contabilidad - Configuracion"])


@router.get("/search", response_model=schema_confcontable.ConfContableBase)
def obtener_conf(
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Configuracion contable de la empresa activa. Singleton: sin fila guardada devuelve los
    valores por defecto en vez de un 404."""
    return repository_confcontable.get_conf(db, contexto.id_emp)


@router.put("/save")
def guardar_conf(
    obj: schema_confcontable.ConfContableBase,
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Guarda la configuracion. Cambiar `cerradoHasta` exige ademas el permiso de cierre."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "EDITAR")
    if repository_confcontable.cambia_cierre(db, contexto.id_emp, obj):
        verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CIERRE, "EDITAR")
    repository_confcontable.upsert_conf(db, contexto.id_emp, obj)
    return {"status": "success", "message": "Configuracion contable guardada exitosamente", "data": None}


@router.post("/aplicar-plantilla")
def aplicar_plantilla(
    plantilla: str = Query("COMERCIO"),
    db: Session = Depends(get_db),
    contexto: security.ContextoUsuario = Depends(security.obtener_contexto_actual)):
    """Carga una plantilla de arranque (plan de cuentas, auxiliares, rubros, tipos de comprobante y
    grupos contables). Solo funciona en una empresa sin catalogos contables."""
    verificar_permiso(db, contexto.usuario.id_usuario, contexto.id_emp, MENU_CODIGO, "EDITAR")
    resumen = repository_confcontable.aplicar_plantilla(db, contexto.id_emp, plantilla, contexto.usuario.usuario)
    return {"status": "success", "message": "Plantilla aplicada exitosamente", "data": resumen}
