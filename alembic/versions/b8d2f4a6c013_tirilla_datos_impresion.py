"""tirilla / representacion grafica: datos de la empresa, logo, configuracion de impresion, proveedor y resolucion

- md_empresas: regimen_fiscal y codigo_ciiu (se imprimen si la empresa lo decide).
- md_empresa_logo: el logo de la empresa como binario (bytea), en tabla aparte para no arrastrar los bytes
  en cada consulta de la empresa.
- m_confimpresion: configuracion de impresion por empresa (logo si/no, ancho del papel POS, texto de pie y
  si se muestran regimen y CIIU). Sin fila = valores por defecto (los resuelve el repository).
- m_proveedor_fe: razon_social y nit del proveedor tecnologico (Factus: FACTUS S A S, 901724254).
- t_facturaelectronica: copia de la resolucion de numeracion de CADA factura (se llena al validarse) para que la
  reimpresion de una factura vieja siga mostrando la resolucion que tenia al emitirse. Se rellena desde la
  respuesta guardada de las facturas ya validadas.
- Empresa 1: regimen «Responsable de IVA» y CIIU 4711 (valor provisional, lo valida el contador).

Revision ID: b8d2f4a6c013
Revises: a3e6c8f1b947
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'b8d2f4a6c013'
down_revision: Union[str, Sequence[str], None] = 'a3e6c8f1b947'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PIE_LINEA_1 = "Cambios dentro de 8 días con factura."
PIE_LINEA_2 = "¡Gracias por su compra!"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE public.md_empresas
            ADD COLUMN regimen_fiscal varchar(60) NULL,
            ADD COLUMN codigo_ciiu varchar(10) NULL
    """)
    op.execute("UPDATE public.md_empresas SET regimen_fiscal = 'Responsable de IVA', codigo_ciiu = '4711' WHERE id_emp = 1")

    op.execute("""
        CREATE TABLE public.md_empresa_logo (
            id_emp integer PRIMARY KEY REFERENCES public.md_empresas (id_emp),
            imagen bytea NOT NULL,
            tipo_mime varchar(30) NOT NULL DEFAULT 'image/png',
            ancho integer NOT NULL,
            alto integer NOT NULL,
            huella varchar(64) NOT NULL,
            fecha_mod timestamp NOT NULL DEFAULT now()
        )
    """)

    op.execute(f"""
        CREATE TABLE public.m_confimpresion (
            id_emp integer PRIMARY KEY REFERENCES public.md_empresas (id_emp),
            usar_logo boolean NOT NULL DEFAULT false,
            ancho_papel smallint NOT NULL DEFAULT 80 CONSTRAINT ck_m_confimpresion_ancho CHECK (ancho_papel IN (58, 80)),
            texto_pie varchar(300) NOT NULL DEFAULT ('{PIE_LINEA_1}' || chr(10) || '{PIE_LINEA_2}'),
            mostrar_regimen boolean NOT NULL DEFAULT true,
            mostrar_ciiu boolean NOT NULL DEFAULT false,
            logs json NULL,
            fecha_mod timestamp NOT NULL DEFAULT now()
        )
    """)

    op.execute("""
        ALTER TABLE public.m_proveedor_fe
            ADD COLUMN razon_social varchar(100) NULL,
            ADD COLUMN nit varchar(20) NULL
    """)
    op.execute("UPDATE public.m_proveedor_fe SET razon_social = 'FACTUS S A S', nit = '901724254' WHERE codigo = 'FACTUS'")

    op.execute("""
        ALTER TABLE public.t_facturaelectronica
            ADD COLUMN resolucion_numero varchar(30) NULL,
            ADD COLUMN resolucion_fecha date NULL,
            ADD COLUMN resolucion_vigencia_hasta date NULL,
            ADD COLUMN rango_desde bigint NULL,
            ADD COLUMN rango_hasta bigint NULL
    """)
    # Facturas ya validadas: la resolucion esta en la respuesta guardada (data.numbering_range; fechas dd-mm-yyyy)
    op.execute("""
        UPDATE public.t_facturaelectronica
        SET resolucion_numero = rango->>'resolution_number',
            resolucion_fecha = CASE WHEN rango->>'start_date' ~ '^\\d{2}-\\d{2}-\\d{4}$' THEN to_date(rango->>'start_date', 'DD-MM-YYYY') END,
            resolucion_vigencia_hasta = CASE WHEN rango->>'end_date' ~ '^\\d{2}-\\d{2}-\\d{4}$' THEN to_date(rango->>'end_date', 'DD-MM-YYYY') END,
            rango_desde = CASE WHEN rango->>'from' ~ '^\\d+$' THEN (rango->>'from')::bigint END,
            rango_hasta = CASE WHEN rango->>'to' ~ '^\\d+$' THEN (rango->>'to')::bigint END
        FROM (
            SELECT id, COALESCE(respuesta->'data'->'bill'->'numbering_range', respuesta->'data'->'numbering_range') AS rango
            FROM public.t_facturaelectronica WHERE estado = 'VALIDADA'
        ) x
        WHERE public.t_facturaelectronica.id = x.id AND x.rango IS NOT NULL
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE public.t_facturaelectronica
            DROP COLUMN resolucion_numero, DROP COLUMN resolucion_fecha, DROP COLUMN resolucion_vigencia_hasta,
            DROP COLUMN rango_desde, DROP COLUMN rango_hasta
    """)
    op.execute("ALTER TABLE public.m_proveedor_fe DROP COLUMN razon_social, DROP COLUMN nit")
    op.execute("DROP TABLE public.m_confimpresion")
    op.execute("DROP TABLE public.md_empresa_logo")
    op.execute("ALTER TABLE public.md_empresas DROP COLUMN regimen_fiscal, DROP COLUMN codigo_ciiu")
