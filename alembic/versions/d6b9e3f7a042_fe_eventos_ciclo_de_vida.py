"""t_fe_evento: historia del ciclo de vida de cada factura electronica

t_facturaelectronica solo guarda el ULTIMO estado y el ultimo error; esta tabla guarda un registro por cada hecho
(creada, cada intento de envio con su resultado y duracion, reenvio manual, edicion de la venta, recuperacion de una fila
atascada) para auditar el ciclo con la DIAN. Es de solo agregar (no se actualiza ni se borra salvo en cascada con la
factura) y se escribe dentro de la misma transaccion que el cambio de estado. Las facturas que ya existian reciben un
historial reconstruido (creacion + resultado actual), marcado con `reconstruido` en el detalle.

Revision ID: d6b9e3f7a042
Revises: c4f7a9d1e582
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'd6b9e3f7a042'
down_revision: Union[str, Sequence[str], None] = 'c4f7a9d1e582'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.t_fe_evento (
            id bigserial PRIMARY KEY,
            id_emp integer NOT NULL,
            id_trans bigint NOT NULL,
            id_factura_e integer NOT NULL REFERENCES public.t_facturaelectronica (id) ON DELETE CASCADE,
            fecha timestamp NOT NULL DEFAULT now(),
            tipo varchar(15) NOT NULL,
            estado varchar(15) NULL,
            codigo_error varchar(30) NULL,
            mensaje text NULL,
            origen varchar(15) NULL,
            intento integer NULL,
            duracion_ms integer NULL,
            http_estado integer NULL,
            usuario varchar(50) NULL,
            detalle jsonb NULL,
            CONSTRAINT ck_t_fe_evento_tipo CHECK (tipo IN ('CREADA', 'INTENTO', 'REENVIO', 'EDICION', 'RECUPERADA'))
        )
    """)
    op.execute("CREATE INDEX ix_t_fe_evento_venta ON public.t_fe_evento (id_emp, id_trans, fecha, id)")
    op.execute("CREATE INDEX ix_t_fe_evento_fecha ON public.t_fe_evento (id_emp, fecha)")

    # Historial reconstruido de lo que ya existe
    op.execute("""
        INSERT INTO public.t_fe_evento (id_emp, id_trans, id_factura_e, fecha, tipo, estado, origen, mensaje, detalle)
        SELECT id_emp, id_trans, id, creada_en, 'CREADA', 'PENDIENTE', 'VENTA',
               'La venta se registró y la factura electrónica quedó en cola.', '{"reconstruido": true}'::jsonb
        FROM public.t_facturaelectronica
    """)
    op.execute("""
        INSERT INTO public.t_fe_evento (id_emp, id_trans, id_factura_e, fecha, tipo, estado, codigo_error, mensaje, intento, detalle)
        SELECT id_emp, id_trans, id, COALESCE(validada_en, fecha_mod), 'INTENTO', estado, codigo_error,
               COALESCE(ultimo_error, CASE WHEN estado = 'VALIDADA' THEN 'Validada por la DIAN.' END), intentos,
               jsonb_build_object('reconstruido', true,
                                  'numero', CASE WHEN numero_fiscal IS NOT NULL THEN COALESCE(prefijo_fiscal, '') || numero_fiscal::text END)
        FROM public.t_facturaelectronica
        WHERE estado = 'VALIDADA' OR (intentos > 0 AND estado IN ('ERROR_DATOS', 'RECHAZADA', 'PENDIENTE'))
    """)


def downgrade() -> None:
    op.execute("DROP TABLE public.t_fe_evento")
