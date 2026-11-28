"""comercial: el cierre de turno ya no suma los gastos al saldo de la caja

Revision ID: d6f1b8c4a953
Revises: c5e9a1f7d342
Create Date: 2026-11-28 00:00:00.000000

td_cierreturno.valor_usuario viene CON signo (un gasto es -50000 con signo -1, igual que td_abrirturno),
pero p_movimientocajas guarda el importe sin el signo y el saldo se calcula como importe * signo
(sp_caja_impacto_saldocaja y monitor de tesoreria). Al copiar el valor tal cual, el signo se aplicaba dos
veces y cada gasto AUMENTABA el saldo. Ahora se inserta valor_usuario * signo: el gasto queda en 50000 con
signo -1, la misma convencion de prestamos y traslados.

Solo cambia el procedimiento: las filas y saldos ya afectados NO se tocan aqui (se corrigen aparte, previa
revision de los valores de antes y despues).
"""
from alembic import op


# revision identifiers, used by Alembic.
revision = 'd6f1b8c4a953'
down_revision = 'c5e9a1f7d342'
branch_labels = None
depends_on = None


def _procedimiento(importe: str) -> str:
    return f"""
CREATE OR REPLACE PROCEDURE public.sp_comercial_cierreturno(IN operacion character varying, IN parm_cierre integer)
 LANGUAGE plpgsql
AS $procedure$
DECLARE
    v_id_turno integer;
    v_id_caja integer;
    v_id_emp integer;
BEGIN
    SELECT tc.id_turno, ta.id_caja, tc.id_emp
    INTO v_id_turno, v_id_caja, v_id_emp
    FROM t_cierreturno tc
    JOIN t_abrirturno ta ON ta.id = tc.id_turno
    WHERE tc.id_trans = parm_cierre;

    IF v_id_turno IS NULL THEN
        RAISE EXCEPTION 'Cierre de turno % no encontrado', parm_cierre;
    END IF;

    INSERT INTO p_movimientocajas (
        id_trans, linea, id_emp, id_caja, id_mediopago, concepto,
        id_referencia, fec_doc, importe, signo, vista, fecha_mod
    )
    SELECT
        parm_cierre,
        ROW_NUMBER() OVER (ORDER BY tcd.id),
        v_id_emp,
        v_id_caja,
        tcd.id_mediopago,
        'CierreTurno',
        parm_cierre,
        CURRENT_DATE,
        {importe},
        tcd.signo,
        'CierreTurno',
        now()
    FROM td_cierreturno tcd
    WHERE tcd.id_cierre = parm_cierre;

    UPDATE t_abrirturno SET status = false WHERE id = v_id_turno;
END;
$procedure$
"""


def upgrade() -> None:
    # valor_usuario trae el signo: multiplicar por signo deja el importe como lo espera el saldo
    op.execute(_procedimiento("tcd.valor_usuario * tcd.signo"))


def downgrade() -> None:
    op.execute(_procedimiento("tcd.valor_usuario"))
