from fastapi import HTTPException
from sqlalchemy import desc, func, or_, text
from sqlalchemy.orm import Session , joinedload
from . import model_docum, schema_docum
from app.modules.core.sucursales.model_sucursal import Sucursal
from app.modules.comercial.resoluciones.model_resolucion import Resolucion
from app.modules.comercial.resoluciones import repository_resolucion
from app.core.Facturaelectronica import repository_facturacionelectronica

MAX_LOGS_AUDITORIA = 10

# Tipos de documento de venta permitidos y la clase (m_documventas.clase_docum) a
# la que pertenece cada uno. Son pocos y fijos, por eso no hay maestro: la clase
# NO se deja a gusto del cliente, siempre se deriva del documento (igual que
# "secuencia"). El frontend (form-documento-venta) tiene la misma lista para
# poblar el select; si se agrega un tipo nuevo hay que tocar los dos lados.
CLASE_POR_DOCUMENTO = {
    "Contado": "Factura",
    "Credito": "Factura",
    "Nota Credito": "NotaCredito",
    "Nota Debito": "NotaDebito",
}

def _clase_de_documento(documento: str) -> str:
    clase = CLASE_POR_DOCUMENTO.get(documento)
    if clase is None:
        raise HTTPException(
            status_code=400,
            detail=f"Documento no valido: '{documento}'. Debe ser uno de: {', '.join(CLASE_POR_DOCUMENTO)}.")
    return clase

def _limitar_logs(logs: list) -> list:
    return logs[-MAX_LOGS_AUDITORIA:] if logs else logs


def consulta_x_documento(db: Session, id_emp: int, id_sucursal: int, documento: str):
    return db.query(model_docum.DocumentoVenta).filter(
        model_docum.DocumentoVenta.id_emp == id_emp,
        model_docum.DocumentoVenta.id_sucursal_emp == id_sucursal,
        func.lower(model_docum.DocumentoVenta.documento) == documento.lower()
    ).first()

# Resuelve el documento de venta y toma el siguiente numero de su resolucion.
# Devuelve (documento canonico, serie, numero, id_resolucion). NO hace commit: el
# consecutivo queda dentro de la transaccion de quien lo pide (venta, nota), asi un
# rollback lo devuelve y no quedan huecos (ver repository_resolucion.tomar_numero).
# Si el proveedor de facturacion electronica de la empresa asigna el numero fiscal, no se
# toma ninguno: serie y numero quedan en None (pendientes) y llegan al validar la factura.
def tomar_numero_documento(db: Session, id_emp: int, id_sucursal: int, documento: str, clase: str):
    docum = consulta_x_documento(db, id_emp, id_sucursal, documento)
    if not docum:
        raise HTTPException(
            status_code=404,
            detail=f"No se encontró el documento '{documento}' para la empresa y sucursal especificadas.")
    if docum.clase_docum != clase:
        raise HTTPException(
            status_code=400,
            detail=f"El documento '{docum.documento}' es de clase {docum.clase_docum}; aquí se requiere uno de clase {clase}.")
    if repository_facturacionelectronica.proveedor_asigna_numero(db, id_emp, docum.clase_docum):
        return docum, None, None, docum.id_resolucion
    serie, numero = repository_resolucion.tomar_numero(db, docum.id_resolucion, id_emp)
    return docum, serie, numero, docum.id_resolucion

#Paginacion
def get_documentos_paginated(db: Session, page: int, size: int, idempresa: int, texto: str = None):
    query = db.query(model_docum.DocumentoVenta).filter(model_docum.DocumentoVenta.id_emp == idempresa)

    if texto:
        patron = f"%{texto}%"
        query = query.filter(
            or_(
                model_docum.DocumentoVenta.documento.ilike(patron),
                model_docum.DocumentoVenta.descripcion.ilike(patron)
            )
        )

    total_records = query.count()

    offset = page * size
    items = query\
        .options(joinedload(model_docum.DocumentoVenta.sucursal), joinedload(model_docum.DocumentoVenta.resolucion))\
        .order_by(desc(model_docum.DocumentoVenta.fecha_mod))\
        .offset(offset)\
        .limit(size)\
        .all()

    total_pages = (total_records + size - 1) // size

    return {
        "content": items,
        "totalElements": total_records,
        "totalPages": total_pages,
        "number": page,
        "size": size
    }

# Obtener un documento de venta por su llave compuesta
def get_documento_by_key(db: Session, id_emp: int, id_sucursal_emp: int, documento: str):
    return db.query(model_docum.DocumentoVenta).filter(
        model_docum.DocumentoVenta.id_emp == id_emp,
        model_docum.DocumentoVenta.id_sucursal_emp == id_sucursal_emp,
        model_docum.DocumentoVenta.documento == documento
    ).options(joinedload(model_docum.DocumentoVenta.sucursal), joinedload(model_docum.DocumentoVenta.resolucion)).first()

# Documentos activos de una sucursal filtrados por clase (ej. 'NotaCredito'),
# analogo a sucursalesxBodegas (clase='Factura') pero para otros modulos
# transaccionales que necesitan su propio combo de "Documento" (nota credito,
# futura nota debito) sin tocar el endpoint que ya usa venta-directa/POS.
def get_documentos_combo(db: Session, id_emp: int, id_sucursal_emp: int, clase: str):
    return db.query(model_docum.DocumentoVenta).filter(
        model_docum.DocumentoVenta.id_emp == id_emp,
        model_docum.DocumentoVenta.id_sucursal_emp == id_sucursal_emp,
        model_docum.DocumentoVenta.clase_docum == clase,
        model_docum.DocumentoVenta.activo == 'S'
    ).all()

# El codigo de numerador (md_numeradores.codigo) NO se deja como texto libre
# escrito por el usuario: antes de que existiera md_numeradores este campo se
# usaba distinto, y dejarlo editable a mano permite que dos documentos
# distintos (ej. "Contado" en dos sucursales diferentes) terminen compartiendo
# el mismo consecutivo por accidente (un simple copy-paste). Se deriva siempre
# de "documento-codSucursal" (ej. "Credito-01"), usando el codigo real de la
# sucursal (cod_sucursal), no su id interno - el campo que mande el cliente se
# ignora. md_numeradores.siguiente_numerador() ya crea la fila sola la primera
# vez que se usa este codigo, no hace falta sembrarla aparte.
def _calcular_secuencia(db: Session, id_emp: int, id_sucursal_emp: int, documento: str) -> str:
    cod_sucursal = db.query(Sucursal.cod_sucursal).filter(
        Sucursal.id == id_sucursal_emp, Sucursal.id_emp == id_emp
    ).scalar()
    return f"{documento}-{cod_sucursal}"

# La resolucion elegida debe ser de la empresa, de la misma clase que el documento,
# de toda la empresa o de la misma sucursal, y estar activa. La actividad solo se
# exige al elegirla (documento nuevo o resolucion distinta): un documento que sigue
# apuntando a una resolucion ya desactivada (p. ej. tras una renovacion) debe poder
# seguir editandose.
def _resolver_resolucion(db: Session, obj: schema_docum.MDocumVentasCreate,
                         id_resolucion_actual: int = None) -> Resolucion:
    resolucion = db.query(Resolucion).filter(
        Resolucion.id == obj.id_resolucion, Resolucion.id_emp == obj.id_emp).first()
    if resolucion is None:
        raise HTTPException(status_code=400, detail="La resolución seleccionada no existe para esta empresa.")

    clase = _clase_de_documento(obj.documento)
    if resolucion.clase_docum != clase:
        raise HTTPException(
            status_code=400,
            detail=f"La resolución {resolucion.prefijo} es de clase {resolucion.clase_docum}; "
                   f"el documento '{obj.documento}' requiere una de clase {clase}.")
    if resolucion.id_sucursal is not None and resolucion.id_sucursal != obj.id_sucursal_emp:
        raise HTTPException(
            status_code=400,
            detail=f"La resolución {resolucion.prefijo} pertenece a otra sucursal.")
    if not resolucion.activo and resolucion.id != id_resolucion_actual:
        raise HTTPException(status_code=400, detail=f"La resolución {resolucion.prefijo} está inactiva.")
    return resolucion

# Crear un documento de venta
def create_documento(db: Session, obj: schema_docum.MDocumVentasCreate):
    resolucion = _resolver_resolucion(db, obj)
    db_documento = model_docum.DocumentoVenta(
        id_emp=obj.id_emp,
        id_sucursal_emp=obj.id_sucursal_emp,
        documento=obj.documento,
        descripcion=obj.descripcion,
        id_resolucion=resolucion.id,
        serie_docum=resolucion.prefijo,
        clase_docum=_clase_de_documento(obj.documento),
        secuencia=_calcular_secuencia(db, obj.id_emp, obj.id_sucursal_emp, obj.documento),
        aplica_pos=obj.aplica_pos,
        activo=obj.activo,
        logs=_limitar_logs([log.model_dump() for log in obj.logs] if obj.logs else []),
        fecha_mod=obj.fecha_mod
    )
    db.add(db_documento)
    db.commit()
    db.refresh(db_documento)
    return db_documento

# Actualizar un documento de venta. id_emp/id_sucursal_emp/documento originales
# identifican la fila (llave compuesta); obj trae los valores nuevos, que pueden
# incluir un "documento" (codigo) distinto - SQLAlchemy actualiza la PK sin problema
# via UPDATE ... SET documento=nuevo WHERE ... documento=original.
def update_documento(db: Session, id_emp: int, id_sucursal_emp: int, documento: str, obj: schema_docum.MDocumVentasCreate):
    db_documento = db.query(model_docum.DocumentoVenta).filter(
        model_docum.DocumentoVenta.id_emp == id_emp,
        model_docum.DocumentoVenta.id_sucursal_emp == id_sucursal_emp,
        model_docum.DocumentoVenta.documento == documento
    ).first()
    if not db_documento:
        return None

    resolucion = _resolver_resolucion(db, obj, db_documento.id_resolucion)
    db_documento.id_sucursal_emp = obj.id_sucursal_emp
    db_documento.documento = obj.documento
    db_documento.descripcion = obj.descripcion
    db_documento.id_resolucion = resolucion.id
    db_documento.serie_docum = resolucion.prefijo
    db_documento.clase_docum = _clase_de_documento(obj.documento)
    db_documento.secuencia = _calcular_secuencia(db, obj.id_emp, obj.id_sucursal_emp, obj.documento)
    db_documento.aplica_pos = obj.aplica_pos
    db_documento.activo = obj.activo
    db_documento.logs = _limitar_logs([log.model_dump() for log in obj.logs] if obj.logs else [])
    db_documento.fecha_mod = obj.fecha_mod

    db.commit()
    db.refresh(db_documento)
    return db_documento

# Eliminar un documento de venta
def delete_documento(db: Session, id_emp: int, id_sucursal_emp: int, documento: str):
    db_documento = db.query(model_docum.DocumentoVenta).filter(
        model_docum.DocumentoVenta.id_emp == id_emp,
        model_docum.DocumentoVenta.id_sucursal_emp == id_sucursal_emp,
        model_docum.DocumentoVenta.documento == documento
    ).first()
    if not db_documento:
        return None

    db.delete(db_documento)
    db.commit()
    return db_documento
