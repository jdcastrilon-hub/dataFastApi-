"""inventario fisico: registro de la carga de conteo por equipo

Revision ID: d3a7b9e1f452
Revises: c8f2a4d6e931

Modulo Stock > Inventario Fisico > "2. Carga de resultado".

  td_inventariofisico_carga   una fila por (inventario, equipo) con la ULTIMA carga de su Excel:
                              quien, cuando, cuantas lineas contó y el punto de corte.

id_trans_corte es un valor de la secuencia global id_transaccion tomado en el momento de la carga.
Todas las transacciones (t_*) comparten esa secuencia, asi que "movimiento posterior al corte" =
p_stock.id_trans > id_trans_corte, sin depender del reloj del cliente ni agregar columnas a p_stock
(se usa en la revision de diferencias cuando la bodega NO se bloquea durante el conteo).

Volver a subir el Excel de un equipo REEMPLAZA su fila (y su conteo): mientras el inventario no este
CERRADO se puede corregir.
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'd3a7b9e1f452'
down_revision: Union[str, Sequence[str], None] = 'c8f2a4d6e931'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.td_inventariofisico_carga (
            id_trans         bigint       NOT NULL,
            nro_equipo       smallint     NOT NULL,
            fecha_carga      timestamp    NOT NULL,
            usuario_carga    varchar(50),
            nombre_archivo   varchar(200),
            lineas_contadas  integer      NOT NULL,
            lineas_vacias    integer      NOT NULL,
            id_trans_corte   bigint       NOT NULL,
            CONSTRAINT pk_td_inventariofisico_carga PRIMARY KEY (id_trans, nro_equipo),
            CONSTRAINT fk_td_invfis_carga_cab FOREIGN KEY (id_trans)
                REFERENCES public.t_inventariofisico (id_trans) ON DELETE CASCADE
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE public.td_inventariofisico_carga")
