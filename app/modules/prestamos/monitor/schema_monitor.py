from datetime import date
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


# Modelo para cada tarjeta individual de KPI (mismo shape que kpitesoreria/
# kpicompras, duplicado a proposito - convencion ya establecida de no
# compartir entre monitores)
class KPICard(BaseModel):
    titulo: str
    valor: str
    icono: str
    color: str


class ContratoPrestamo(BaseModel):
    id_trans: int = Field(alias="idTrans")
    nro_docum: int = Field(alias="nroDocum")
    fec_desembolso: date = Field(alias="fecDesembolso")
    fec_fin: date = Field(alias="fecFin")
    id_cliente: int = Field(alias="idCliente")
    cod_tit: Optional[str] = Field(None, alias="codTit")
    nom_cliente: Optional[str] = Field(None, alias="nomCliente")
    capital: Decimal = Field(alias="capital")
    tasa_pct: Decimal = Field(alias="tasaPct")
    num_cuotas: int = Field(alias="numCuotas")
    valor_cuota: Decimal = Field(alias="valorCuota")
    saldo: Decimal = Field(alias="saldo")
    id_estado: str = Field(alias="idEstado")
    cobrador: Optional[str] = Field(None, alias="cobrador")

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True
    )


class MonitorContratos(BaseModel):
    totalElements: int
    totalPages: int
    number: int
    size: int
    kpis: List[KPICard]
    detalles: List[ContratoPrestamo]

    model_config = ConfigDict(from_attributes=True)
