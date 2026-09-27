"""trigger_saldo_carteraclientes

Revision ID: 8afb3091f84f
Revises: 3700c7c910b4
Create Date: 2026-09-26 17:23:57.757869

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8afb3091f84f'
down_revision: Union[str, Sequence[str], None] = '3700c7c910b4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # p_carteraclientes no tenia trigger de sincronizacion hacia
    # s_carteraclientes (a diferencia de p_movimientocajas -> s_saldocaja/
    # s_saldobanco, que si lo tiene desde antes). sp_prestamo_desembolso lo
    # resolvia con un UPSERT manual dentro de la misma SP - funciona, pero deja
    # la responsabilidad en cada escritor futuro (Cobranza, venta a credito,
    # retanqueo, ver docs/tecnica/specs/tesoreria/cartera-y-cobranza.md) de
    # acordarse de mantener el snapshot sincronizado. Se centraliza aqui con
    # el mismo patron exacto de p_movimientocajas: 2 triggers (AFTER INSERT /
    # BEFORE DELETE) + 1 SP que hace el UPDATE-o-INSERT sobre s_carteraclientes
    # leyendo la fila de p_carteraclientes por (id_trans, linea). Cualquier
    # INSERT futuro a p_carteraclientes (sin importar que modulo lo haga)
    # mantiene el saldo agregado correcto sin tener que acordarse de nada.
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

    op.execute("""
        CREATE OR REPLACE FUNCTION public.p_carteraclientes_insert()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $function$
        BEGIN
            CALL public.sp_cartera_impacto_saldocliente('N', NEW.id_trans, NEW.linea);
            RETURN NEW;
        END;
        $function$
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION public.p_carteraclientes_delete()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $function$
        BEGIN
            CALL public.sp_cartera_impacto_saldocliente('B', OLD.id_trans, OLD.linea);
            RETURN OLD;
        END;
        $function$
    """)
    op.execute("""
        CREATE TRIGGER ins_p_carteraclientes AFTER INSERT ON public.p_carteraclientes
        FOR EACH ROW EXECUTE FUNCTION public.p_carteraclientes_insert()
    """)
    op.execute("""
        CREATE TRIGGER del_p_carteraclientes BEFORE DELETE ON public.p_carteraclientes
        FOR EACH ROW EXECUTE FUNCTION public.p_carteraclientes_delete()
    """)

    # sp_prestamo_desembolso ya no hace el UPSERT manual a s_carteraclientes -
    # el INSERT a p_carteraclientes de mas abajo ahora dispara el trigger de
    # arriba solo. Sin este cambio quedaria contando el saldo dos veces.
    op.execute("""
        CREATE OR REPLACE PROCEDURE public.sp_prestamo_desembolso(
            IN operacion character varying,
            IN parm_trans bigint,
            IN p_usuario character varying DEFAULT NULL::character varying
        )
        LANGUAGE plpgsql
        AS $procedure$
        DECLARE
            v_id_emp          integer;
            v_id_cliente      integer;
            v_capital         numeric(14,2);
            v_tasa_pct        numeric(5,2);
            v_fec_desembolso  date;
            v_fec_fin         date;
            v_nro_docum       integer;
            v_id_caja         integer;
            v_id_banco        integer;
            v_id_mediopago    integer;
            v_importe_cartera numeric(14,2);
        BEGIN
            IF operacion <> 'N' THEN
                RAISE EXCEPTION 'sp_prestamo_desembolso solo soporta operacion=N por ahora';
            END IF;

            SELECT id_emp, id_cliente, capital, tasa_pct, fec_desembolso, fec_fin,
                   nro_docum, id_caja, id_banco, id_mediopago
            INTO   v_id_emp, v_id_cliente, v_capital, v_tasa_pct, v_fec_desembolso, v_fec_fin,
                   v_nro_docum, v_id_caja, v_id_banco, v_id_mediopago
            FROM public.t_prestamos
            WHERE id_trans = parm_trans;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'Prestamo % no encontrado', parm_trans;
            END IF;

            v_importe_cartera := v_capital + (v_capital * (v_tasa_pct / 100));

            -- Linea +1 en el ledger de cartera del cliente, a nivel de saldo
            -- agregado (una sola fila por desembolso, no una por cuota). El
            -- trigger ins_p_carteraclientes mantiene s_carteraclientes solo.
            INSERT INTO public.p_carteraclientes (
                id_trans, linea, id_emp, id_cliente, documento, nro_docum,
                fec_doc, fec_venc, importe, signo, vista, fecha_mod
            ) VALUES (
                parm_trans, 1, v_id_emp, v_id_cliente, 'PRESTAMO', v_nro_docum,
                v_fec_desembolso, v_fec_fin, v_importe_cartera, 1, 'Prestamos', now()
            );

            -- Egreso real de caja o banco (signo -1, solo el capital - el
            -- interes no es efectivo que sale hoy). El trigger AFTER INSERT de
            -- p_movimientocajas (sp_caja_impacto_saldocaja) actualiza
            -- s_saldocaja/s_saldobanco solo, no hace falta tocarlos aqui.
            INSERT INTO public.p_movimientocajas (
                id_trans, linea, id_emp, id_caja, id_banco, id_mediopago, concepto,
                id_referencia, fec_doc, importe, signo, vista, fecha_mod
            ) VALUES (
                parm_trans, 1, v_id_emp, v_id_caja, v_id_banco, v_id_mediopago, 'Prestamo',
                parm_trans, v_fec_desembolso, v_capital, -1, 'Prestamos', now()
            );
        END;
        $procedure$
    """)


def downgrade() -> None:
    """Downgrade schema."""
    # Vuelve sp_prestamo_desembolso a hacer el UPSERT manual (mismo texto que
    # la migracion 3700c7c910b4), y quita el trigger de p_carteraclientes.
    op.execute("""
        CREATE OR REPLACE PROCEDURE public.sp_prestamo_desembolso(
            IN operacion character varying,
            IN parm_trans bigint,
            IN p_usuario character varying DEFAULT NULL::character varying
        )
        LANGUAGE plpgsql
        AS $procedure$
        DECLARE
            v_id_emp          integer;
            v_id_cliente      integer;
            v_capital         numeric(14,2);
            v_tasa_pct        numeric(5,2);
            v_fec_desembolso  date;
            v_fec_fin         date;
            v_nro_docum       integer;
            v_id_caja         integer;
            v_id_banco        integer;
            v_id_mediopago    integer;
            v_importe_cartera numeric(14,2);
        BEGIN
            IF operacion <> 'N' THEN
                RAISE EXCEPTION 'sp_prestamo_desembolso solo soporta operacion=N por ahora';
            END IF;

            SELECT id_emp, id_cliente, capital, tasa_pct, fec_desembolso, fec_fin,
                   nro_docum, id_caja, id_banco, id_mediopago
            INTO   v_id_emp, v_id_cliente, v_capital, v_tasa_pct, v_fec_desembolso, v_fec_fin,
                   v_nro_docum, v_id_caja, v_id_banco, v_id_mediopago
            FROM public.t_prestamos
            WHERE id_trans = parm_trans;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'Prestamo % no encontrado', parm_trans;
            END IF;

            v_importe_cartera := v_capital + (v_capital * (v_tasa_pct / 100));

            INSERT INTO public.p_carteraclientes (
                id_trans, linea, id_emp, id_cliente, documento, nro_docum,
                fec_doc, fec_venc, importe, signo, vista, fecha_mod
            ) VALUES (
                parm_trans, 1, v_id_emp, v_id_cliente, 'PRESTAMO', v_nro_docum,
                v_fec_desembolso, v_fec_fin, v_importe_cartera, 1, 'Prestamos', now()
            );

            INSERT INTO public.s_carteraclientes (id_emp, id_cliente, saldo)
            VALUES (v_id_emp, v_id_cliente, v_importe_cartera)
            ON CONFLICT (id_emp, id_cliente) DO UPDATE
            SET saldo = s_carteraclientes.saldo + EXCLUDED.saldo;

            INSERT INTO public.p_movimientocajas (
                id_trans, linea, id_emp, id_caja, id_banco, id_mediopago, concepto,
                id_referencia, fec_doc, importe, signo, vista, fecha_mod
            ) VALUES (
                parm_trans, 1, v_id_emp, v_id_caja, v_id_banco, v_id_mediopago, 'Prestamo',
                parm_trans, v_fec_desembolso, v_capital, -1, 'Prestamos', now()
            );
        END;
        $procedure$
    """)

    op.execute("DROP TRIGGER IF EXISTS del_p_carteraclientes ON public.p_carteraclientes")
    op.execute("DROP TRIGGER IF EXISTS ins_p_carteraclientes ON public.p_carteraclientes")
    op.execute("DROP FUNCTION IF EXISTS public.p_carteraclientes_delete()")
    op.execute("DROP FUNCTION IF EXISTS public.p_carteraclientes_insert()")
    op.execute("DROP PROCEDURE IF EXISTS public.sp_cartera_impacto_saldocliente(character varying, bigint, integer)")
