import os
import re
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request , status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from app.exception_handlers import add_exception_handlers
from app.docs_modulos import add_docs_por_modulo, DESCRIPCION_API, SWAGGER_UI_PARAMETERS
from app.modules.core.pais.controller import router as pais_router
from app.modules.stock.bodegas.controller_bodega import router as bodegas
from app.modules.core.sucursales.controller_sucursal import router as sucursales
from app.modules.stock.categorias.controller_categoria import router as categorias
from app.modules.stock.articulos.controller_articulos import router as articulos
from app.modules.stock.unidades.controller_unidad import router as unidades
from app.modules.stock.costeo.controller_costeo import router as costeo
from app.modules.stock.motivosStock.controller_motivoajuste import router as motivos
from app.modules.stock.ajusteStock.controller_ajusteStock import router as ajustestock
from app.modules.stock.estados.controller_estado import router as estados
from app.modules.stock.trasladostock.controller_trasladoStock import router as traslado
from app.modules.stock.cargastock.controller_cargastock import router as cargastock
from app.modules.stock.confstock.controller_confstock import router as confstock
from app.modules.stock.inventariofisico.controller_inventariofisico import router as inventariofisico
from app.modules.stock.inventariofisico.controller_conteo import router as cargaresultado
from app.modules.stock.tiposervicio.controller_servicios import router as tiposervicio
from app.modules.stock.monitorstock.controller_monitor import router as monitorstock
from app.modules.core.empresas.controller_empresa import router as empresas
from app.modules.core.negocios.controller_negocio import router as negocios
from app.modules.contabilidad.confcontable.controller_confcontable import router as confcontable
from app.modules.contabilidad.auxiliares.controller_auxiliar import router as auxiliarescontables
from app.modules.contabilidad.rubros.controller_rubro import router as rubroscontables
from app.modules.contabilidad.cuentas.controller_cuenta import router as cuentascontables
from app.modules.contabilidad.centroscosto.controller_centrocosto import router as centroscosto
from app.modules.contabilidad.tiposcomprobante.controller_tipocomprobante import router as tiposcomprobante
from app.modules.contabilidad.gruposcontables.controller_grupocontable import router as gruposcontables
from app.modules.contabilidad.comprobantes.controller_comprobante import router as comprobantescontables
from app.modules.contabilidad.titulares.controller_titular import router as titularescontables
from app.modules.core.ciudades.controller_ciudades import router as ciudad
from app.modules.core.menus.controller_menu import router as menus
from app.modules.core.favoritos.controller_favorito import router as favoritos
from app.modules.core.informes.controller_informe import router as informes
from app.modules.core.usuarios.controller_usuario import router as usuarios
from app.modules.core.roles.controller_rol import router as roles
from app.modules.core.permisos.controller_permiso import router as permisos
from app.modules.impuestos.impuesto.controller_impuesto import router as impuestos
from app.modules.compras.documentos.controller_documentos import router as tipodoc
from app.modules.compras.personas.controller_personas import router as persona
from app.modules.compras.proveedores.controller_proveedor import router as provedor
from app.modules.compras.compradirecta.controller_compras import router as compra
from app.modules.compras.monitorcompras.controller_monitor import router as monitorcompras
from app.modules.compras.ajustecostos.controller_ajustecosto import router as ajusteCostos
from app.modules.compras.motivosdevolucion.controller_motivodevolucion import router as motivosdevolucion
from app.modules.compras.devolucioncompras.controller_devolucion import router as devolucioncompras
from app.modules.compras.confcompras.controller_confcompras import router as confcompras
from app.modules.compras.categoriasxutilidad.controller_categoriaxutilidad import router as categoriasxutilidad
from app.modules.comercial.clientes.controller_cliente import router as cliente
from app.modules.comercial.ventas.controller_ventas import router as ventas
from app.modules.comercial.mediopago.controller_medio import router as mediopagos
from app.modules.comercial.cajas.controller_cajas import router as cajas
from app.modules.comercial.listaprecio.controller_listaprecio import router as listaprecio
from app.modules.comercial.ajusteprecio.controller_ajusteprecio import router as ajusteprecio
from app.modules.comercial.cargaprecios.controller_cargaprecios import router as cargaprecios
from app.modules.comercial.turnos.controller_turno import router as turno
from app.modules.comercial.cierreturno.controller_cierreturno import router as cierreturno
from app.modules.comercial.movimientocaja.controller_movcaja import router as movimientocaja
from app.modules.comercial.documentos.controller_docum import router as documventas
from app.modules.comercial.resoluciones.controller_resolucion import router as resoluciones
from app.core.Facturaelectronica.controller_facturacionelectronica import router as facturacionelectronica
from app.core.Facturaelectronica.controller_monitorfe import router as monitorfe
from app.core.correo.controller_correo import router as correoempresa, router_plataforma as correoplataforma
from app.modules.comercial.monitoroperaciones.controller_monitor import router as monitoroperaciones
from app.modules.tesoreria.conceptos.controller_conceptos import router as conceptos
from app.modules.tesoreria.catalogos.bancos.controller_banco import router as bancos
from app.modules.tesoreria.monitor.controller_monitor import router as monitortesoreria
# Prestamos: modulo independiente (ver migracion 32c2b1031f55), no cuelga de Tesoreria
from app.modules.prestamos.catalogos.periodicidad.controller_periodicidad import router as periodicidad
from app.modules.prestamos.catalogos.formulaprestamo.controller_formulaprestamo import router as formulaprestamo
from app.modules.prestamos.catalogos.moneda.controller_moneda import router as moneda
from app.modules.prestamos.confprestamo.controller_confprestamo import router as confprestamo
from app.modules.prestamos.contratos.controller_prestamo import router as prestamos
from app.modules.prestamos.monitor.controller_monitor import router as monitorprestamos
from app.modules.comercial.confcomercial.controller_confcomercial import router as confcomercial
from app.modules.comercial.confimpresion.controller_confimpresion import router as confimpresion
from app.modules.core.dian.controller_dian import router as dian
from app.modules.comercial.devolucionventas.controller_devolucionventa import router as devolucionventas
from app.modules.comercial.motivosdevolucionventa.controller_motivodevolucionventa import router as motivosdevolucionventa
from app.core.numeradores.controller_numerador import router as numeradores
from app.core.Services.ServiceInicializacion.controller_serviciosIni import router as serviciosini
from app.core.auth.controller_auth import router as inicioSesion
from fastapi.middleware.cors import CORSMiddleware
 
@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Modo embebido del worker de facturacion electronica (FE_WORKER_EMBEBIDO=1): SOLO para desarrollar sin un
    segundo terminal. En el VPS el worker es un servicio aparte (python -m app.core.Facturaelectronica.worker)."""
    detener = None
    if os.getenv("FE_WORKER_EMBEBIDO") == "1":
        from app.core.Facturaelectronica import worker
        _hilo, detener = worker.iniciar_en_hilo()
    yield
    if detener is not None:
        detener.set()


# ENTORNO=produccion en el servidor; cualquier otro valor (o ninguno) es desarrollo
EN_PRODUCCION = os.getenv("ENTORNO", "desarrollo").strip().lower() == "produccion"

app = FastAPI(title="Mi ERP API", description=DESCRIPCION_API, swagger_ui_parameters=SWAGGER_UI_PARAMETERS, lifespan=lifespan,
              # En produccion la documentacion automatica no se publica
              docs_url=None if EN_PRODUCCION else "/docs",
              redoc_url=None if EN_PRODUCCION else "/redoc",
              openapi_url=None if EN_PRODUCCION else "/openapi.json")

# Origenes (direcciones de las pantallas) que pueden llamar a la API:
# - CORS_ORIGINS: lista separada por comas, p. ej. https://app.nekoor.com. Es lo unico que se
#   acepta en produccion.
# - Solo en desarrollo, ademas: localhost o cualquier IP de red privada (192.168.x.x / 10.x.x.x /
#   172.16-31.x.x) en el puerto 4200 - permite acceder desde otro PC de la misma red local sin
#   hardcodear una IP que cambia con el DHCP.
_ORIGEN_DESARROLLO = r"http://(localhost|192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}):4200"


def _patron_origenes() -> str:
    permitidos = [re.escape(o.strip().rstrip("/")) for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
    if not EN_PRODUCCION:
        permitidos.append(_ORIGEN_DESARROLLO)
    if not permitidos:
        raise RuntimeError("En produccion falta la variable de entorno CORS_ORIGINS (ver .env.example)")
    return "^(" + "|".join(permitidos) + ")$"


ORIGIN_PATTERN = _patron_origenes()
# exeptiones del sistema
add_exception_handlers(app, allowed_origin_pattern=ORIGIN_PATTERN)

# Swagger por modulo: /docs/stock, /docs/compras, ... (ver app/docs_modulos.py)
if not EN_PRODUCCION:
    add_docs_por_modulo(app)

# Registrar los módulos (Como si fueran Controllers en Spring)
#app.include_router(stock_router)
#app.include_router(compras_router)

@app.get("/")
def health_check():
    return {"status": "ok"}

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=ORIGIN_PATTERN,
    allow_credentials=True,
    allow_methods=["*"], # Permite GET, POST, PUT, DELETE, etc.
    allow_headers=["*"], # Permite todos los headers
)

app.include_router(pais_router)
app.include_router(bodegas)
app.include_router(sucursales)
app.include_router(categorias)
app.include_router(empresas)
app.include_router(correoempresa)
app.include_router(correoplataforma)
app.include_router(negocios)
app.include_router(articulos)
app.include_router(unidades)
app.include_router(costeo)
app.include_router(impuestos)
app.include_router(serviciosini)
app.include_router(motivos)
app.include_router(estados)
app.include_router(ajustestock)
app.include_router(tipodoc)
app.include_router(persona)
app.include_router(ciudad)
app.include_router(provedor)
app.include_router(compra)
app.include_router(traslado)
app.include_router(cargastock)
app.include_router(confstock)
app.include_router(inventariofisico)
app.include_router(cargaresultado)
app.include_router(monitorcompras)
app.include_router(tiposervicio)
app.include_router(monitorstock)
app.include_router(ajusteCostos)
app.include_router(motivosdevolucion)
app.include_router(devolucioncompras)
app.include_router(cliente)
app.include_router(ventas)
app.include_router(mediopagos)
app.include_router(cajas)
app.include_router(listaprecio)
app.include_router(ajusteprecio)
app.include_router(cargaprecios)
app.include_router(turno)
app.include_router(cierreturno)
app.include_router(movimientocaja)
app.include_router(documventas)
app.include_router(resoluciones)
app.include_router(facturacionelectronica)
app.include_router(monitorfe)
app.include_router(monitoroperaciones)
app.include_router(conceptos)
app.include_router(bancos)
app.include_router(monitortesoreria)
app.include_router(periodicidad)
app.include_router(formulaprestamo)
app.include_router(confprestamo)
app.include_router(moneda)
app.include_router(prestamos)
app.include_router(monitorprestamos)
app.include_router(confcomercial)
app.include_router(confimpresion)
app.include_router(dian)
app.include_router(confcompras)
app.include_router(categoriasxutilidad)
app.include_router(devolucionventas)
app.include_router(motivosdevolucionventa)
app.include_router(numeradores)
app.include_router(confcontable)
app.include_router(auxiliarescontables)
app.include_router(rubroscontables)
app.include_router(cuentascontables)
app.include_router(centroscosto)
app.include_router(tiposcomprobante)
app.include_router(gruposcontables)
app.include_router(comprobantescontables)
app.include_router(titularescontables)
app.include_router(menus)
app.include_router(favoritos)
app.include_router(informes)
app.include_router(usuarios)
app.include_router(roles)
app.include_router(permisos)
app.include_router(inicioSesion)