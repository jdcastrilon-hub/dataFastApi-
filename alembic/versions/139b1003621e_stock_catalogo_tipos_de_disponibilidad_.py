"""stock catalogo tipos de disponibilidad y fn_existencia (M1)

Revision ID: 139b1003621e
Revises: a4c8e2f6b9d1
Create Date: 2026-10-21 18:52:30.822417

Spec: docs/tecnica/specs/stock/disponibilidad-y-valoracion-por-estado.md

Migracion ADITIVA: agrega el catalogo de tipos de disponibilidad
(m_tipodisponibilidad, m_tipodisponibilidad_linea), las funciones centrales
(fn_existencia, fn_disponibilidad, fn_disponibilidad_stock), los procedimientos
auxiliares (sp_disponibilidad_sembrar_empresa, sp_estado_set_disponible) y la
semilla de las empresas existentes. No modifica ni lee en tiempo de ejecucion
ninguna rutina existente: ningun comportamiento actual cambia al aplicarla.

Pendiente en M2: sp_core_nuevaempresa debe llamar a
sp_disponibilidad_sembrar_empresa (despues de crear el estado 'Disponible').
"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '139b1003621e'
down_revision: Union[str, Sequence[str], None] = 'a4c8e2f6b9d1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


SQL_UPGRADE = [
    r"""-- 1) Llave de apoyo en m_estados: permite que las lineas del catalogo
--    referencien (id, id_emp) y asi la BD impida mezclar empresas.
--    Es superconjunto de la PK, siempre se cumple; solo agrega un indice.
ALTER TABLE public.m_estados
    ADD CONSTRAINT ux_estados_id_emp UNIQUE (id, id_emp);
    """,
    r"""-- 2) Cabecera: un tipo de disponibilidad por empresa
CREATE TABLE public.m_tipodisponibilidad (
    id          serial PRIMARY KEY,
    id_emp      integer      NOT NULL REFERENCES public.md_empresas (id_emp),
    codigo      varchar(20)  NOT NULL,
    nombre      varchar(80)  NOT NULL,
    controlar   boolean      NOT NULL DEFAULT true,
    es_sistema  boolean      NOT NULL DEFAULT false,
    activo      boolean      NOT NULL DEFAULT true,
    logs        json,
    fecha_mod   timestamp,
    CONSTRAINT ux_tipodisp_emp_codigo UNIQUE (id_emp, codigo),
    CONSTRAINT ux_tipodisp_id_emp     UNIQUE (id, id_emp)
);
    """,
    r"""-- 3) Lineas: cada linea suma (+1) o resta (-1) el stock de un estado,
--    o la existencia total (origen = 'TOTAL').
--    Para ampliar luego (compromisos, lote vencido) solo se amplia el CHECK
--    de origen y se agrega la columna de referencia; nada existente cambia.
CREATE TABLE public.m_tipodisponibilidad_linea (
    id_linea    serial PRIMARY KEY,
    id_tipo     integer      NOT NULL,
    id_emp      integer      NOT NULL,
    origen      varchar(12)  NOT NULL,
    id_estado   integer,
    signo       smallint     NOT NULL,
    CONSTRAINT fk_tipodisp_linea_tipo
        FOREIGN KEY (id_tipo, id_emp)
        REFERENCES public.m_tipodisponibilidad (id, id_emp) ON DELETE CASCADE,
    CONSTRAINT fk_tipodisp_linea_estado
        FOREIGN KEY (id_estado, id_emp)
        REFERENCES public.m_estados (id, id_emp) ON DELETE CASCADE,
    CONSTRAINT ck_tipodisp_linea_origen CHECK (origen IN ('TOTAL', 'ESTADO')),
    CONSTRAINT ck_tipodisp_linea_signo  CHECK (signo IN (1, -1)),
    CONSTRAINT ck_tipodisp_linea_estado CHECK (
        (origen = 'ESTADO' AND id_estado IS NOT NULL) OR
        (origen = 'TOTAL'  AND id_estado IS NULL))
);

-- una misma regla no se repite dentro de un tipo
CREATE UNIQUE INDEX ux_tipodisp_linea_regla
    ON public.m_tipodisponibilidad_linea (id_tipo, origen, COALESCE(id_estado, 0));
    """,
    r"""-- 3b) Existencia fisica: unidades de un articulo en una bodega, sumando TODOS
--     los estados y codigos de barra. p_id_bodega = 0 -> todas las bodegas.
--     NO depende del catalogo de tipos (no es configurable): es la base del
--     costo promedio, de la valoracion y del stock que muestra la compra.
CREATE OR REPLACE FUNCTION public.fn_existencia(
    p_id_emp       integer,
    p_id_bodega    integer,
    p_id_articulo  integer)
RETURNS integer
LANGUAGE sql
STABLE
AS $function$
    SELECT COALESCE(SUM(s.cantidad), 0)::integer
    FROM public.s_stkbodegas s
    WHERE s.id_emp = p_id_emp
      AND s.id_articulo = p_id_articulo
      AND (p_id_bodega = 0 OR s.id_bodega = p_id_bodega);
$function$;
    """,
    r"""-- 4) Funcion central (un item): disponibilidad de un articulo
--    p_id_bodega = 0  -> todas las bodegas de la empresa
--    p_id_codbarra = 0 -> todos los codigos de barra del articulo
CREATE OR REPLACE FUNCTION public.fn_disponibilidad(
    p_id_emp       integer,
    p_codigo       varchar,
    p_id_bodega    integer,
    p_id_articulo  integer,
    p_id_codbarra  integer DEFAULT 0)
RETURNS integer
LANGUAGE plpgsql
STABLE
AS $function$
DECLARE
    v_id_tipo integer;
    v_disp    integer;
BEGIN
    SELECT t.id INTO v_id_tipo
    FROM public.m_tipodisponibilidad t
    WHERE t.id_emp = p_id_emp AND t.codigo = p_codigo AND t.activo;

    IF v_id_tipo IS NULL THEN
        RAISE EXCEPTION 'ERR_VAL: El tipo de disponibilidad % no existe o esta inactivo para la empresa %',
            p_codigo, p_id_emp;
    END IF;

    WITH stk AS (
        SELECT s.id_estado, SUM(s.cantidad) AS cant
        FROM public.s_stkbodegas s
        WHERE s.id_emp = p_id_emp
          AND s.id_articulo = p_id_articulo
          AND (p_id_bodega = 0   OR s.id_bodega = p_id_bodega)
          AND (p_id_codbarra = 0 OR s.id_codbarra = p_id_codbarra)
        GROUP BY s.id_estado
    )
    SELECT COALESCE(SUM(
               l.signo * CASE l.origen
                             WHEN 'TOTAL' THEN (SELECT COALESCE(SUM(cant), 0) FROM stk)
                             ELSE COALESCE(k.cant, 0)
                         END), 0)::integer
    INTO v_disp
    FROM public.m_tipodisponibilidad_linea l
    LEFT JOIN stk k ON l.origen = 'ESTADO' AND k.id_estado = l.id_estado
    WHERE l.id_tipo = v_id_tipo;

    RETURN v_disp;
END;
$function$;
    """,
    r"""-- 5) Funcion central (por reporte): disponibilidad de todo el stock de la
--    empresa, por (bodega, articulo, codigo de barra). Un tipo sin lineas
--    devuelve cero filas (los consumidores usan LEFT JOIN + COALESCE 0).
CREATE OR REPLACE FUNCTION public.fn_disponibilidad_stock(
    p_id_emp  integer,
    p_codigo  varchar)
RETURNS TABLE (id_bodega integer, id_articulo integer, id_codbarra integer, disponible integer)
LANGUAGE plpgsql
STABLE
AS $function$
DECLARE
    v_id_tipo integer;
BEGIN
    SELECT t.id INTO v_id_tipo
    FROM public.m_tipodisponibilidad t
    WHERE t.id_emp = p_id_emp AND t.codigo = p_codigo AND t.activo;

    IF v_id_tipo IS NULL THEN
        RAISE EXCEPTION 'ERR_VAL: El tipo de disponibilidad % no existe o esta inactivo para la empresa %',
            p_codigo, p_id_emp;
    END IF;

    RETURN QUERY
    SELECT s.id_bodega, s.id_articulo, s.id_codbarra,
           COALESCE(SUM(
               CASE WHEN r.origen = 'TOTAL'            THEN r.signo * s.cantidad
                    WHEN r.id_estado = s.id_estado     THEN r.signo * s.cantidad
                    ELSE 0 END), 0)::integer
    FROM public.s_stkbodegas s
    CROSS JOIN (SELECT l.origen, l.id_estado, l.signo
                FROM public.m_tipodisponibilidad_linea l
                WHERE l.id_tipo = v_id_tipo) r
    WHERE s.id_emp = p_id_emp
    GROUP BY s.id_bodega, s.id_articulo, s.id_codbarra;
END;
$function$;
    """,
    r"""-- 6) Siembra idempotente de los 3 tipos del sistema para una empresa.
--    Regla de semilla = comportamiento actual: solo el estado 'Disponible'
--    suma. Se llama para las empresas existentes (paso 8) y desde la
--    creacion de empresa en el backend.
CREATE OR REPLACE PROCEDURE public.sp_disponibilidad_sembrar_empresa(IN p_id_emp integer)
LANGUAGE plpgsql
AS $procedure$
BEGIN
    INSERT INTO public.m_tipodisponibilidad
        (id_emp, codigo, nombre, controlar, es_sistema, activo, fecha_mod)
    SELECT p_id_emp, v.codigo, v.nombre, true, true, true, now()
    FROM (VALUES
            ('VENTAS',      'Disponible para ventas'),
            ('MOVIMIENTOS', 'Disponible para movimientos'),
            ('REPOSICION',  'Disponible para reposición')
         ) AS v (codigo, nombre)
    ON CONFLICT (id_emp, codigo) DO NOTHING;

    INSERT INTO public.m_tipodisponibilidad_linea (id_tipo, id_emp, origen, id_estado, signo)
    SELECT t.id, t.id_emp, 'ESTADO', e.id, 1
    FROM public.m_tipodisponibilidad t
    INNER JOIN public.m_estados e
            ON e.id_emp = t.id_emp AND lower(e.cod_estado) = 'disponible' AND e.activo
    WHERE t.id_emp = p_id_emp AND t.es_sistema
    ON CONFLICT DO NOTHING;
END;
$procedure$;
    """,
    r"""-- 7) Casilla "Disponible" del formulario de Estados: agrega o quita la
--    linea de suma del estado en los tipos del sistema de su empresa.
CREATE OR REPLACE PROCEDURE public.sp_estado_set_disponible(
    IN p_id_estado  integer,
    IN p_disponible boolean)
LANGUAGE plpgsql
AS $procedure$
DECLARE
    v_id_emp integer;
BEGIN
    SELECT e.id_emp INTO v_id_emp FROM public.m_estados e WHERE e.id = p_id_estado;

    IF v_id_emp IS NULL THEN
        RAISE EXCEPTION 'ERR_VAL: El estado % no existe', p_id_estado;
    END IF;

    IF p_disponible THEN
        INSERT INTO public.m_tipodisponibilidad_linea (id_tipo, id_emp, origen, id_estado, signo)
        SELECT t.id, t.id_emp, 'ESTADO', p_id_estado, 1
        FROM public.m_tipodisponibilidad t
        WHERE t.id_emp = v_id_emp AND t.es_sistema
        ON CONFLICT DO NOTHING;
    ELSE
        DELETE FROM public.m_tipodisponibilidad_linea l
        USING public.m_tipodisponibilidad t
        WHERE l.id_tipo = t.id
          AND t.id_emp = v_id_emp AND t.es_sistema
          AND l.origen = 'ESTADO' AND l.id_estado = p_id_estado AND l.signo = 1;
    END IF;
END;
$procedure$;
    """,
    r"""-- 8) Semilla para todas las empresas existentes + aviso de las que
--    quedarian sin ningun estado que sume en VENTAS.
DO $seed$
DECLARE
    r record;
BEGIN
    FOR r IN SELECT id_emp FROM public.md_empresas ORDER BY id_emp LOOP
        CALL public.sp_disponibilidad_sembrar_empresa(r.id_emp);
    END LOOP;

    FOR r IN
        SELECT e.id_emp
        FROM public.md_empresas e
        WHERE NOT EXISTS (
            SELECT 1
            FROM public.m_tipodisponibilidad t
            INNER JOIN public.m_tipodisponibilidad_linea l ON l.id_tipo = t.id
            WHERE t.id_emp = e.id_emp AND t.codigo = 'VENTAS')
        ORDER BY e.id_emp
    LOOP
        RAISE NOTICE 'Empresa % sin ningun estado que sume en VENTAS (revisar su catalogo de estados)', r.id_emp;
    END LOOP;
END
$seed$;
    """,
]

SQL_DOWNGRADE = [
    "DROP PROCEDURE public.sp_estado_set_disponible(integer, boolean)",
    "DROP PROCEDURE public.sp_disponibilidad_sembrar_empresa(integer)",
    "DROP FUNCTION  public.fn_existencia(integer, integer, integer)",
    "DROP FUNCTION  public.fn_disponibilidad_stock(integer, varchar)",
    "DROP FUNCTION  public.fn_disponibilidad(integer, varchar, integer, integer, integer)",
    "DROP TABLE     public.m_tipodisponibilidad_linea",
    "DROP TABLE     public.m_tipodisponibilidad",
    "ALTER TABLE    public.m_estados DROP CONSTRAINT ux_estados_id_emp",
]


def upgrade() -> None:
    for sql in SQL_UPGRADE:
        op.execute(sql)


def downgrade() -> None:
    for sql in SQL_DOWNGRADE:
        op.execute(sql)
