"""Capacidades de cada proveedor de facturacion electronica.

Viven en codigo (no en la BD) porque describen lo que sabe hacer su adaptador: un campo en la BD no
le da al adaptador una capacidad que no tiene y dejaria dos fuentes de verdad. Cada adaptador
registra aqui lo suyo cuando se implementa.
"""

import os

# Proveedores cuyo adaptador ya esta implementado Y que asignan ellos el numero fiscal (serie + numero)
# al validar el documento. En una empresa con facturacion electronica activa con uno de estos, la venta
# se guarda con el numero fiscal PENDIENTE (los ledgers usan el codigo unico) y el numero llega con la
# validacion. FACTUS se agrego con el orquestador de envio (N3); un proveedor nuevo se agrega aqui cuando su
# adaptador y su envio esten probados. Con la facturacion electronica INACTIVA en una empresa, Nekoor sigue
# asignando el numero desde la resolucion, como siempre.
PROVEEDORES_QUE_ASIGNAN_NUMERO: set = {"FACTUS"}

# Clases de documento de venta (m_documventas.clase_docum) que se emiten electronicamente. Las notas
# credito/debito quedan fuera hasta que exista su flujo electronico: se siguen numerando en Nekoor.
CLASES_ELECTRONICAS = frozenset({"Factura"})


# Software que genera la factura (se imprime junto al proveedor tecnologico). El NIT es opcional: se define con
# la variable de entorno SOFTWARE_NIT cuando se tenga.
SOFTWARE_NOMBRE = "Nekoor"
SOFTWARE_NIT = os.getenv("SOFTWARE_NIT") or None
