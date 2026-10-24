"""
Documentacion Swagger por modulo.

/docs sigue mostrando toda la API; ademas cada modulo tiene su propia pagina:
    /docs/stock, /docs/compras, ...      (Swagger UI solo con las rutas de ese modulo)
    /openapi/stock.json, ...             (el OpenAPI de ese modulo)

El modulo de una ruta se deduce de donde esta escrito su endpoint (app.modules.<area>),
no de su etiqueta: asi no depende de como se llamen las etiquetas. Las URLs de la API
no cambian. Nombres de modulo: ver docs V2, _Convenciones.md, seccion 8.
"""
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.openapi.utils import get_openapi
from fastapi.responses import HTMLResponse
from fastapi.routing import APIRoute

# slug -> titulo, en el orden en que se muestran los enlaces
MODULOS: Dict[str, str] = {
    "administrativo": "Administrativo",
    "stock": "Stock",
    "compras": "Compras",
    "operaciones": "Operaciones",
    "tesoreria": "Tesoreria",
    "prestamos": "Prestamos",
}

# carpeta de app/modules -> slug. "impuestos" no tiene modulo propio todavia: se
# agrupa con Administrativo (por confirmar).
AREA_A_MODULO: Dict[str, str] = {
    "core": "administrativo",
    "impuestos": "administrativo",
    "stock": "stock",
    "compras": "compras",
    "comercial": "operaciones",
    "tesoreria": "tesoreria",
    "prestamos": "prestamos",
}

# Cada pagina de Swagger: etiquetas y operaciones ordenadas, plegadas, con buscador.
SWAGGER_UI_PARAMETERS: Dict[str, Any] = {
    "docExpansion": "none",
    "filter": True,
    "tagsSorter": "alpha",
    "operationsSorter": "alpha",
}


def descripcion_enlaces(actual: Optional[str] = None) -> str:
    """Markdown con los enlaces entre modulos; se muestra bajo el titulo de Swagger."""
    enlaces = ["[Toda la API](/docs)" if actual else "**Toda la API**"]
    for slug, titulo in MODULOS.items():
        enlaces.append(f"**{titulo}**" if slug == actual else f"[{titulo}](/docs/{slug})")
    return "Documentación por módulo: " + " · ".join(enlaces)


DESCRIPCION_API = descripcion_enlaces(None)


def modulo_de_endpoint(endpoint: Any) -> Optional[str]:
    """Slug del modulo donde esta escrito el endpoint (None si no pertenece a ninguno)."""
    partes = getattr(endpoint, "__module__", "").split(".")
    if partes[:2] == ["app", "modules"] and len(partes) > 2:
        return AREA_A_MODULO.get(partes[2])
    if partes[:2] == ["app", "core"]:  # auth, numeradores, servicios de inicializacion
        return "administrativo"
    return None


def rutas_del_modulo(app: FastAPI, slug: str) -> List[APIRoute]:
    return [
        r for r in app.routes
        if isinstance(r, APIRoute) and r.include_in_schema and modulo_de_endpoint(r.endpoint) == slug
    ]


def openapi_del_modulo(app: FastAPI, slug: str) -> Dict[str, Any]:
    spec = get_openapi(
        title=f"{app.title} — {MODULOS[slug]}",
        version=app.version,
        openapi_version=app.openapi_version,
        description=descripcion_enlaces(slug),
        routes=rutas_del_modulo(app, slug),
    )
    # tokenUrl es relativo ("core/usuarios/login"): Swagger UI lo resuelve contra la URL
    # del OpenAPI, y /openapi/<slug>.json lo mandaria a /openapi/core/...; se fija absoluto.
    esquema = spec.get("components", {}).get("securitySchemes", {}).get("OAuth2PasswordBearer", {})
    password = esquema.get("flows", {}).get("password")
    if password and not password["tokenUrl"].startswith("/"):
        password["tokenUrl"] = "/" + password["tokenUrl"]
    return spec


def add_docs_por_modulo(app: FastAPI) -> None:
    cache: Dict[str, Dict[str, Any]] = {}

    def validar(slug: str) -> None:
        if slug not in MODULOS:
            raise HTTPException(status_code=404, detail="Módulo no encontrado")

    @app.get("/openapi/{slug}.json", include_in_schema=False)
    def openapi_modulo(slug: str) -> Dict[str, Any]:
        validar(slug)
        if slug not in cache:
            cache[slug] = openapi_del_modulo(app, slug)
        return cache[slug]

    @app.get("/docs/{slug}", include_in_schema=False)
    def docs_modulo(slug: str) -> HTMLResponse:
        validar(slug)
        return get_swagger_ui_html(
            openapi_url=f"/openapi/{slug}.json",
            title=f"{app.title} — {MODULOS[slug]}",
            oauth2_redirect_url=app.swagger_ui_oauth2_redirect_url,
            swagger_ui_parameters=SWAGGER_UI_PARAMETERS,
        )
