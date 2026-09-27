"""sp_prestamo_desembolso

Revision ID: 3700c7c910b4
Revises: 32c2b1031f55
Create Date: 2026-09-18 17:55:22.160789

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3700c7c910b4'
down_revision: Union[str, Sequence[str], None] = '32c2b1031f55'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Fase 2 del modulo Prestamos: el unico lugar del sistema donde se escribe
    # en los ledgers p_carteraclientes/p_movimientocajas para un desembolso -
    # ver docs/tecnica/specs/prestamos/prestamos.md y
    # feedback_data_ledger_tables_sp_only (ningun ledger p_/s_ recibe INSERT
    # directo desde Python, siempre via SP). repository_prestamo.create_prestamo
    # ya inserto t_prestamos + td_prestamos via ORM antes de este CALL; esta SP
    # solo hace los 2 impactos de ledger, en la misma transaccion (mismo commit).
    #
    # Convencion de id_trans en p_movimientocajas: NO se usa el default
    # nextval(id_transaccion) de la columna - se reutiliza el mismo id_trans
    # que ya tiene t_prestamos (linea diferencia la fila), igual que ya hace
    # sp_comercial_cierreturno con id_trans=parm_cierre. id_referencia queda
    # igual a id_trans por la misma razon (aqui no hay un id distinto que
    # referenciar, el "documento origen" y la "transaccion de dinero" son la
    # misma fila logica).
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

            -- capital + interes fijo del periodo (misma formula validada en la
            -- spec: capital/N + capital*tasa por cuota, sumado da capital + capital*tasa)
            v_importe_cartera := v_capital + (v_capital * (v_tasa_pct / 100));

            -- Linea +1 en el ledger de cartera del cliente, a nivel de saldo
            -- agregado (una sola fila por desembolso, no una por cuota).
            INSERT INTO public.p_carteraclientes (
                id_trans, linea, id_emp, id_cliente, documento, nro_docum,
                fec_doc, fec_venc, importe, signo, vista, fecha_mod
            ) VALUES (
                parm_trans, 1, v_id_emp, v_id_cliente, 'PRESTAMO', v_nro_docum,
                v_fec_desembolso, v_fec_fin, v_importe_cartera, 1, 'Prestamos', now()
            );

            -- p_carteraclientes/s_carteraclientes NO tienen trigger de
            -- sincronizacion (a diferencia de p_movimientocajas) - el snapshot
            -- se mantiene aqui, explicito.
            INSERT INTO public.s_carteraclientes (id_emp, id_cliente, saldo)
            VALUES (v_id_emp, v_id_cliente, v_importe_cartera)
            ON CONFLICT (id_emp, id_cliente) DO UPDATE
            SET saldo = s_carteraclientes.saldo + EXCLUDED.saldo;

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
    op.execute("DROP PROCEDURE IF EXISTS public.sp_prestamo_desembolso(character varying, bigint, character varying)")
