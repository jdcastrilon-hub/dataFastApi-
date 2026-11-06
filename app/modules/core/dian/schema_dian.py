from pydantic import BaseModel, ConfigDict


# Fila del combo "Codigo DIAN" (los nombres de campo ya son camelCase).
class DianCatalogoCombo(BaseModel):
    tipo: str
    codigo: str
    nombre: str

    model_config = ConfigDict(from_attributes=True)
