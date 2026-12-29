"""comercial: la venta a credito alimenta la cartera del cliente

Revision ID: a4f9c2d7e615
Revises: f3a8c5d1b749
Create Date: 2026-12-22 00:00:00.000000

Hasta ahora una factura a credito pedia medio de pago y caja y quedaba registrada como plata recibida; la deuda no
se anotaba en ninguna parte. Desde aqui (factura directa y, mas adelante, factura de servicio):

  - sp_comercial_ventapos anota la deuda en p_carteraclientes (el trigger mantiene s_carteraclientes). El POS
    (vista 'VentaPOS') queda como estaba.
  - nro_docum de la cartera = codigo_unico de la factura: la columna es NOT NULL y con facturacion electronica el
    numero fiscal llega despues.
  - Medio de pago «Credito» por empresa (m_mediopagos.es_credito), codigo DIAN 1 «no definido»: la factura
    electronica exige uno. No se ofrece en los combos; el servidor lo pone solo en las ventas a credito.
  - sp_core_nuevaempresa crea ese medio en cada empresa nueva.

Las rutinas se editan en vivo fuera de Alembic: aqui solo se agrega un fragmento sobre la definicion VIGENTE.
Las facturas a credito anteriores no se cargan a cartera (eran de prueba y ya figuran como plata recibida).
"""
import re

from alembic import op
from sqlalchemy import text


# revision identifiers, used by Alembic.
revision = 'a4f9c2d7e615'
down_revision = 'f3a8c5d1b749'
branch_labels = None
depends_on = None

_MARCA_CARTERA = "-- CARTERA: venta a credito"
_FIN_CARTERA = "-- FIN CARTERA"
_FRAGMENTO_CARTERA = f"""
                    {_MARCA_CARTERA} (no aplica al POS). Al volver a grabar se borra y se anota de nuevo.
                    delete from p_carteraclientes where id_trans=parm_trans and documento='Credito';
                    INSERT INTO public.p_carteraclientes(
                        id_trans, linea, id_emp, id_cliente, documento, nro_docum, fec_doc, fec_venc,
                        importe, signo, vista, fecha_mod)
                    SELECT f.id_trans, 1, f.id_emp, f.id_cliente, f.documento, COALESCE(f.codigo_unico, f.nro_docum)::integer,
                        f.fec_doc, f.fec_venc, f.imp_total, 1, f.vista, f.fecha_mod
                    FROM t_facturas f
                    WHERE f.id_trans = parm_trans AND f.documento = 'Credito' AND f.vista <> 'VentaPOS' AND f.imp_total > 0;
                    {_FIN_CARTERA}
"""

_MARCA_MEDIO = "-- Medio de pago Credito"
_FRAGMENTO_MEDIO = f"""
            {_MARCA_MEDIO}: lo usa el servidor en las ventas a credito (no se ofrece en los combos).
            INSERT INTO public.m_mediopagos (id_emp, tipo, orden, cod_dian, es_credito, logs, fecha_mod)
            VALUES (p_id_emp, 'Crédito', 99, '1', true, v_logs, now())
            ON CONFLICT (id_emp, tipo) DO NOTHING;
"""
# Despues del alta del Efectivo (debe coincidir exactamente una vez)
_ANCLA_MEDIO = r"(VALUES \(p_id_emp, 'Efectivo', 1, '10', v_logs, now\(\)\)\s+ON CONFLICT \(id_emp, tipo\) DO NOTHING;[ \t]*\n)"


def _definicion(conn, rutina: str) -> str:
    filas = conn.execute(text(
        "SELECT pg_get_functiondef(p.oid) FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'public' AND p.proname = :n"), {"n": rutina}).fetchall()
    if len(filas) != 1:
        raise RuntimeError(f"{rutina}: se esperaba una sola definicion y hay {len(filas)}")
    return filas[0][0]


def _guardar(conn, definicion: str) -> None:
    # Cursor directo (sin parametros): la definicion trae % y : que text() intentaria interpretar
    cursor = conn.connection.cursor()
    try:
        cursor.execute(definicion)
    finally:
        cursor.close()


def _insertar(conn, rutina: str, marca: str, patron: str, reemplazo) -> None:
    definicion = _definicion(conn, rutina)
    if marca in definicion:
        return  # ya aplicado
    definicion, veces = re.subn(patron, reemplazo, definicion)
    if veces != 1:
        raise RuntimeError(f"{rutina}: el punto de insercion coincidio {veces} veces (se esperaba 1). "
                           "La rutina cambio fuera de Alembic: revisar a mano.")
    _guardar(conn, definicion)


def upgrade() -> None:
    conn = op.get_bind()

    op.execute("ALTER TABLE public.m_mediopagos ADD COLUMN es_credito boolean NOT NULL DEFAULT false")
    op.execute("CREATE UNIQUE INDEX uq_m_mediopagos_credito ON public.m_mediopagos (id_emp) WHERE es_credito")
    # Si la empresa ya tenia un medio llamado Credito se usa ese; si no, se crea
    op.execute("""
        UPDATE public.m_mediopagos SET es_credito = true, cod_dian = COALESCE(cod_dian, '1'), id_banco = NULL
        WHERE id IN (SELECT min(id) FROM public.m_mediopagos
                     WHERE lower(translate(trim(tipo), 'éÉ', 'ee')) = 'credito' GROUP BY id_emp)
    """)
    op.execute("""
        INSERT INTO public.m_mediopagos (id_emp, tipo, orden, cod_dian, es_credito, logs, fecha_mod)
        SELECT e.id_emp, 'Crédito', 99, '1', true,
               json_build_array(json_build_object('operacion', 'Nuevo', 'usuario_mod', 'sistema',
                                                  'fecha_mod', to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))), now()
        FROM public.md_empresas e
        WHERE NOT EXISTS (SELECT 1 FROM public.m_mediopagos m WHERE m.id_emp = e.id_emp AND m.es_credito)
    """)

    _insertar(conn, "sp_core_nuevaempresa", _MARCA_MEDIO, _ANCLA_MEDIO, lambda m: m.group(1) + _FRAGMENTO_MEDIO)
    # Al final de la rutina de la venta, antes de su ultimo END
    _insertar(conn, "sp_comercial_ventapos", _MARCA_CARTERA, r"\n([ \t]*END;\s*\$procedure\$\s*)$",
              lambda m: _FRAGMENTO_CARTERA + "\n" + m.group(1))


def downgrade() -> None:
    conn = op.get_bind()

    definicion = _definicion(conn, "sp_comercial_ventapos")
    if _MARCA_CARTERA in definicion:
        _guardar(conn, re.sub(r"\n[ \t]*" + re.escape(_MARCA_CARTERA) + r".*?" + re.escape(_FIN_CARTERA) + r"\n",
                              "", definicion, flags=re.S))
    definicion = _definicion(conn, "sp_core_nuevaempresa")
    if _MARCA_MEDIO in definicion:
        _guardar(conn, definicion.replace(_FRAGMENTO_MEDIO, "", 1))

    # Las deudas que anoto la venta (el trigger devuelve los saldos)
    op.execute("DELETE FROM public.p_carteraclientes WHERE documento = 'Credito'")
    op.execute("DELETE FROM public.s_carteraclientes WHERE documento = 'Credito' AND saldo = 0")
    # El medio se borra solo si ninguna venta lo uso
    op.execute("""
        DELETE FROM public.m_mediopagos m WHERE m.es_credito
          AND NOT EXISTS (SELECT 1 FROM public.td_facturas_mediopago d WHERE d.id_mediopago = m.id)
    """)
    op.execute("DROP INDEX public.uq_m_mediopagos_credito")
    op.execute("ALTER TABLE public.m_mediopagos DROP COLUMN es_credito")
