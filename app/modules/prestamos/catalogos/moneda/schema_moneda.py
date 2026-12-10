from pydantic import BaseModel, ConfigDict, Field


# Esquema para combos en la pagina Web (seleccion de moneda en el formulario
# de Prestamo - se autoselecciona y oculta si la empresa solo tiene 1 activa).
class MonedaCombo(BaseModel):
    id: int = Field(alias="id")
    codigo: str = Field(alias="codigo")
    nombre: str = Field(alias="nombre")

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )
