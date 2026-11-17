"""contabilidad 0b (paso 1): columnas de cuenta contable en los maestros existentes

Revision ID: b2d0c7e19a55
Revises: a1c0de0b7f31

Spec: docs/tecnica/specs/contabilidad/fase-0-catalogos.md, bloque 0b.

Agrega, SOLO COMO COLUMNAS NUEVAS NULABLES, las referencias al plan de cuentas que reemplazan a los
textos sueltos (que ya no significan nada: valores como '0', '1', 'SRV', '131005'):

  m_articulos                  id_grupocontable              -> m_grupocontable
  m_impuesto                   id_cuenta_vta / id_cuenta_cmp -> IVA generado / descontable
                               id_cuenta_dev_vta / id_cuenta_dev_cmp -> devoluciones
                               concepto_retencion            -> concepto de retencion (retenciones con m_impuesto)
  m_motivoajuste, m_motivodevolucion, m_motivodevolucionventa,
  m_banco, m_cajas, m_mediopagos   id_cuenta                -> m_cuentacontable

Todas las FK son COMPUESTAS (id_emp, id) para que una fila no pueda apuntar a una cuenta o grupo de
otra empresa. Con MATCH SIMPLE una columna nula no se valida (el campo es opcional).

La eliminacion de las columnas de texto viejas va en la migracion siguiente (c4a1f6d83e27), despues de
cambiar el codigo.
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'b2d0c7e19a55'
down_revision: Union[str, Sequence[str], None] = 'a1c0de0b7f31'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (tabla, columna, tabla destino)
COLUMNAS = [
    ('m_articulos', 'id_grupocontable', 'm_grupocontable'),
    ('m_impuesto', 'id_cuenta_vta', 'm_cuentacontable'),
    ('m_impuesto', 'id_cuenta_cmp', 'm_cuentacontable'),
    ('m_impuesto', 'id_cuenta_dev_vta', 'm_cuentacontable'),
    ('m_impuesto', 'id_cuenta_dev_cmp', 'm_cuentacontable'),
    ('m_motivoajuste', 'id_cuenta', 'm_cuentacontable'),
    ('m_motivodevolucion', 'id_cuenta', 'm_cuentacontable'),
    ('m_motivodevolucionventa', 'id_cuenta', 'm_cuentacontable'),
    ('m_banco', 'id_cuenta', 'm_cuentacontable'),
    ('m_cajas', 'id_cuenta', 'm_cuentacontable'),
    ('m_mediopagos', 'id_cuenta', 'm_cuentacontable'),
]


def upgrade() -> None:
    for tabla, columna, destino in COLUMNAS:
        op.execute(f"ALTER TABLE public.{tabla} ADD COLUMN {columna} integer")
        op.execute(
            f"ALTER TABLE public.{tabla} ADD CONSTRAINT fk_{tabla}_{columna} "
            f"FOREIGN KEY (id_emp, {columna}) REFERENCES public.{destino} (id_emp, id)")
    op.execute("ALTER TABLE public.m_impuesto ADD COLUMN concepto_retencion varchar(30)")


def downgrade() -> None:
    op.execute("ALTER TABLE public.m_impuesto DROP COLUMN concepto_retencion")
    for tabla, columna, _ in reversed(COLUMNAS):
        op.execute(f"ALTER TABLE public.{tabla} DROP CONSTRAINT fk_{tabla}_{columna}")
        op.execute(f"ALTER TABLE public.{tabla} DROP COLUMN {columna}")
