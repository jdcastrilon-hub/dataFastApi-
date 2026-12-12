"""Consultas del monitor de facturacion electronica del administrador (auditoria del ciclo con la DIAN). Todo filtra por
empresa. Las edades y tiempos se calculan con el reloj de la BD (now()), igual que el resto del modulo."""
from datetime import date
from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from . import repository_facturacionelectronica as repo

ATRASADA_HORAS = 24          # una factura sin validar con mas de esto se considera atrasada
LATIDO_VIVO_SEG = 60         # el worker escribe su latido cada ciclo (10 s): mas de esto sin latido = detenido

# Filtro por estado de la pantalla -> condicion SQL fija (nunca se concatena lo que manda el cliente)
_FILTRO_ESTADO = {
    "VALIDADA": "e.estado = 'VALIDADA'",
    "PENDIENTE": "e.estado IN ('PENDIENTE', 'ENVIANDO')",
    "ERROR_DATOS": "e.estado = 'ERROR_DATOS'",
    "RECHAZADA": "e.estado = 'RECHAZADA'",
    "POR_ATENDER": "e.estado IN ('PENDIENTE', 'ENVIANDO', 'ERROR_DATOS', 'RECHAZADA')",
    "REVISION": "e.codigo_error = 'REQUIERE_REVISION'",
    "ATRASADAS": f"e.estado <> 'VALIDADA' AND e.creada_en < now() - interval '{ATRASADA_HORAS} hours'",
}


def get_pagina(db: Session, id_emp: int, page: int, size: int, estado: Optional[str] = None, texto: Optional[str] = None,
               desde: Optional[date] = None, hasta: Optional[date] = None) -> Dict[str, Any]:
    donde = ["e.id_emp = :id_emp"]
    params: Dict[str, Any] = {"id_emp": id_emp}
    if estado in _FILTRO_ESTADO:
        donde.append(_FILTRO_ESTADO[estado])
    if texto and texto.strip():
        params["texto"] = f"%{texto.strip()}%"
        params["texto_exacto"] = texto.strip()
        donde.append("(e.reference_code ILIKE :texto OR e.id_trans::text = :texto_exacto "
                     "OR (COALESCE(e.prefijo_fiscal, '') || COALESCE(e.numero_fiscal::text, '')) ILIKE :texto "
                     "OR COALESCE(e.ultimo_error, '') ILIKE :texto)")
    if desde:
        donde.append("e.creada_en::date >= :desde")
        params["desde"] = desde
    if hasta:
        donde.append("e.creada_en::date <= :hasta")
        params["hasta"] = hasta
    clausula = " AND ".join(donde)

    total = db.execute(text(f"SELECT count(*) FROM t_facturaelectronica e WHERE {clausula}"), params).scalar() or 0
    filas = db.execute(text(f"""
        SELECT e.id_trans, e.reference_code AS referencia, e.estado, e.codigo_error, e.intentos, e.ultimo_error AS mensaje,
               CASE WHEN e.numero_fiscal IS NOT NULL THEN COALESCE(e.prefijo_fiscal, '') || e.numero_fiscal::text END AS numero,
               CASE WHEN e.estado = 'PENDIENTE' AND e.intentos < {repo.MAX_INTENTOS_AUTOMATICOS}
                    THEN GREATEST(extract(epoch FROM e.proximo_intento - now()), 0)::int END AS proximo_en_seg,
               (e.estado = 'PENDIENTE' AND e.intentos >= {repo.MAX_INTENTOS_AUTOMATICOS}) AS agotada,
               (extract(epoch FROM now() - e.creada_en) / 60)::int AS edad_min, e.creada_en, e.validada_en,
               f.imp_total AS total, f.vista
        FROM t_facturaelectronica e
        JOIN t_facturas f ON f.id_emp = e.id_emp AND f.id_trans = e.id_trans
        WHERE {clausula}
        ORDER BY e.id DESC
        LIMIT :limite OFFSET :desplazamiento
    """), {**params, "limite": size, "desplazamiento": page * size}).mappings().all()
    return {"total_elements": total, "total_pages": (total + size - 1) // size, "number": page, "size": size,
            "detalles": [dict(f) for f in filas]}


def get_salud(db: Session, id_emp: int) -> Dict[str, Any]:
    latido = db.execute(text("""
        SELECT extract(epoch FROM now() - ultimo_ciclo)::int AS seg, host, pid, procesadas
        FROM t_fe_latido WHERE proceso = 'worker'
    """)).mappings().first()
    worker = {"vivo": False, "ultimo_ciclo_seg": None, "host": None, "pid": None, "procesadas": None}
    if latido is not None:
        worker = {"vivo": latido["seg"] <= LATIDO_VIVO_SEG, "ultimo_ciclo_seg": latido["seg"], "host": latido["host"],
                  "pid": latido["pid"], "procesadas": latido["procesadas"]}

    conteos = {estado: n for estado, n in db.execute(text(
        "SELECT estado, count(*) FROM t_facturaelectronica WHERE id_emp = :e GROUP BY estado"), {"e": id_emp})}
    resumen = db.execute(text(f"""
        SELECT count(*) FILTER (WHERE codigo_error = 'REQUIERE_REVISION') AS revision,
               count(*) FILTER (WHERE estado <> 'VALIDADA' AND creada_en < now() - interval '{ATRASADA_HORAS} hours') AS atrasadas,
               (extract(epoch FROM now() - min(creada_en) FILTER (WHERE estado <> 'VALIDADA')) / 60)::int AS mas_antigua
        FROM t_facturaelectronica WHERE id_emp = :e
    """), {"e": id_emp}).mappings().first()

    conf = repo.get_conf(db, id_emp)
    return {
        "worker": worker, "conteos": conteos,
        "por_atender": sum(conteos.get(k, 0) for k in ("PENDIENTE", "ENVIANDO", "ERROR_DATOS", "RECHAZADA")),
        "atrasadas": resumen["atrasadas"], "mas_antigua_min": resumen["mas_antigua"], "requiere_revision": resumen["revision"],
        "proveedor": conf.proveedor.nombre if conf is not None and conf.proveedor is not None else None,
        "ambiente": conf.ambiente if conf is not None else None, "activa": bool(conf.activo) if conf is not None else False,
        "credenciales_configuradas": bool(conf is not None and repo.get_credenciales(db, id_emp)),
    }


def get_detalle(db: Session, id_emp: int, id_trans: int) -> Optional[Dict[str, Any]]:
    fila = db.execute(text("""
        SELECT e.id_trans, e.reference_code AS referencia, e.estado, e.codigo_error, e.ultimo_error AS mensaje, e.intentos,
               p.nombre AS proveedor,
               CASE WHEN e.numero_fiscal IS NOT NULL THEN COALESCE(e.prefijo_fiscal, '') || e.numero_fiscal::text END AS numero,
               e.cufe, e.qr_url, e.public_url, f.imp_total AS total_nekoor, e.total_proveedor, e.diferencia_total,
               e.resolucion_numero, e.resolucion_fecha, e.resolucion_vigencia_hasta, e.rango_desde, e.rango_hasta, e.prefijo_fiscal,
               e.creada_en, e.validada_en, e.payload, e.respuesta, e.errores_dian
        FROM t_facturaelectronica e
        JOIN t_facturas f ON f.id_emp = e.id_emp AND f.id_trans = e.id_trans
        LEFT JOIN m_proveedor_fe p ON p.id = e.id_proveedor
        WHERE e.id_emp = :e AND e.id_trans = :t
    """), {"e": id_emp, "t": id_trans}).mappings().first()
    if fila is None:
        return None
    d = dict(fila)
    d["max_intentos"] = repo.MAX_INTENTOS_AUTOMATICOS
    d["agotada"] = d["estado"] == "PENDIENTE" and d["intentos"] >= repo.MAX_INTENTOS_AUTOMATICOS
    resolucion = None
    if d["resolucion_numero"]:
        partes = [f"Resolución {d['resolucion_numero']}"]
        if d["resolucion_fecha"]:
            partes[0] += f" del {d['resolucion_fecha'].strftime('%d/%m/%Y')}"
        if d["resolucion_vigencia_hasta"]:
            partes.append(f"vigente hasta {d['resolucion_vigencia_hasta'].strftime('%d/%m/%Y')}")
        if d["rango_desde"] is not None and d["rango_hasta"] is not None:
            partes.append(f"prefijo {d['prefijo_fiscal'] or ''} del {d['rango_desde']} al {d['rango_hasta']}")
        resolucion = ", ".join(partes)
    d["resolucion"] = resolucion
    d["eventos"] = repo.get_eventos(db, id_emp, id_trans)
    return d
