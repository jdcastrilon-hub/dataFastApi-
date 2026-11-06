"""catalogos DIAN para factura electronica (fase 1)

Crea `m_dian_catalogo` (una sola tabla global, con varios *tipos* de valores:
UNIDAD_MEDIDA, MEDIO_PAGO, TIPO_DOCUMENTO, IMPUESTO, PAIS) y agrega `cod_dian`
(nullable) a los maestros que Factus necesita codificar: m_unidades,
m_mediopagos, m_tipoimpuesto, m_tipodocumentos y m_pais.

Cada maestro lleva ademas `tipo_dian`, una columna GENERADA constante que solo
existe para poder declarar una FK compuesta (tipo_dian, cod_dian) contra el
catalogo: asi un codigo de otro tipo (ej. un pais en una unidad) es rechazado por
la BD y el mensaje amigable sale de los handlers globales. `cod_dian` NULL no
dispara la FK (MATCH SIMPLE), por lo que las filas existentes no se rompen.

Los valores sembrados son los de las tablas de referencia oficiales de Factus
(developers.factus.com.co/tablas-de-referencia, consultadas 2026-10-27). Las
unidades son un subconjunto de uso comun (la tabla completa de Factus es mucho
mas larga); los paises se siembran completos. `m_mediopagos.cod_dian` NO se
rellena: lo elige el contador por empresa.

Tambien agrega `m_impuesto.es_excluido` (columna aparte, `es_exenta` se mantiene):
excluido = no causa IVA por ley (Factus `is_excluded: true`); exento = gravado con
tarifa 0%. Un impuesto excluido exige tasa 0 y no puede ser exento.

Spec: docs/tecnica/specs/comercial/facturacion-electronica.md

Revision ID: a7d3e5f1c209
Revises: 7c2bb5b5a86c
Create Date: 2026-10-27 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a7d3e5f1c209'
down_revision: Union[str, Sequence[str], None] = '7c2bb5b5a86c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# (tabla, tipo en m_dian_catalogo)
MAESTROS_CON_CODIGO_DIAN = [
    ("m_unidades", "UNIDAD_MEDIDA"),
    ("m_mediopagos", "MEDIO_PAGO"),
    ("m_tipoimpuesto", "IMPUESTO"),
    ("m_tipodocumentos", "TIPO_DOCUMENTO"),
    ("m_pais", "PAIS"),
]

UNIDADES = [
    ("94", "Unidad"), ("MLT", "Mililitro"), ("ONZ", "Onza"), ("KGM", "Kilogramo"),
    ("GRM", "Gramo"), ("LTR", "Litro"), ("MTR", "Metro"), ("BX", "Caja"),
    ("PA", "Paquete"), ("DZN", "Docena"), ("HUR", "Hora"), ("LBR", "Libra"),
    ("GLL", "Galón"), ("CMT", "Centímetro"), ("MTK", "Metro cuadrado"),
    ("MTQ", "Metro cúbico"), ("BO", "Botella"), ("DAY", "Día"), ("LUN", "Mes"),
    ("ANA", "Año"), ("MIN", "Minuto"), ("KWH", "Kilovatios hora"),
]

MEDIOS_PAGO = [
    ("10", "Efectivo"), ("42", "Consignación"), ("20", "Cheque"), ("47", "Transferencia"),
    ("71", "Bonos"), ("72", "Vales"), ("1", "Medio de pago no definido"),
    ("49", "Tarjeta Débito"), ("48", "Tarjeta Crédito"), ("ZZZ", "Otro"),
]

TIPOS_DOCUMENTO = [
    ("11", "Registro civil"), ("12", "Tarjeta de identidad"), ("13", "Cédula de ciudadanía"),
    ("21", "Tarjeta de extranjería"), ("22", "Cédula de extranjería"), ("31", "NIT"),
    ("41", "Pasaporte"), ("42", "Documento de identificación extranjero"), ("47", "PEP"),
    ("48", "PPT (Permiso Protección Temporal)"), ("50", "NIT otro país"), ("91", "NUIP"),
]

IMPUESTOS = [
    ("01", "Impuesto sobre las Ventas (IVA)"),
    ("04", "Impuesto Nacional al Consumo"),
    ("35", "Impuesto a los productos comestibles ultraprocesados industrialmente y/o con alto contenido de azúcares añadidos, sodio o grasas saturadas"),
]

# Codigos tal cual los publica Factus (incluye 'Gu' y 'UN', que no coinciden con ISO
# 3166-1 -GU y NU-: se dejan como Factus los acepta; verificar al probar en sandbox).
PAISES = [
    ("AF", "Afganistán"), ("AX", "Åland"), ("AL", "Albania"), ("DE", "Alemania"), ("AD", "Andorra"),
    ("AO", "Angola"), ("AI", "Anguila"), ("AQ", "Antártida"), ("AG", "Antigua Y Barbuda"),
    ("SA", "Arabia Saudita"), ("DZ", "Argelia"), ("AR", "Argentina"), ("AM", "Armenia"), ("AW", "Aruba"),
    ("AU", "Australia"), ("AT", "Austria"), ("AZ", "Azerbaiyán"), ("BS", "Bahamas"), ("BD", "Bangladés"),
    ("BB", "Barbados"), ("BH", "Baréin"), ("BE", "Bélgica"), ("BZ", "Belice"), ("BJ", "Benín"),
    ("BM", "Bermudas"), ("BY", "Bielorrusia"), ("BO", "Bolivia"), ("BQ", "Bonaire, San Eustaquio Y Saba"),
    ("BA", "Bosnia Y Herzegovina"), ("BW", "Botsuana"), ("BR", "Brasil"), ("BN", "Brunéi"),
    ("BG", "Bulgaria"), ("BF", "Burkina Faso"), ("BI", "Burundi"), ("BT", "Bután"), ("CV", "Cabo Verde"),
    ("KH", "Camboya"), ("CM", "Camerún"), ("CA", "Canadá"), ("QA", "Catar"), ("TD", "Chad"),
    ("CL", "Chile"), ("CN", "China"), ("CY", "Chipre"), ("CO", "Colombia"), ("KM", "Comoras"),
    ("KP", "Corea Del Norte"), ("KR", "Corea Del Sur"), ("CI", "Costa De Marfil"), ("CR", "Costa Rica"),
    ("HR", "Croacia"), ("CU", "Cuba"), ("CW", "Curazao"), ("DK", "Dinamarca"), ("DM", "Dominica"),
    ("EC", "Ecuador"), ("EG", "Egipto"), ("SV", "El Salvador"), ("AE", "Emiratos Árabes Unidos"),
    ("ER", "Eritrea"), ("SK", "Eslovaquia"), ("SI", "Eslovenia"), ("ES", "España"), ("US", "Estados Unidos"),
    ("EE", "Estonia"), ("ET", "Etiopía"), ("PH", "Filipinas"), ("FI", "Finlandia"), ("FJ", "Fiyi"),
    ("FR", "Francia"), ("GA", "Gabón"), ("GM", "Gambia"), ("GE", "Georgia"), ("GH", "Ghana"),
    ("GI", "Gibraltar"), ("GD", "Granada"), ("GR", "Grecia"), ("GL", "Groenlandia"), ("GP", "Guadalupe"),
    ("Gu", "Guam"), ("GT", "Guatemala"), ("GF", "Guayana Francesa"), ("GG", "Guernsey"), ("GN", "Guinea"),
    ("GW", "Guinea-Bisáu"), ("GQ", "Guinea Ecuatorial"), ("GY", "Guyana"), ("HT", "Haití"),
    ("HN", "Honduras"), ("HK", "Hong Kong"), ("HU", "Hungría"), ("IN", "India"), ("ID", "Indonesia"),
    ("IQ", "Irak"), ("IR", "Irán"), ("IE", "Irlanda"), ("BV", "Isla Bouvet"), ("IM", "Isla De Man"),
    ("CX", "Isla De Navidad"), ("IS", "Islandia"), ("KY", "Islas Caimán"), ("CC", "Islas Cocos"),
    ("CK", "Islas Cook"), ("FO", "Islas Feroe"), ("GS", "Islas Georgias Del Sur Y Sandwich Del Sur"),
    ("HM", "Islas Heard Y Mcdonald"), ("FK", "Islas Malvinas"), ("MP", "Islas Marianas Del Norte"),
    ("MH", "Islas Marshall"), ("PN", "Islas Pitcairn"), ("SB", "Islas Salomón"),
    ("TC", "Islas Turcas Y Caicos"), ("UM", "Islas Ultramarinas De Estados Unidos"),
    ("VG", "Islas Vírgenes Británicas"), ("VI", "Islas Vírgenes De Los Estados Unidos"), ("IL", "Israel"),
    ("IT", "Italia"), ("JM", "Jamaica"), ("JP", "Japón"), ("JE", "Jersey"), ("JO", "Jordania"),
    ("KZ", "Kazajistán"), ("KE", "Kenia"), ("KG", "Kirguistán"), ("KI", "Kiribati"), ("KW", "Kuwait"),
    ("LA", "Laos"), ("LS", "Lesoto"), ("LV", "Letonia"), ("LB", "Líbano"), ("LR", "Liberia"),
    ("LY", "Libia"), ("LI", "Liechtenstein"), ("LT", "Lituania"), ("LU", "Luxemburgo"), ("MO", "Macao"),
    ("MK", "Macedonia"), ("MG", "Madagascar"), ("MY", "Malasia"), ("MW", "Malaui"), ("MV", "Maldivas"),
    ("ML", "Malí"), ("MT", "Malta"), ("MA", "Marruecos"), ("MQ", "Martinica"), ("MU", "Mauricio"),
    ("MR", "Mauritania"), ("YT", "Mayotte"), ("MX", "México"), ("FM", "Micronesia"), ("MD", "Moldavia"),
    ("MC", "Mónaco"), ("MN", "Mongolia"), ("ME", "Montenegro"), ("MS", "Montserrat"), ("MZ", "Mozambique"),
    ("MM", "Myanmar"), ("NA", "Namibia"), ("NR", "Nauru"), ("NP", "Nepal"), ("NI", "Nicaragua"),
    ("NE", "Níger"), ("NG", "Nigeria"), ("UN", "Niue"), ("NF", "Norfolk"), ("NO", "Noruega"),
    ("NC", "Nueva Caledonia"), ("NZ", "Nueva Zelanda"), ("OM", "Omán"), ("NL", "Países Bajos"),
    ("PK", "Pakistán"), ("PW", "Palaos"), ("PS", "Palestina"), ("PA", "Panamá"), ("PG", "Papúa Nueva Guinea"),
    ("PY", "Paraguay"), ("PE", "Perú"), ("PF", "Polinesia Francesa"), ("PL", "Polonia"), ("PT", "Portugal"),
    ("PR", "Puerto Rico"), ("GB", "Reino Unido"), ("EH", "República Árabe Saharaui Democrática"),
    ("CF", "República Centroafricana"), ("CZ", "República Checa"), ("CG", "República Del Congo"),
    ("CD", "República Democrática Del Congo"), ("DO", "República Dominicana"), ("RE", "Reunión"),
    ("RW", "Ruanda"), ("RO", "Rumania"), ("RU", "Rusia"), ("WS", "Samoa"), ("AS", "Samoa Americana"),
    ("BL", "San Bartolomé"), ("KN", "San Cristóbal Y Nieves"), ("SM", "San Marino"), ("MF", "San Martín"),
    ("PM", "San Pedro Y Miquelón"), ("VC", "San Vicente Y Las Granadinas"),
    ("SH", "Santa Elena, Ascensión Y Tristán De Acuña"), ("LC", "Santa Lucía"),
    ("ST", "Santo Tomé Y Príncipe"), ("SN", "Senegal"), ("RS", "Serbia"), ("SC", "Seychelles"),
    ("SL", "Sierra Leona"), ("SG", "Singapur"), ("SX", "Sint Maarten"), ("SY", "Siria"), ("SO", "Somalia"),
    ("LK", "Sri Lanka"), ("SZ", "Suazilandia"), ("ZA", "Sudáfrica"), ("SD", "Sudán"), ("SS", "Sudán Del Sur"),
    ("SE", "Suecia"), ("CH", "Suiza"), ("SR", "Surinam"), ("SJ", "Svalbard Y Jan Mayen"), ("TH", "Tailandia"),
    ("TW", "Taiwán (República De China)"), ("TZ", "Tanzania"), ("TJ", "Tayikistán"),
    ("OI", "Territorio Británico Del Océano Índico"), ("TF", "Tierras Australes Y Antárticas Francesas"),
    ("TL", "Timor Oriental"), ("TG", "Togo"), ("TK", "Tokelau"), ("TO", "Tonga"), ("TT", "Trinidad Y Tobago"),
    ("TN", "Túnez"), ("TM", "Turkmenistán"), ("TR", "Turquía"), ("TV", "Tuvalu"), ("UA", "Ucrania"),
    ("UG", "Uganda"), ("UY", "Uruguay"), ("UZ", "Uzbekistán"), ("VU", "Vanuatu"),
    ("VA", "Vaticano, Ciudad Del"), ("VE", "Venezuela"), ("VN", "Vietnam"), ("WF", "Wallis Y Futuna"),
    ("YE", "Yemen"), ("DJ", "Yibuti"), ("ZM", "Zambia"), ("ZW", "Zimbabue"),
]

# Tipos de documento nuevos en m_tipodocumentos (ademas de CC y NIT, que ya existen):
# (cod_tipodoc interno, nombre, cod_dian)
TIPODOC_NUEVOS = [
    ("RC", "Registro civil", "11"),
    ("TI", "Tarjeta de identidad", "12"),
    ("TE", "Tarjeta de extranjería", "21"),
    ("CE", "Cédula de extranjería", "22"),
    ("PAS", "Pasaporte", "41"),
    ("DIE", "Documento de identificación extranjero", "42"),
    ("PEP", "PEP", "47"),
    ("PPT", "PPT (Permiso Protección Temporal)", "48"),
    ("NITE", "NIT otro país", "50"),
    ("NUIP", "NUIP", "91"),
]


def _sembrar(tipo: str, filas: list[tuple[str, str]]) -> None:
    op.get_bind().execute(
        sa.text("INSERT INTO public.m_dian_catalogo (tipo, codigo, nombre) VALUES (:tipo, :codigo, :nombre)"),
        [{"tipo": tipo, "codigo": codigo, "nombre": nombre} for codigo, nombre in filas],
    )


def upgrade() -> None:
    op.execute("""
        CREATE TABLE public.m_dian_catalogo (
            tipo    VARCHAR(20)  NOT NULL,
            codigo  VARCHAR(10)  NOT NULL,
            nombre  VARCHAR(200) NOT NULL,
            activo  BOOLEAN      NOT NULL DEFAULT true,
            PRIMARY KEY (tipo, codigo)
        );
    """)

    _sembrar("UNIDAD_MEDIDA", UNIDADES)
    _sembrar("MEDIO_PAGO", MEDIOS_PAGO)
    _sembrar("TIPO_DOCUMENTO", TIPOS_DOCUMENTO)
    _sembrar("IMPUESTO", IMPUESTOS)
    _sembrar("PAIS", PAISES)

    for tabla, tipo in MAESTROS_CON_CODIGO_DIAN:
        op.execute(f"""
            ALTER TABLE public.{tabla}
                ADD COLUMN cod_dian  VARCHAR(10),
                ADD COLUMN tipo_dian VARCHAR(20) GENERATED ALWAYS AS ('{tipo}'::varchar) STORED,
                ADD CONSTRAINT fk_{tabla}_dian
                    FOREIGN KEY (tipo_dian, cod_dian) REFERENCES public.m_dian_catalogo (tipo, codigo);
        """)

    # --- Datos de partida (solo los casos inequivocos; m_mediopagos queda sin codigo) ---
    op.execute("""
        UPDATE public.m_unidades SET cod_dian = CASE
            WHEN lower(cod_unidad) IN ('uni', 'und') THEN '94'
            WHEN lower(cod_unidad) = 'ml' THEN 'MLT'
            WHEN lower(cod_unidad) = 'oz' THEN 'ONZ'
        END
        WHERE lower(cod_unidad) IN ('uni', 'und', 'ml', 'oz');
    """)
    op.execute("UPDATE public.m_tipoimpuesto SET cod_dian = '01' WHERE upper(tipoimpu) = 'IVA';")
    op.execute("UPDATE public.m_pais SET cod_dian = 'CO' WHERE cod_pais = '170';")

    # Tipos de documento: CC y NIT ya existen (la fila NIT tenia el nombre de la cedula).
    op.execute("UPDATE public.m_tipodocumentos SET cod_dian = '13' WHERE upper(cod_tipodoc) = 'CC';")
    op.execute("""
        UPDATE public.m_tipodocumentos
        SET cod_dian = '31', nom_tipodoc = 'NIT', fecha_mod = now()
        WHERE upper(cod_tipodoc) = 'NIT';
    """)
    op.get_bind().execute(
        sa.text("""
            INSERT INTO public.m_tipodocumentos (cod_tipodoc, nom_tipodoc, fecha_mod, cod_dian)
            SELECT :cod, :nombre, now(), :dian
            WHERE NOT EXISTS (SELECT 1 FROM public.m_tipodocumentos WHERE upper(cod_tipodoc) = :cod)
        """),
        [{"cod": cod, "nombre": nombre, "dian": dian} for cod, nombre, dian in TIPODOC_NUEVOS],
    )

    # --- Exento vs excluido ---
    op.execute("ALTER TABLE public.m_impuesto ADD COLUMN es_excluido BOOLEAN NOT NULL DEFAULT false;")
    op.execute("""
        ALTER TABLE public.m_impuesto
            ADD CONSTRAINT ck_m_impuesto_excluido
            CHECK (NOT es_excluido OR (porc_tasa = 0 AND es_exenta <> 'S'));
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE public.m_impuesto DROP CONSTRAINT ck_m_impuesto_excluido;")
    op.execute("ALTER TABLE public.m_impuesto DROP COLUMN es_excluido;")

    # Las filas de tipo de documento que agrego esta migracion se eliminan solo si
    # ninguna persona las usa (si alguna ya se uso, el DELETE falla y se debe revisar).
    op.get_bind().execute(
        sa.text("DELETE FROM public.m_tipodocumentos WHERE upper(cod_tipodoc) = :cod AND cod_dian = :dian"),
        [{"cod": cod, "dian": dian} for cod, _nombre, dian in TIPODOC_NUEVOS],
    )

    for tabla, _tipo in reversed(MAESTROS_CON_CODIGO_DIAN):
        op.execute(f"""
            ALTER TABLE public.{tabla}
                DROP CONSTRAINT fk_{tabla}_dian,
                DROP COLUMN tipo_dian,
                DROP COLUMN cod_dian;
        """)

    op.execute("DROP TABLE public.m_dian_catalogo;")
