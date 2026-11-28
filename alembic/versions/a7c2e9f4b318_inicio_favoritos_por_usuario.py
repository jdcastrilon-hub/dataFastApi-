"""inicio: accesos rapidos (favoritos) por usuario y empresa

Spec: docs/tecnica/specs/core/inicio-y-favoritos.md

- md_menu.permite_favorito: que pantallas se pueden marcar. Los monitores y reportes no. Un monitor que se
  agregue despues debe crearse con permiteFavorito=false (POST /core/menu/agregar).
- md_usuariofavorito: maximo 8 por usuario y empresa. El tope lo garantiza la base: "orden" va de 1 a 8 y no
  se repite. La restriccion de orden es DEFERRABLE INITIALLY IMMEDIATE porque al quitar un favorito los que
  siguen suben un puesto con un solo UPDATE; sin eso la base revisa fila por fila y el UPDATE falla.
- La llave hacia md_empresaxuser garantiza que solo haya favoritos de un usuario en una empresa a la que
  pertenece; si se le quita esa pertenencia, sus favoritos se borran con ella.

Revision ID: a7c2e9f4b318
Revises: d6f1b8c4a953
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'a7c2e9f4b318'
down_revision: Union[str, Sequence[str], None] = 'd6f1b8c4a953'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

MONITORES = ('INV_MON', 'COM_MON', 'VEN_MON', 'VEN_FEMON', 'TES_MON', 'PRE_MON')


def upgrade() -> None:
    op.execute("ALTER TABLE public.md_menu ADD COLUMN permite_favorito boolean NOT NULL DEFAULT true")
    codigos = ", ".join(f"'{c}'" for c in MONITORES)
    op.execute(f"UPDATE public.md_menu SET permite_favorito = false WHERE codigo IN ({codigos})")

    op.execute("""
        CREATE TABLE public.md_usuariofavorito (
            id_usuario  integer     NOT NULL,
            id_emp      integer     NOT NULL,
            id_menu     integer     NOT NULL,
            tipo        varchar(5)  NOT NULL,   -- 'LISTA' abre la pantalla, 'NUEVO' el formulario en blanco
            orden       smallint    NOT NULL,   -- posicion 1 a 8 en el inicio
            fecha_mod   timestamp   NOT NULL DEFAULT now(),

            CONSTRAINT pk_md_usuariofavorito
                PRIMARY KEY (id_usuario, id_emp, id_menu, tipo),
            CONSTRAINT fk_md_usuariofavorito_usuarioempresa
                FOREIGN KEY (id_usuario, id_emp)
                REFERENCES public.md_empresaxuser (id_usuario, id_emp) ON DELETE CASCADE,
            CONSTRAINT fk_md_usuariofavorito_menu
                FOREIGN KEY (id_menu)
                REFERENCES public.md_menu (id_menu) ON DELETE CASCADE,
            CONSTRAINT ck_md_usuariofavorito_tipo
                CHECK (tipo IN ('LISTA', 'NUEVO')),
            CONSTRAINT ck_md_usuariofavorito_orden
                CHECK (orden BETWEEN 1 AND 8),
            CONSTRAINT uq_md_usuariofavorito_orden
                UNIQUE (id_usuario, id_emp, orden) DEFERRABLE INITIALLY IMMEDIATE
        )
    """)
    op.execute("COMMENT ON TABLE public.md_usuariofavorito IS "
               "'Accesos rapidos de cada usuario en cada empresa (maximo 8).'")


def downgrade() -> None:
    op.execute("DROP TABLE public.md_usuariofavorito")
    op.execute("ALTER TABLE public.md_menu DROP COLUMN permite_favorito")
