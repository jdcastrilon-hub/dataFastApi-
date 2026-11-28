from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class TitularItem(BaseModel):
    """Una persona de la empresa que puede ser tercero de un asiento, con las marcas que dicen de que tipo es.
    Una persona puede ser cliente y proveedor a la vez."""
    id_persona: int = Field(alias="idPersona")
    cod_tit: Optional[str] = Field(None, alias="codTit")
    nombre_completo: Optional[str] = Field(None, alias="nombreCompleto")
    es_cliente: bool = Field(False, alias="esCliente")
    es_proveedor: bool = Field(False, alias="esProveedor")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class PaginatedTitularResponse(BaseModel):
    content: List[TitularItem]
    totalElements: int
    totalPages: int
    number: int
    size: int
