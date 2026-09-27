"""saldo_carteraclientes_por_documento

Revision ID: 27d86ce4826e
Revises: 8afb3091f84f
Create Date: 2026-09-26 17:42:37.335565

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '27d86ce4826e'
down_revision: Union[str, Sequence[str], None] = '8afb3091f84f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Correccion de diseno (2026-09-26, feedback del usuario): saber "cuanto
    # debe" un cliente sin saber "de que" no sirve (puede deber por un
    # prestamo y por una factura al mismo tiempo). La spec original
    # (cartera-y-cobranza.md, 2026-08-22) habia resuelto el desglose por
    # documento como una query agrupando el ledger p_carteraclientes - el
    # usuario senala, correctamente, que eso es menos eficiente que mantener
    # el desglose ya materializado: sumar unas pocas filas de saldo por
    # cliente siempre es mas barato que agrupar un ledger que crece para
    # siempre. s_carteraclientes pasa de "1 fila = saldo total del cliente" a
    # "1 fila = saldo abierto de UN documento del cliente" - el total sigue
    # siendo trivial (SUM de las pocas filas de ese cliente), y ahora se sabe
    # de que debe sin tocar el historico.
    #
    # Backfill: se reconstruye desde el ledger real (unica vez, no en cada
    # lectura). La clave de agrupacion usa COALESCE(documento_ref, documento)/
    # COALESCE(nro_ref, nro_docum) porque la linea +1 (nace el documento) usa
    # documento/nro_docum, pero la linea -1 (abono/retanqueo) usa
    # documento_ref/nro_ref para decir A CUAL documento le esta pagando - el
    # mismo documento logico se identifica con columnas distintas segun el
    # signo de la fila.
    op.execute("ALTER TABLE public.s_carteraclientes ADD COLUMN documento varchar(16)")
    op.execute("ALTER TABLE public.s_carteraclientes ADD COLUMN nro_docum integer")

    # La PK vieja (id_emp, id_cliente) no permite 2 filas por cliente - hay que
    # quitarla ANTES del backfill de abajo (que si inserta varias filas por
    # cliente), no despues.
    op.execute("ALTER TABLE public.s_carteraclientes DROP CONSTRAINT s_carteraclientes_pkey")

    op.execute("DELETE FROM public.s_carteraclientes")
    op.execute("""
        INSERT INTO public.s_carteraclientes (id_emp, id_cliente, documento, nro_docum, saldo)
        SELECT
            id_emp,
            id_cliente,
            COALESCE(documento_ref, documento) AS documento,
            COALESCE(nro_ref, nro_docum) AS nro_docum,
            SUM(importe * signo) AS saldo
        FROM public.p_carteraclientes
        GROUP BY id_emp, id_cliente, COALESCE(documento_ref, documento), COALESCE(nro_ref, nro_docum)
    """)

    op.execute("ALTER TABLE public.s_carteraclientes ALTER COLUMN documento SET NOT NULL")
    op.execute("ALTER TABLE public.s_carteraclientes ALTER COLUMN nro_docum SET NOT NULL")

    op.execute("""
        ALTER TABLE public.s_carteraclientes
        ADD CONSTRAINT s_carteraclientes_pkey PRIMARY KEY (id_emp, id_cliente, documento, nro_docum)
    """)

    # sp_cartera_impacto_saldocliente reescrita: resuelve la clave de
    # documento igual que el backfill de arriba (COALESCE segun signo) antes
    # de decidir si actualiza una fila existente o crea una nueva.
    op.execute("""
        CREATE OR REPLACE PROCEDURE public.sp_cartera_impacto_saldocliente(
            IN operacion character varying,
            IN parm_trans bigint,
            IN parm_linea integer
        )
        LANGUAGE plpgsql
        AS $procedure$
        DECLARE
            v_id_emp     integer;
            v_id_cliente integer;
            v_documento  varchar(16);
            v_nro_docum  integer;
            v_importe    numeric(14,2);
            v_signo      integer;
        BEGIN
            SELECT id_emp, id_cliente,
                   COALESCE(documento_ref, documento),
                   COALESCE(nro_ref, nro_docum),
                   importe, signo
            INTO   v_id_emp, v_id_cliente, v_documento, v_nro_docum, v_importe, v_signo
            FROM public.p_carteraclientes
            WHERE id_trans = parm_trans AND linea = parm_linea;

            IF operacion IN ('N') THEN
                IF EXISTS (
                    SELECT 1 FROM public.s_carteraclientes
                    WHERE id_emp = v_id_emp AND id_cliente = v_id_cliente
                        AND documento = v_documento AND nro_docum = v_nro_docum
                ) THEN
                    UPDATE public.s_carteraclientes SET
                        saldo = saldo + (v_importe * v_signo)
                    WHERE id_emp = v_id_emp AND id_cliente = v_id_cliente
                        AND documento = v_documento AND nro_docum = v_nro_docum;
                ELSE
                    INSERT INTO public.s_carteraclientes (id_emp, id_cliente, documento, nro_docum, saldo)
                    VALUES (v_id_emp, v_id_cliente, v_documento, v_nro_docum, v_importe * v_signo);
                END IF;
            ELSE -- Operacion Borrar
                UPDATE public.s_carteraclientes SET
                    saldo = saldo - (v_importe * v_signo)
                WHERE id_emp = v_id_emp AND id_cliente = v_id_cliente
                    AND documento = v_documento AND nro_docum = v_nro_docum;
            END IF;
        END;
        $procedure$
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("""
        CREATE OR REPLACE PROCEDURE public.sp_cartera_impacto_saldocliente(
            IN operacion character varying,
            IN parm_trans bigint,
            IN parm_linea integer
        )
        LANGUAGE plpgsql
        AS $procedure$
        BEGIN
            IF operacion IN ('N') THEN
                IF EXISTS (
                    SELECT 1
                    FROM public.p_carteraclientes A
                    INNER JOIN public.s_carteraclientes B
                        ON A.id_emp = B.id_emp AND A.id_cliente = B.id_cliente
                    WHERE A.id_trans = parm_trans AND A.linea = parm_linea
                ) THEN
                    UPDATE public.s_carteraclientes SET
                        saldo = s_carteraclientes.saldo + (A.importe * A.signo)
                    FROM public.p_carteraclientes A
                    WHERE A.id_emp = s_carteraclientes.id_emp
                        AND A.id_cliente = s_carteraclientes.id_cliente
                        AND A.id_trans = parm_trans
                        AND A.linea = parm_linea;
                ELSE
                    INSERT INTO public.s_carteraclientes (id_emp, id_cliente, saldo)
                    SELECT A.id_emp, A.id_cliente, (A.importe * A.signo)
                    FROM public.p_carteraclientes A
                    WHERE A.id_trans = parm_trans AND A.linea = parm_linea;
                END IF;
            ELSE -- Operacion Borrar
                UPDATE public.s_carteraclientes SET
                    saldo = s_carteraclientes.saldo - (A.importe * A.signo)
                FROM public.p_carteraclientes A
                WHERE A.id_emp = s_carteraclientes.id_emp
                    AND A.id_cliente = s_carteraclientes.id_cliente
                    AND A.id_trans = parm_trans
                    AND A.linea = parm_linea;
            END IF;
        END;
        $procedure$
    """)

    op.execute("ALTER TABLE public.s_carteraclientes DROP CONSTRAINT s_carteraclientes_pkey")

    op.execute("DELETE FROM public.s_carteraclientes")
    op.execute("""
        INSERT INTO public.s_carteraclientes (id_emp, id_cliente, saldo)
        SELECT id_emp, id_cliente, SUM(importe * signo)
        FROM public.p_carteraclientes
        GROUP BY id_emp, id_cliente
    """)

    op.execute("""
        ALTER TABLE public.s_carteraclientes
        ADD CONSTRAINT s_carteraclientes_pkey PRIMARY KEY (id_emp, id_cliente)
    """)
    op.execute("ALTER TABLE public.s_carteraclientes DROP COLUMN nro_docum")
    op.execute("ALTER TABLE public.s_carteraclientes DROP COLUMN documento")
