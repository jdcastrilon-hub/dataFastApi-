from typing import Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

TIPOS = ("CLIENTE", "PROVEEDOR")

_ES_CLIENTE = "EXISTS (SELECT 1 FROM public.m_clientes c WHERE c.id_emp = p.id_emp AND c.id_persona = p.id_persona)"
_ES_PROVEEDOR = "EXISTS (SELECT 1 FROM public.m_proveedores v WHERE v.id_emp = p.id_emp AND v.id_persona = p.id_persona)"


def get_paginated(db: Session, page: int, size: int, id_emp: int, tipo: Optional[str] = None,
                  texto: Optional[str] = None):
    """Personas de la empresa que pueden ser tercero de un asiento, con marca de cliente y proveedor.

    `tipo` CLIENTE o PROVEEDOR deja solo las personas de ese tipo (lo que exige una cuenta contable de
    clientes o de proveedores); cualquier otro valor, o ninguno, devuelve todas las personas (empleados no
    tienen maestro propio todavia). `texto` busca por documento o nombre."""
    condiciones = ["p.id_emp = :id_emp"]
    parametros = {"id_emp": id_emp}
    if tipo == "CLIENTE":
        condiciones.append(_ES_CLIENTE)
    elif tipo == "PROVEEDOR":
        condiciones.append(_ES_PROVEEDOR)
    if texto and texto.strip():
        condiciones.append("(p.cod_tit ILIKE :patron OR p.nombre_completo ILIKE :patron)")
        parametros["patron"] = f"%{texto.strip()}%"
    donde = " AND ".join(condiciones)

    total = db.execute(text(f"SELECT COUNT(*) FROM public.m_personas p WHERE {donde}"), parametros).scalar()
    filas = db.execute(text(f"""
        SELECT p.id_persona, p.cod_tit, p.nombre_completo,
               {_ES_CLIENTE} AS es_cliente, {_ES_PROVEEDOR} AS es_proveedor
          FROM public.m_personas p
         WHERE {donde}
         ORDER BY p.nombre_completo, p.id_persona
         OFFSET :offset LIMIT :limit"""), {**parametros, "offset": page * size, "limit": size}).all()

    return {
        "content": filas,
        "totalElements": total,
        "totalPages": (total + size - 1) // size,
        "number": page,
        "size": size
    }
