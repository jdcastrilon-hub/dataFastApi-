"""inventario fisico: cabecera, alcance, contadores, asignacion subcategoria->equipo y foto de stock

Revision ID: c8f2a4d6e931
Revises: b4e9c2a7d513

Modulo Stock > Inventario Fisico (pasos 1 y 2: que se cuenta y quien cuenta que).

  t_inventariofisico              cabecera (bodega + estado + alcance + parametros copiados de m_confstock)
  td_inventariofisico_alcance     subcategorias que entran al inventario (alcance YA expandido)
  td_inventariofisico_contador    nombres de quienes cuentan, agrupados en equipos (nro_equipo);
                                  un responsable por equipo es quien digita el Excel
  td_inventariofisico_asignacion  subcategoria -> equipo (una sola fila por subcategoria)
  td_inventariofisico             foto de stock: una linea por codigo de barra (y lote) con la cantidad
                                  teorica y el costo del momento; las columnas de conteo quedan en NULL
                                  hasta el paso 3 (subida del Excel)

Los parametros de m_confstock (conteo ciego, tolerancias, motivos) se COPIAN a la cabecera al iniciar:
si alguien cambia la configuracion con un inventario abierto, ese inventario no cambia sus reglas.

Tambien siembra el numerador INVENTARIOFISICO para las empresas existentes (las nuevas lo crean solas
en el primer uso, ver repository_numerador.siguiente_numerador).
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'c8f2a4d6e931'
down_revision: Union[str, Sequence[str], None] = 'b4e9c2a7d513'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.t_inventariofisico (
            id_trans                  bigint        NOT NULL DEFAULT nextval('id_transaccion'),
            id_emp                    integer       NOT NULL,
            id_bodega                 integer       NOT NULL,
            id_estado                 integer       NOT NULL,
            documento                 varchar(10)   NOT NULL,
            nro_docum                 integer       NOT NULL,
            fecha_foto                timestamp     NOT NULL,
            tipo_alcance              varchar(12)   NOT NULL,
            id_negocio                integer,
            incluir_sin_existencias   boolean       NOT NULL DEFAULT false,
            -- Estado del DOCUMENTO de inventario (distinto de id_estado = estado de stock que se cuenta)
            estado_inventario         varchar(10)   NOT NULL DEFAULT 'ABIERTO',
            -- Parametros copiados de m_confstock al iniciar
            conteo_ciego              boolean       NOT NULL DEFAULT true,
            tolerancia_pct            numeric(5,2),
            tolerancia_valor          numeric(18,2),
            id_motivo_sobrante        integer,
            id_motivo_faltante        integer,
            -- Ajustes generados al cerrar (paso 4)
            id_trans_ajuste_sobrante  bigint,
            id_trans_ajuste_faltante  bigint,
            observacion               varchar(250),
            vista                     varchar(16)   NOT NULL,
            fecha_mod                 timestamp     NOT NULL DEFAULT now(),
            logs                      json,
            CONSTRAINT t_inventariofisico_pk PRIMARY KEY (id_trans),
            CONSTRAINT t_inventariofisico_emp_fk FOREIGN KEY (id_emp) REFERENCES public.md_empresas (id_emp),
            CONSTRAINT t_inventariofisico_bodega_fk FOREIGN KEY (id_bodega) REFERENCES public.m_bodegas (id),
            CONSTRAINT t_inventariofisico_estado_fk FOREIGN KEY (id_estado) REFERENCES public.m_estados (id),
            CONSTRAINT t_inventariofisico_negocio_fk FOREIGN KEY (id_negocio) REFERENCES public.m_negocios (id),
            CONSTRAINT t_inventariofisico_motivo_sobrante_fk FOREIGN KEY (id_motivo_sobrante) REFERENCES public.m_motivoajuste (id),
            CONSTRAINT t_inventariofisico_motivo_faltante_fk FOREIGN KEY (id_motivo_faltante) REFERENCES public.m_motivoajuste (id),
            CONSTRAINT ck_t_inventariofisico_alcance CHECK (tipo_alcance IN ('BODEGA', 'CATEGORIA', 'SUBCATEGORIA')),
            CONSTRAINT ck_t_inventariofisico_estado CHECK (estado_inventario IN ('ABIERTO', 'CONTADO', 'CERRADO'))
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX ux_t_inventariofisico_doc
            ON public.t_inventariofisico (id_emp, documento, nro_docum)
    """)
    # Consultas habituales: lista por empresa y el control de cruce entre inventarios abiertos
    op.execute("""
        CREATE INDEX ix_t_inventariofisico_abiertos
            ON public.t_inventariofisico (id_emp, id_bodega, id_estado)
            WHERE estado_inventario <> 'CERRADO'
    """)

    op.execute("""
        CREATE TABLE public.td_inventariofisico_alcance (
            id_trans         bigint   NOT NULL,
            id_subcategoria  integer  NOT NULL,
            CONSTRAINT td_inventariofisico_alcance_pk PRIMARY KEY (id_trans, id_subcategoria),
            CONSTRAINT td_inventariofisico_alcance_trans_fk FOREIGN KEY (id_trans)
                REFERENCES public.t_inventariofisico (id_trans) ON DELETE CASCADE,
            CONSTRAINT td_inventariofisico_alcance_subcat_fk FOREIGN KEY (id_subcategoria)
                REFERENCES public.m_subcategorias (id)
        )
    """)

    op.execute("""
        CREATE TABLE public.td_inventariofisico_contador (
            id_trans        bigint        NOT NULL,
            linea           integer       NOT NULL,
            nombre          varchar(80)   NOT NULL,
            nro_equipo      smallint      NOT NULL,
            es_responsable  boolean       NOT NULL DEFAULT false,
            CONSTRAINT td_inventariofisico_contador_pk PRIMARY KEY (id_trans, linea),
            CONSTRAINT td_inventariofisico_contador_trans_fk FOREIGN KEY (id_trans)
                REFERENCES public.t_inventariofisico (id_trans) ON DELETE CASCADE,
            CONSTRAINT ck_td_inventariofisico_contador_equipo CHECK (nro_equipo >= 1)
        )
    """)
    # Mismo nombre no se repite dentro del inventario (sin distinguir mayusculas)
    op.execute("""
        CREATE UNIQUE INDEX ux_td_inventariofisico_contador_nombre
            ON public.td_inventariofisico_contador (id_trans, lower(nombre))
    """)
    # A lo sumo un responsable por equipo (que haya EXACTAMENTE uno lo valida el backend)
    op.execute("""
        CREATE UNIQUE INDEX ux_td_inventariofisico_contador_responsable
            ON public.td_inventariofisico_contador (id_trans, nro_equipo)
            WHERE es_responsable
    """)

    # nro_equipo no tiene FK: en la tabla de contadores se repite por integrante (lo valida el backend)
    op.execute("""
        CREATE TABLE public.td_inventariofisico_asignacion (
            id_trans         bigint    NOT NULL,
            id_subcategoria  integer   NOT NULL,
            nro_equipo       smallint  NOT NULL,
            CONSTRAINT td_inventariofisico_asignacion_pk PRIMARY KEY (id_trans, id_subcategoria),
            CONSTRAINT td_inventariofisico_asignacion_alcance_fk FOREIGN KEY (id_trans, id_subcategoria)
                REFERENCES public.td_inventariofisico_alcance (id_trans, id_subcategoria) ON DELETE CASCADE,
            CONSTRAINT ck_td_inventariofisico_asignacion_equipo CHECK (nro_equipo >= 1)
        )
    """)

    op.execute("""
        CREATE TABLE public.td_inventariofisico (
            id_trans         bigint         NOT NULL,
            linea            integer        NOT NULL,
            id_articulo      integer        NOT NULL,
            id_codbarra      integer        NOT NULL,
            -- 0 = sin lote (mismo convenio que p_stock / td_ajustestock)
            id_lote          integer        NOT NULL DEFAULT 0,
            -- Subcategoria en el momento de la foto: si el articulo cambia despues, la linea no se mueve de equipo
            id_subcategoria  integer        NOT NULL,
            cant_teorica     integer        NOT NULL,
            costo_unitario   numeric(20,2)  NOT NULL DEFAULT 0,
            -- Conteo (paso 3): NULL = no contado, 0 = contado en cero
            cant_contada     integer,
            cant_reconteo    integer,
            es_agregada      boolean        NOT NULL DEFAULT false,
            obs_conteo       varchar(250),
            CONSTRAINT td_inventariofisico_pk PRIMARY KEY (id_trans, linea),
            CONSTRAINT td_inventariofisico_trans_fk FOREIGN KEY (id_trans)
                REFERENCES public.t_inventariofisico (id_trans) ON DELETE CASCADE,
            CONSTRAINT td_inventariofisico_codbarra_fk FOREIGN KEY (id_articulo, id_codbarra)
                REFERENCES public.m_artxcodigobarra (id_articulo, id_codbarra)
        )
    """)
    op.execute("""
        CREATE INDEX ix_td_inventariofisico_subcat
            ON public.td_inventariofisico (id_trans, id_subcategoria)
    """)

    op.execute("""
        INSERT INTO public.md_numeradores (id_emp, codigo, ultimo_valor, requiere_consecutivo)
        SELECT e.id_emp, 'INVENTARIOFISICO', 0, true
        FROM public.md_empresas e
        ON CONFLICT (id_emp, codigo) DO NOTHING
    """)


def downgrade() -> None:
    op.execute("DELETE FROM public.md_numeradores WHERE codigo = 'INVENTARIOFISICO'")
    op.execute("DROP TABLE public.td_inventariofisico")
    op.execute("DROP TABLE public.td_inventariofisico_asignacion")
    op.execute("DROP TABLE public.td_inventariofisico_contador")
    op.execute("DROP TABLE public.td_inventariofisico_alcance")
    op.execute("DROP TABLE public.t_inventariofisico")
