from typing import Any, Dict, Optional

from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.core.Facturaelectronica import capacidades
from app.modules.core.empresas import model_empresa, repository_empresa
from . import model_confimpresion as models, schema_confimpresion as schemas


def get_conf(db: Session, id_emp: int) -> Optional[models.ConfImpresion]:
    return db.query(models.ConfImpresion).filter(models.ConfImpresion.id_emp == id_emp).first()


def tiene_logo(db: Session, id_emp: int) -> bool:
    return db.query(model_empresa.EmpresaLogo.id_emp).filter(model_empresa.EmpresaLogo.id_emp == id_emp).first() is not None


def respuesta_conf(db: Session, id_emp: int) -> schemas.ConfImpresionRespuesta:
    """Configuracion de la empresa; si todavia no se ha guardado, los valores por defecto."""
    conf = get_conf(db, id_emp)
    base = schemas.ConfImpresionGuardar.model_validate(conf) if conf is not None else schemas.ConfImpresionGuardar()
    return schemas.ConfImpresionRespuesta(**base.model_dump(), tiene_logo=tiene_logo(db, id_emp))


def upsert_conf(db: Session, id_emp: int, obj: schemas.ConfImpresionGuardar) -> None:
    conf = get_conf(db, id_emp)
    if conf is None:
        conf = models.ConfImpresion(id_emp=id_emp)
        db.add(conf)
    conf.usar_logo = obj.usar_logo
    conf.ancho_papel = obj.ancho_papel
    conf.texto_pie = obj.texto_pie.strip()
    conf.mostrar_regimen = obj.mostrar_regimen
    conf.mostrar_ciiu = obj.mostrar_ciiu
    conf.fecha_mod = func.now()
    db.commit()


def datos_impresion(db: Session, id_emp: int) -> Dict[str, Any]:
    """Paquete de impresion de la empresa activa (ver DatosImpresion). Solo lee de la base: no llama al proveedor."""
    empresa = db.query(model_empresa.Empresa).filter(model_empresa.Empresa.id_emp == id_emp).one()
    conf = respuesta_conf(db, id_emp)

    sucursales = db.execute(text("""
        SELECT s.id AS id_sucursal, s.nom_sucursal AS nombre, s.direccion, s.telefono,
               c.nom_ciudad AS ciudad, d.nom_dpto AS departamento
        FROM m_sucursales s
        LEFT JOIN m_ciudades c ON c.id_ciudad = s.id_ciudad
        LEFT JOIN m_departamentos d ON d.id_departamento = c.id_departamento
        WHERE s.id_emp = :id_emp AND s.activo
        ORDER BY s.id
    """), {"id_emp": id_emp}).mappings().all()

    proveedor = db.execute(text("""
        SELECT p.nombre, p.razon_social, p.nit
        FROM m_facturacionelectronica f JOIN m_proveedor_fe p ON p.id = f.id_proveedor
        WHERE f.id_emp = :id_emp
    """), {"id_emp": id_emp}).mappings().first()

    return {
        "razonSocial": empresa.razon_social, "nombreComercial": empresa.nom_emp, "nit": empresa.nit,
        "correo": empresa.correo,
        "regimenFiscal": empresa.regimen_fiscal if conf.mostrar_regimen else None,
        "codigoCiiu": empresa.codigo_ciiu if conf.mostrar_ciiu else None,
        "sucursales": [dict(s) for s in sucursales],
        "anchoPapel": conf.ancho_papel, "textoPie": conf.texto_pie,
        "logo": repository_empresa.logo_datos(db, id_emp) if conf.usar_logo else None,
        "proveedor": dict(proveedor) if proveedor else None,
        "software": {"nombre": capacidades.SOFTWARE_NOMBRE, "nit": capacidades.SOFTWARE_NIT},
    }
