"""monitorprestamos contratos funciones

Monitor de Prestamos, informe "Contratos": una fila por prestamo con su saldo
abierto. La tabla que manda es s_carteraclientes (saldo materializado por
documento desde 27d86ce4826e) con JOIN a t_prestamos para los datos del
contrato - el saldo sale del ledger de dinero, no del cronograma
(td_prestamos), decision del usuario 2026-09-26. El detalle de cuotas NO va en
esta grilla: se consulta por fila en un kardex aparte (modal en el frontend
sobre GET /prestamos/search, que ya trae las cuotas anidadas).

A diferencia de monitorstock/monitorcompras, estas funciones no arman SQL
dinamico por concatenacion: todos los filtros van como parametros reales con
el patron "(param IS NULL OR ...)", asi no hay nada que inyectar. LANGUAGE sql
(no plpgsql) a proposito: con RETURNS TABLE en plpgsql los nombres de las
columnas de salida (capital, nro_docum...) chocan con las columnas de las
tablas y dan "column reference is ambiguous".

Revision ID: 10e78c80fa0a
Revises: 27d86ce4826e
Create Date: 2026-09-26 18:08:41.003319

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '10e78c80fa0a'
down_revision: Union[str, Sequence[str], None] = '27d86ce4826e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Mismo FROM/WHERE en ambas funciones, para que el total del paginador y los
# KPIs cuenten exactamente las mismas filas que devuelve la grilla. Los LEFT
# JOIN (cliente/cobrador) solo aportan nombres a la grilla: son 1 a 1 por PK,
# no cambian el conteo del KPI.
_FROM_WHERE = """
        FROM public.s_carteraclientes S
        INNER JOIN public.t_prestamos P
            ON  P.id_emp = S.id_emp
            AND P.id_cliente = S.id_cliente
            AND P.documento = S.documento
            AND P.nro_docum = S.nro_docum
        LEFT JOIN public.m_clientes C ON C.id_emp = P.id_emp AND C.id_cliente = P.id_cliente
        LEFT JOIN public.md_usuarios U ON U.id_usuario = P.id_cobrador
        WHERE S.id_emp = param_id_emp
          AND S.documento = 'PRESTAMO'
          AND (param_fecha_inicial IS NULL OR P.fec_desembolso >= param_fecha_inicial)
          AND (param_fecha_final IS NULL OR P.fec_desembolso <= param_fecha_final)
          AND (param_estado IS NULL OR param_estado = 'TODOS' OR P.id_estado = param_estado)
          AND (param_clientes IS NULL OR cardinality(param_clientes) = 0 OR P.id_cliente = ANY(param_clientes))
"""


def upgrade() -> None:
    """Upgrade schema."""
    op.execute(f"""
        CREATE OR REPLACE FUNCTION public.monitorprestamos_kpi(
            param_id_emp integer,
            param_fecha_inicial date,
            param_fecha_final date,
            param_estado character varying,
            param_clientes integer[] DEFAULT NULL::integer[])
        RETURNS TABLE(total_registros integer, capital_prestado numeric, saldo_por_cobrar numeric)
        LANGUAGE sql STABLE
        AS $function$
        SELECT
            CAST(COUNT(*) AS integer),
            COALESCE(SUM(P.capital), 0),
            COALESCE(SUM(S.saldo), 0)
        {_FROM_WHERE}
        $function$;
    """)

    op.execute(f"""
        CREATE OR REPLACE FUNCTION public.monitorprestamos_vista1(
            param_id_emp integer,
            param_fecha_inicial date,
            param_fecha_final date,
            param_estado character varying,
            param_limit integer,
            param_pagina integer,
            param_clientes integer[] DEFAULT NULL::integer[],
            param_incluir_limite boolean DEFAULT true)
        RETURNS TABLE(
            id_trans bigint, nro_docum integer, fec_desembolso date, fec_fin date,
            id_cliente integer, cod_tit character varying, nom_cliente character varying,
            capital numeric, tasa_pct numeric, num_cuotas integer, valor_cuota numeric,
            saldo numeric, id_estado character varying, cobrador character varying)
        LANGUAGE sql STABLE
        AS $function$
        SELECT
            P.id_trans, P.nro_docum, P.fec_desembolso, P.fec_fin,
            P.id_cliente, C.cod_tit, C.nom_cliente,
            P.capital, P.tasa_pct, P.num_cuotas, P.valor_cuota,
            S.saldo, P.id_estado, U.nom_usuario
        {_FROM_WHERE}
        ORDER BY P.fec_desembolso DESC, P.nro_docum DESC
        -- LIMIT NULL = sin limite: la exportacion usa la misma funcion con
        -- param_incluir_limite=false para traer todas las filas filtradas.
        LIMIT CASE WHEN param_incluir_limite THEN param_limit END
        OFFSET CASE WHEN param_incluir_limite THEN param_pagina ELSE 0 END
        $function$;
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP FUNCTION IF EXISTS public.monitorprestamos_vista1(integer,date,date,character varying,integer,integer,integer[],boolean);")
    op.execute("DROP FUNCTION IF EXISTS public.monitorprestamos_kpi(integer,date,date,character varying,integer[]);")
