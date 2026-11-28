"""contabilidad fase 1b: sp_contable_insertar (ledger) + triggers de saldos

Revision ID: b6f3a9d1c845
Revises: c3e8b1f7a924

Spec: docs/tecnica/specs/contabilidad/comprobante-manual.md (§5, §6, §10 paso 1b)

  * sp_contable_insertar(operacion, id_trans, usuario): unico que escribe p_contable para el comprobante manual.
    'N' alta y 'E' edicion hacen lo mismo (borra y reinserta lo de la transaccion); 'B' solo borra.
  * Triggers por LOTE (una sentencia, tabla de transicion) sobre p_contable que mantienen los saldos
    s_saldocontable, s_saldocontable_cc y s_saldocontable_tit. Verificado en PostgreSQL 15 que funcionan sobre la
    tabla particionada y ven todas las filas del INSERT/DELETE aunque caigan en varias particiones.
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'b6f3a9d1c845'
down_revision: Union[str, Sequence[str], None] = 'c3e8b1f7a924'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


SP = r"""
CREATE OR REPLACE PROCEDURE public.sp_contable_insertar(
    IN operacion character varying, IN parm_trans bigint, IN p_usuario character varying DEFAULT NULL)
LANGUAGE plpgsql
AS $procedure$
    -- Que hace: escribe en el ledger p_contable las partidas de un comprobante manual (t_comprobantecontable +
    --   td_comprobantecontable). Siempre reconstruye lo de la transaccion (borra y reinserta), por eso sirve igual
    --   para alta y para edicion. Los triggers de p_contable actualizan los saldos s_saldocontable*.
    -- Parametros: operacion 'N' alta o 'E' edicion (hacen lo mismo) y 'B' solo borra las partidas (el repository
    --   borra despues la cabecera); parm_trans = t_comprobantecontable.id_trans; p_usuario va a p_contable.usuario_mod.
    -- Valida (RAISE 'ERR_VAL: ...', que el repository convierte en un mensaje para el usuario):
    --   periodo (cerrado_hasta y fecha_inicio, tambien el de las partidas que se van a reemplazar o borrar),
    --   cuadre (debitos = creditos), cuenta activa e imputable, tercero (obligatorio y del tipo correcto si el
    --   auxiliar analiza titular; prohibido si no), centro de costo y negocio (obligatorios solo si la dimension
    --   esta prendida y la cuenta la exige; prohibidos si esta apagada), vencimiento, documento.
    -- Reglas: documento/nro_docum por defecto = el propio comprobante; impacto = 'MANUAL'; vista = 'Manual';
    --   tipo_mov = 'APERTURA' si el tipo es AP, si no 'RESUMEN'; signo +1 debito / -1 credito, importe positivo.
    -- Lee: t_comprobantecontable, td_comprobantecontable, m_confcontable, m_cuentacontable, m_auxiliarcontable,
    --   m_clientes, m_proveedores. Escribe: p_contable (y por trigger s_saldocontable, _cc, _tit).
    -- Lo llama: repository_comprobante (crear, editar y eliminar).
DECLARE
    v_cab        public.t_comprobantecontable%ROWTYPE;
    v_cerrado    date;
    v_inicio     date;
    v_usa_cc     boolean;
    v_usa_neg    boolean;
    v_fec_ant    date;
    v_deb        numeric;
    v_cre        numeric;
    v_n          integer;
    v_exige_cc   boolean;
    v_exige_neg  boolean;
    v_tit        text;
    r            record;
BEGIN
    SELECT * INTO v_cab FROM public.t_comprobantecontable WHERE id_trans = parm_trans;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'ERR_VAL: El comprobante no existe.';
    END IF;

    SELECT cerrado_hasta, fecha_inicio, usa_centro_costo, usa_negocio
      INTO v_cerrado, v_inicio, v_usa_cc, v_usa_neg
      FROM public.m_confcontable WHERE id_emp = v_cab.id_emp;
    v_usa_cc := COALESCE(v_usa_cc, false);
    v_usa_neg := COALESCE(v_usa_neg, false);

    -- Lo que ya estaba en el ledger no se puede reemplazar ni borrar si su periodo esta cerrado
    SELECT MIN(fec_doc) INTO v_fec_ant FROM public.p_contable WHERE id_trans = parm_trans;
    IF v_fec_ant IS NOT NULL AND v_cerrado IS NOT NULL AND v_fec_ant <= v_cerrado THEN
        RAISE EXCEPTION 'ERR_VAL: El período del comprobante está cerrado. Anúlalo con una reversa en un período abierto.';
    END IF;

    IF operacion = 'B' THEN
        DELETE FROM public.p_contable WHERE id_trans = parm_trans;
        RETURN;
    END IF;

    IF v_cerrado IS NOT NULL AND v_cab.fec_doc <= v_cerrado THEN
        RAISE EXCEPTION 'ERR_VAL: La fecha está en un período cerrado.';
    END IF;
    IF v_inicio IS NOT NULL AND v_cab.fec_doc < v_inicio THEN
        RAISE EXCEPTION 'ERR_VAL: La fecha es anterior al inicio de la contabilidad.';
    END IF;

    SELECT COALESCE(SUM(debito), 0), COALESCE(SUM(credito), 0), COUNT(*)
      INTO v_deb, v_cre, v_n
      FROM public.td_comprobantecontable WHERE id_trans = parm_trans;
    IF v_n = 0 THEN
        RAISE EXCEPTION 'ERR_VAL: El comprobante no tiene líneas.';
    END IF;
    IF v_deb <> v_cre THEN
        RAISE EXCEPTION 'ERR_VAL: El asiento no cuadra: diferencia de %.', abs(v_deb - v_cre);
    END IF;

    FOR r IN
        SELECT d.*, c.id AS c_id, c.activo AS c_activo, c.imputable AS c_imputable,
               c.exige_centro_costo AS c_exige_cc, c.exige_negocio AS c_exige_neg,
               a.analiza_titular, a.tipo_titular, a.analiza_documento, a.analiza_vencimiento,
               a.exige_centro_costo AS a_exige_cc, a.exige_negocio AS a_exige_neg
          FROM public.td_comprobantecontable d
          LEFT JOIN public.m_cuentacontable c ON c.id_emp = d.id_emp AND c.id = d.id_cuenta
          LEFT JOIN public.m_auxiliarcontable a ON a.id_emp = c.id_emp AND a.id = c.id_auxiliar
         WHERE d.id_trans = parm_trans
         ORDER BY d.linea
    LOOP
        IF r.c_id IS NULL OR NOT r.c_activo OR NOT r.c_imputable THEN
            RAISE EXCEPTION 'ERR_VAL: La cuenta de la línea % no existe o no recibe movimiento.', r.linea;
        END IF;

        -- Tercero
        IF COALESCE(r.analiza_titular, false) THEN
            v_tit := CASE r.tipo_titular WHEN 'CLIENTE' THEN 'un cliente' WHEN 'PROVEEDOR' THEN 'un proveedor'
                                         WHEN 'EMPLEADO' THEN 'un empleado' ELSE 'un tercero' END;
            IF r.id_persona IS NULL THEN
                RAISE EXCEPTION 'ERR_VAL: La línea % requiere %.', r.linea, v_tit;
            END IF;
            IF r.tipo_titular = 'CLIENTE' AND NOT EXISTS (
                    SELECT 1 FROM public.m_clientes WHERE id_emp = r.id_emp AND id_persona = r.id_persona) THEN
                RAISE EXCEPTION 'ERR_VAL: La línea % requiere un cliente.', r.linea;
            END IF;
            IF r.tipo_titular = 'PROVEEDOR' AND NOT EXISTS (
                    SELECT 1 FROM public.m_proveedores WHERE id_emp = r.id_emp AND id_persona = r.id_persona) THEN
                RAISE EXCEPTION 'ERR_VAL: La línea % requiere un proveedor.', r.linea;
            END IF;
        ELSIF r.id_persona IS NOT NULL THEN
            RAISE EXCEPTION 'ERR_VAL: La cuenta de la línea % no maneja tercero.', r.linea;
        END IF;

        -- Centro de costo y negocio
        v_exige_cc := v_usa_cc AND COALESCE(r.c_exige_cc, r.a_exige_cc, false);
        v_exige_neg := v_usa_neg AND COALESCE(r.c_exige_neg, r.a_exige_neg, false);
        IF v_exige_cc AND r.id_centro_costo IS NULL THEN
            RAISE EXCEPTION 'ERR_VAL: La línea % requiere centro de costo.', r.linea;
        END IF;
        IF NOT v_usa_cc AND r.id_centro_costo IS NOT NULL THEN
            RAISE EXCEPTION 'ERR_VAL: La línea % trae centro de costo, pero la empresa no los usa.', r.linea;
        END IF;
        IF v_exige_neg AND r.id_negocio IS NULL THEN
            RAISE EXCEPTION 'ERR_VAL: La línea % requiere negocio.', r.linea;
        END IF;
        IF NOT v_usa_neg AND r.id_negocio IS NOT NULL THEN
            RAISE EXCEPTION 'ERR_VAL: La línea % trae negocio, pero la empresa no los usa.', r.linea;
        END IF;

        -- Vencimiento
        IF COALESCE(r.analiza_vencimiento, false) THEN
            IF r.fec_venc IS NULL THEN
                RAISE EXCEPTION 'ERR_VAL: La línea % requiere fecha de vencimiento.', r.linea;
            END IF;
            IF r.fec_venc < v_cab.fec_doc THEN
                RAISE EXCEPTION 'ERR_VAL: El vencimiento de la línea % no puede ser anterior a la fecha del asiento.', r.linea;
            END IF;
        ELSIF r.fec_venc IS NOT NULL THEN
            RAISE EXCEPTION 'ERR_VAL: La cuenta de la línea % no maneja vencimiento.', r.linea;
        END IF;

        -- Documento: tipo y numero van juntos; solo las cuentas que analizan documento los llevan
        IF (r.documento IS NULL) <> (r.nro_docum IS NULL) THEN
            RAISE EXCEPTION 'ERR_VAL: La línea % debe traer tipo y número de documento completos.', r.linea;
        END IF;
        IF NOT COALESCE(r.analiza_documento, false)
           AND (r.documento IS NOT NULL OR r.documento_ref IS NOT NULL) THEN
            RAISE EXCEPTION 'ERR_VAL: La cuenta de la línea % no maneja documento.', r.linea;
        END IF;
    END LOOP;

    -- Reconstruye lo de la transaccion
    DELETE FROM public.p_contable WHERE id_trans = parm_trans;

    INSERT INTO public.p_contable (
        id_trans, impacto, linea, id_periodo, fec_doc, id_emp, tipo_comprobante, nro_comprobante,
        documento, nro_docum, serie_docum, id_cuenta, signo, importe,
        id_persona, id_centro_costo, id_negocio, id_sucursal,
        documento_ref, nro_ref, serie_ref, fec_venc, analiza_doc, detalle,
        tipo_mov, vista, usuario_mod, fecha_mod)
    SELECT
        v_cab.id_trans, 'MANUAL', d.linea,
        EXTRACT(YEAR FROM v_cab.fec_doc)::int * 100 + EXTRACT(MONTH FROM v_cab.fec_doc)::int,
        v_cab.fec_doc, v_cab.id_emp, v_cab.tipo_comprobante, v_cab.nro_comprobante,
        COALESCE(d.documento, v_cab.tipo_comprobante), COALESCE(d.nro_docum, v_cab.nro_comprobante),
        CASE WHEN d.documento IS NULL THEN NULL ELSE d.serie_docum END,
        d.id_cuenta, CASE WHEN d.debito > 0 THEN 1 ELSE -1 END, GREATEST(d.debito, d.credito),
        d.id_persona, d.id_centro_costo, d.id_negocio, NULL,
        d.documento_ref, d.nro_ref, d.serie_ref, d.fec_venc, COALESCE(a.analiza_documento, false), d.detalle,
        CASE WHEN v_cab.tipo_comprobante = 'AP' THEN 'APERTURA' ELSE 'RESUMEN' END, 'Manual', p_usuario, now()
      FROM public.td_comprobantecontable d
      JOIN public.m_cuentacontable c ON c.id_emp = d.id_emp AND c.id = d.id_cuenta
      LEFT JOIN public.m_auxiliarcontable a ON a.id_emp = c.id_emp AND a.id = c.id_auxiliar
     WHERE d.id_trans = parm_trans
     ORDER BY d.linea;
END;
$procedure$
"""

FN_INS = r"""
CREATE OR REPLACE FUNCTION public.p_contable_saldos_ins() RETURNS trigger
LANGUAGE plpgsql
AS $function$
    -- Suma al saldo las partidas insertadas (una sola vez por sentencia, agrupando la tabla de transicion).
BEGIN
    INSERT INTO public.s_saldocontable (id_emp, id_periodo, id_cuenta, id_negocio, tipo_mov, debito, credito)
    SELECT id_emp, id_periodo, id_cuenta, COALESCE(id_negocio, 0), tipo_mov,
           SUM(CASE WHEN signo = 1 THEN importe ELSE 0 END), SUM(CASE WHEN signo = -1 THEN importe ELSE 0 END)
      FROM nuevas GROUP BY 1, 2, 3, 4, 5
    ON CONFLICT (id_emp, id_periodo, id_cuenta, id_negocio, tipo_mov) DO UPDATE
       SET debito = s_saldocontable.debito + EXCLUDED.debito,
           credito = s_saldocontable.credito + EXCLUDED.credito, fecha_mod = now();

    INSERT INTO public.s_saldocontable_cc (id_emp, id_periodo, id_cuenta, id_negocio, id_centro_costo, tipo_mov, debito, credito)
    SELECT id_emp, id_periodo, id_cuenta, COALESCE(id_negocio, 0), id_centro_costo, tipo_mov,
           SUM(CASE WHEN signo = 1 THEN importe ELSE 0 END), SUM(CASE WHEN signo = -1 THEN importe ELSE 0 END)
      FROM nuevas WHERE id_centro_costo IS NOT NULL GROUP BY 1, 2, 3, 4, 5, 6
    ON CONFLICT (id_emp, id_periodo, id_cuenta, id_negocio, id_centro_costo, tipo_mov) DO UPDATE
       SET debito = s_saldocontable_cc.debito + EXCLUDED.debito,
           credito = s_saldocontable_cc.credito + EXCLUDED.credito, fecha_mod = now();

    INSERT INTO public.s_saldocontable_tit (id_emp, id_periodo, id_cuenta, id_persona, tipo_mov, debito, credito)
    SELECT id_emp, id_periodo, id_cuenta, id_persona, tipo_mov,
           SUM(CASE WHEN signo = 1 THEN importe ELSE 0 END), SUM(CASE WHEN signo = -1 THEN importe ELSE 0 END)
      FROM nuevas WHERE id_persona IS NOT NULL GROUP BY 1, 2, 3, 4, 5
    ON CONFLICT (id_emp, id_periodo, id_cuenta, id_persona, tipo_mov) DO UPDATE
       SET debito = s_saldocontable_tit.debito + EXCLUDED.debito,
           credito = s_saldocontable_tit.credito + EXCLUDED.credito, fecha_mod = now();
    RETURN NULL;
END;
$function$
"""

FN_DEL = r"""
CREATE OR REPLACE FUNCTION public.p_contable_saldos_del() RETURNS trigger
LANGUAGE plpgsql
AS $function$
    -- Resta del saldo las partidas borradas (las filas de saldo ya existen: las creo el INSERT).
BEGIN
    UPDATE public.s_saldocontable s
       SET debito = s.debito - x.debito, credito = s.credito - x.credito, fecha_mod = now()
      FROM (SELECT id_emp, id_periodo, id_cuenta, COALESCE(id_negocio, 0) AS id_negocio, tipo_mov,
                   SUM(CASE WHEN signo = 1 THEN importe ELSE 0 END) AS debito,
                   SUM(CASE WHEN signo = -1 THEN importe ELSE 0 END) AS credito
              FROM viejas GROUP BY 1, 2, 3, 4, 5) x
     WHERE s.id_emp = x.id_emp AND s.id_periodo = x.id_periodo AND s.id_cuenta = x.id_cuenta
       AND s.id_negocio = x.id_negocio AND s.tipo_mov = x.tipo_mov;

    UPDATE public.s_saldocontable_cc s
       SET debito = s.debito - x.debito, credito = s.credito - x.credito, fecha_mod = now()
      FROM (SELECT id_emp, id_periodo, id_cuenta, COALESCE(id_negocio, 0) AS id_negocio, id_centro_costo, tipo_mov,
                   SUM(CASE WHEN signo = 1 THEN importe ELSE 0 END) AS debito,
                   SUM(CASE WHEN signo = -1 THEN importe ELSE 0 END) AS credito
              FROM viejas WHERE id_centro_costo IS NOT NULL GROUP BY 1, 2, 3, 4, 5, 6) x
     WHERE s.id_emp = x.id_emp AND s.id_periodo = x.id_periodo AND s.id_cuenta = x.id_cuenta
       AND s.id_negocio = x.id_negocio AND s.id_centro_costo = x.id_centro_costo AND s.tipo_mov = x.tipo_mov;

    UPDATE public.s_saldocontable_tit s
       SET debito = s.debito - x.debito, credito = s.credito - x.credito, fecha_mod = now()
      FROM (SELECT id_emp, id_periodo, id_cuenta, id_persona, tipo_mov,
                   SUM(CASE WHEN signo = 1 THEN importe ELSE 0 END) AS debito,
                   SUM(CASE WHEN signo = -1 THEN importe ELSE 0 END) AS credito
              FROM viejas WHERE id_persona IS NOT NULL GROUP BY 1, 2, 3, 4, 5) x
     WHERE s.id_emp = x.id_emp AND s.id_periodo = x.id_periodo AND s.id_cuenta = x.id_cuenta
       AND s.id_persona = x.id_persona AND s.tipo_mov = x.tipo_mov;
    RETURN NULL;
END;
$function$
"""


def upgrade() -> None:
    op.execute(SP)
    op.execute(FN_INS)
    op.execute(FN_DEL)
    op.execute("""
        CREATE TRIGGER ins_p_contable AFTER INSERT ON public.p_contable
        REFERENCING NEW TABLE AS nuevas FOR EACH STATEMENT EXECUTE FUNCTION public.p_contable_saldos_ins()
    """)
    op.execute("""
        CREATE TRIGGER del_p_contable AFTER DELETE ON public.p_contable
        REFERENCING OLD TABLE AS viejas FOR EACH STATEMENT EXECUTE FUNCTION public.p_contable_saldos_del()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER del_p_contable ON public.p_contable")
    op.execute("DROP TRIGGER ins_p_contable ON public.p_contable")
    op.execute("DROP FUNCTION public.p_contable_saldos_del()")
    op.execute("DROP FUNCTION public.p_contable_saldos_ins()")
    op.execute("DROP PROCEDURE public.sp_contable_insertar(character varying, bigint, character varying)")
