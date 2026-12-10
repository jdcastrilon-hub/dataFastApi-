"""Un max_length en un campo que solo se devuelve no valida nada: el dato ya esta
guardado. Si es menor que la columna, el endpoint responde 500 al leerlo (paso con
una categoria de 23 caracteres en un esquema que admitia 20)."""
import inspect
from typing import get_args

from annotated_types import MaxLen
from fastapi.routing import APIRoute
from pydantic import BaseModel

from app.main import app


def _modelos(tipo, vistos: set) -> set:
    if isinstance(tipo, type) and issubclass(tipo, BaseModel) and tipo not in vistos:
        vistos.add(tipo)
        tipo.model_rebuild()
        for campo in tipo.model_fields.values():
            _modelos(campo.annotation, vistos)
    for arg in get_args(tipo):
        _modelos(arg, vistos)
    return vistos


def _campos_con_limite(modelos: set) -> set:
    campos = set()
    for modelo in modelos:
        for nombre, campo in modelo.model_fields.items():
            if any(isinstance(m, MaxLen) for m in campo.metadata):
                clase = next((c for c in modelo.__mro__ if nombre in inspect.get_annotations(c)), modelo)
                campos.add(f"{clase.__module__}.{clase.__name__}.{nombre}")
    return campos


def test_los_campos_que_solo_salen_no_limitan_largo():
    entrada, salida = set(), set()
    for ruta in (r for r in app.routes if isinstance(r, APIRoute)):
        if ruta.response_model is not None:
            _modelos(ruta.response_model, salida)
        for parametro in ruta.dependant.body_params:
            _modelos(parametro.field_info.annotation, entrada)

    sobran = _campos_con_limite(salida) - _campos_con_limite(entrada)

    assert not sobran, "Quita max_length en estos campos de respuesta:\n" + "\n".join(sorted(sobran))
