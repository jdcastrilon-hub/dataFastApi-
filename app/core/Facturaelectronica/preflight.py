"""Revision previa a ACTIVAR la facturacion electronica de una empresa.

Devuelve una lista de problemas en lenguaje del usuario; vacia = se puede activar. Mira lo que haria fallar
casi todas las facturas (credenciales, rango, codigos DIAN de los maestros), no cada venta: los datos de
un cliente puntual se revisan al armar cada factura (constructor_documento).
"""
from typing import List, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from . import proveedores, repository_facturacionelectronica as repo
from .proveedor_base import ErrorProveedor
from .schema_facturacionelectronica import ConfFEGuardar


def verificar_activacion(db: Session, id_emp: int, obj: ConfFEGuardar) -> List[str]:
    problemas: List[str] = []
    proveedor = db.query(repo.models.ProveedorFE).filter(repo.models.ProveedorFE.id == obj.id_proveedor).first()
    if proveedor is None:
        return problemas                     # upsert_conf lo rechaza con su propio mensaje

    # Las credenciales que se van a usar: las nuevas, o las guardadas si siguen siendo del mismo proveedor
    credenciales = obj.credenciales.model_dump() if obj.credenciales is not None else None
    if credenciales is None:
        conf = repo.get_conf(db, id_emp)
        if conf is not None and conf.id_proveedor == obj.id_proveedor:
            credenciales = repo.get_credenciales(db, id_emp)
    if not credenciales:
        return problemas                     # upsert_conf pide digitar las credenciales

    # 1) Autentica y hay un rango de facturacion usable
    adaptador, cx = proveedores.conexion_con(proveedor, obj.ambiente, credenciales, id_emp)
    try:
        estado = adaptador.probar_conexion(cx)
    except ErrorProveedor as e:
        return [f"No se pudo consultar al proveedor: {e.detalle}"]
    if not estado.autenticado:
        return [f"Las credenciales no autentican con el proveedor: {estado.detalle or 'acceso denegado'}."]
    activos = [r for r in estado.rangos if r.activo and not r.vencido]
    if not activos:
        problemas.append("El proveedor no tiene un rango de facturación activo y vigente.")
    elif len(activos) > 1:
        ids = [r.id_externo for r in activos]
        enlazados = db.execute(text("""
            SELECT COUNT(*) FROM m_resoluciones
            WHERE id_emp = :id_emp AND clase_docum = 'Factura' AND activo AND id_externo = ANY(:ids)
        """), {"id_emp": id_emp, "ids": ids}).scalar()
        if not enlazados:
            problemas.append("El proveedor tiene varios rangos de facturación activos: enlaza una resolución de factura "
                             "con uno de ellos (campo 'Id del rango en el proveedor').")

    # 2) Codigos DIAN de los maestros que usan las facturas
    medios = [r[0] for r in db.execute(text(
        "SELECT tipo FROM m_mediopagos WHERE id_emp = :id_emp AND cod_dian IS NULL ORDER BY tipo"), {"id_emp": id_emp})]
    if medios:
        problemas.append(f"Medios de pago sin código DIAN: {', '.join(medios)}.")
    unidades = [r[0] for r in db.execute(text("""
        SELECT DISTINCT u.cod_unidad FROM m_articulos a JOIN m_unidades u ON u.id = a.id_unidad
        WHERE a.id_emp = :id_emp AND u.cod_dian IS NULL ORDER BY u.cod_unidad"""), {"id_emp": id_emp})]
    if unidades:
        problemas.append(f"Unidades de medida de artículos sin código DIAN: {', '.join(unidades)}.")
    impuestos = [r[0] for r in db.execute(text("""
        SELECT DISTINCT ti.tipoimpu FROM m_impuesto i JOIN m_tipoimpuesto ti ON ti.id = i.id_tipo
        WHERE i.id_emp = :id_emp AND ti.cod_dian IS NULL ORDER BY ti.tipoimpu"""), {"id_emp": id_emp})]
    if impuestos:
        problemas.append(f"Tipos de impuesto sin código DIAN: {', '.join(impuestos)}.")
    documentos = [r[0] for r in db.execute(text("""
        SELECT DISTINCT td.cod_tipodoc FROM m_clientes c
        JOIN m_personas p ON p.id_persona = c.id_persona JOIN m_tipodocumentos td ON td.id = p.id_tipodoc
        WHERE c.id_emp = :id_emp AND td.cod_dian IS NULL ORDER BY td.cod_tipodoc"""), {"id_emp": id_emp})]
    if documentos:
        problemas.append(f"Tipos de documento de clientes sin código DIAN: {', '.join(documentos)}.")
    return problemas
