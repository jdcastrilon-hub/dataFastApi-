from pydantic import BaseModel, ConfigDict, Field
from typing import List, Optional
from datetime import datetime

#Schema para leer la varaiable Logs
class LogEntry(BaseModel):
    operacion: str
    usuario_mod: str
    fecha_mod: str

# Esquema para paginacion
class CosteoBase(BaseModel):
    id : int
    tipo_costeo: str = Field(alias="tipoCosteo")
    nombre_costeo: str = Field(alias="nombreCosteo")    

    model_config = ConfigDict(
        from_attributes=True,  
        populate_by_name=True   
    )