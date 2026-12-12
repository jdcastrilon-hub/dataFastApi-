"""correo: configuracion estandar de la plataforma, correo de la empresa y registro de pruebas de envio

Revision ID: a7e3c5f1b928
Revises: d4a7c1e9b352
Create Date: 2026-12-12 00:00:00.000000

Spec: docs/tecnica/specs/core/notificaciones.md (fase 1A: configuracion + boton «Probar correo»)

- md_plataforma_mail : SMTP estandar de Nekoor. UNA sola fila (id = 1). La clave va cifrada (app/core/cifrado.py).
- md_empresa_mail    : correo de cada empresa (nombre visible, correo de respuestas y, si lo activa, su propio SMTP).
                       Sin fila = la empresa usa el estandar de Nekoor.
- t_correo_prueba    : cada prueba de envio (quien, a donde, con que origen, resultado). Auditoria y limite por hora.

No se toca ninguna tabla existente.
"""
from alembic import op
from sqlalchemy import text


# revision identifiers, used by Alembic.
revision = 'a7e3c5f1b928'
down_revision = 'd4a7c1e9b352'
branch_labels = None
depends_on = None


def aplicar(conn) -> None:
    """Cuerpo de la migracion sobre una conexion (separado para poder probarlo dentro de una transaccion que se descarta)."""
    conn.execute(text("""
        CREATE TABLE public.md_plataforma_mail (
            id              smallint     PRIMARY KEY DEFAULT 1,
            host            varchar(120) NOT NULL,
            puerto          integer      NOT NULL,
            seguridad       varchar(8)   NOT NULL,
            usuario         varchar(120) NOT NULL,
            clave_cifrada   text         NOT NULL,
            remitente       varchar(120) NOT NULL,
            nombre_visible  varchar(60)  NOT NULL DEFAULT 'Nekoor',
            activo          boolean      NOT NULL DEFAULT true,
            verificado_en   timestamp,
            ultimo_error    text,
            fecha_mod       timestamp    NOT NULL DEFAULT now(),
            CONSTRAINT ck_plataforma_mail_unica     CHECK (id = 1),
            CONSTRAINT ck_plataforma_mail_seguridad CHECK (seguridad IN ('SSL', 'STARTTLS')),
            CONSTRAINT ck_plataforma_mail_puerto    CHECK (puerto BETWEEN 1 AND 65535)
        )
    """))

    conn.execute(text("""
        CREATE TABLE public.md_empresa_mail (
            id_emp            integer      PRIMARY KEY REFERENCES public.md_empresas (id_emp) ON DELETE CASCADE,
            usar_propio       boolean      NOT NULL DEFAULT false,
            nombre_visible    varchar(60),
            correo_respuesta  varchar(120),
            copia_oculta      varchar(120),
            host              varchar(120),
            puerto            integer,
            seguridad         varchar(8),
            usuario           varchar(120),
            clave_cifrada     text,
            remitente         varchar(120),
            verificado_en     timestamp,
            ultimo_error      text,
            fecha_mod         timestamp    NOT NULL DEFAULT now(),
            CONSTRAINT ck_empresa_mail_seguridad CHECK (seguridad IS NULL OR seguridad IN ('SSL', 'STARTTLS')),
            CONSTRAINT ck_empresa_mail_puerto    CHECK (puerto IS NULL OR puerto BETWEEN 1 AND 65535),
            -- con el servidor propio encendido tiene que estar todo lo necesario para conectarse
            CONSTRAINT ck_empresa_mail_propio_completo CHECK (
                usar_propio = false
                OR (host IS NOT NULL AND puerto IS NOT NULL AND seguridad IS NOT NULL
                    AND usuario IS NOT NULL AND clave_cifrada IS NOT NULL AND remitente IS NOT NULL))
        )
    """))

    conn.execute(text("""
        CREATE TABLE public.t_correo_prueba (
            id          bigserial    PRIMARY KEY,
            id_emp      integer      NOT NULL REFERENCES public.md_empresas (id_emp) ON DELETE CASCADE,
            id_usuario  integer      NOT NULL,
            destino     varchar(120) NOT NULL,
            origen      varchar(8)   NOT NULL,
            ok          boolean      NOT NULL,
            error       text,
            fecha       timestamp    NOT NULL DEFAULT now(),
            CONSTRAINT ck_correo_prueba_origen CHECK (origen IN ('CENTRAL', 'PROPIO'))
        )
    """))
    # El limite por hora cuenta las pruebas recientes de la empresa
    conn.execute(text("CREATE INDEX ix_correo_prueba_emp_fecha ON public.t_correo_prueba (id_emp, fecha DESC)"))


def upgrade() -> None:
    aplicar(op.get_bind())


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS public.t_correo_prueba")
    op.execute("DROP TABLE IF EXISTS public.md_empresa_mail")
    op.execute("DROP TABLE IF EXISTS public.md_plataforma_mail")
