"""Catálogo de los 60 bancos del BCRA (corte agosto de 2026).
Los códigos de entidad se normalizan a tres dígitos; NO implican soporte para todos los formatos PDF.
Fuente: https://www.bcra.gob.ar/sistema-financiero-nomina-de-entidades/?bco=AAA00&tipo=1
"""
import re
import unicodedata

DATOS = [
  [
    "340",
    "BACS Banco de Crédito y Securitización",
    []
  ],
  [
    "017",
    "Banco BBVA Argentina",
    [
      "BBVA ARGENTINA",
      "BBVA"
    ]
  ],
  [
    "426",
    "Banco BICA",
    []
  ],
  [
    "331",
    "Banco Cetelem Argentina",
    []
  ],
  [
    "319",
    "Banco CMF",
    []
  ],
  [
    "431",
    "Banco Coinag",
    []
  ],
  [
    "389",
    "Banco Columbia",
    []
  ],
  [
    "299",
    "Banco Comafi",
    []
  ],
  [
    "191",
    "Banco Credicoop",
    []
  ],
  [
    "432",
    "Banco de Comercio",
    []
  ],
  [
    "094",
    "Banco de Corrientes",
    [
      "MASBANCO",
      "MAS BANCO"
    ]
  ],
  [
    "315",
    "Banco de Formosa",
    []
  ],
  [
    "007",
    "Banco de Galicia y Buenos Aires",
    [
      "BANCO GALICIA",
      "GALICIA"
    ]
  ],
  [
    "300",
    "Banco de Inversión y Comercio Exterior",
    [
      "BICE"
    ]
  ],
  [
    "029",
    "Banco de la Ciudad de Buenos Aires",
    [
      "BANCO CIUDAD"
    ]
  ],
  [
    "011",
    "Banco de la Nación Argentina",
    [
      "BANCO NACION"
    ]
  ],
  [
    "093",
    "Banco de La Pampa",
    []
  ],
  [
    "014",
    "Banco de la Provincia de Buenos Aires",
    [
      "BANCO PROVINCIA"
    ]
  ],
  [
    "020",
    "Banco de la Provincia de Córdoba",
    [
      "BANCOR"
    ]
  ],
  [
    "269",
    "Banco de la República Oriental del Uruguay",
    [
      "BROU"
    ]
  ],
  [
    "045",
    "Banco de San Juan",
    []
  ],
  [
    "086",
    "Banco de Santa Cruz",
    []
  ],
  [
    "321",
    "Banco de Santiago del Estero",
    []
  ],
  [
    "332",
    "Banco de Servicios Financieros Carrefour",
    []
  ],
  [
    "338",
    "Banco de Servicios y Transacciones",
    []
  ],
  [
    "198",
    "Banco de Valores",
    []
  ],
  [
    "083",
    "Banco del Chubut",
    []
  ],
  [
    "310",
    "Banco del Sol",
    []
  ],
  [
    "448",
    "Banco Dino",
    []
  ],
  [
    "044",
    "Banco Hipotecario",
    []
  ],
  [
    "322",
    "Banco Industrial",
    []
  ],
  [
    "305",
    "Banco Julio",
    []
  ],
  [
    "285",
    "Banco Macro",
    []
  ],
  [
    "254",
    "Banco Mariva",
    []
  ],
  [
    "341",
    "Banco Masventas",
    []
  ],
  [
    "281",
    "Banco Meridian",
    []
  ],
  [
    "065",
    "Banco Municipal de Rosario",
    []
  ],
  [
    "034",
    "Banco Patagonia",
    []
  ],
  [
    "301",
    "Banco Piano",
    []
  ],
  [
    "268",
    "Banco Provincia de Tierra del Fuego",
    []
  ],
  [
    "097",
    "Banco Provincia del Neuquén",
    []
  ],
  [
    "309",
    "Banco Rioja",
    []
  ],
  [
    "247",
    "Banco Roela",
    []
  ],
  [
    "277",
    "Banco Sáenz",
    []
  ],
  [
    "072",
    "Banco Santander Argentina",
    [
      "SANTANDER RIO",
      "SANTANDER ARGENTINA"
    ]
  ],
  [
    "435",
    "Banco Sucrédito Regional",
    []
  ],
  [
    "027",
    "Banco Supervielle",
    []
  ],
  [
    "312",
    "Banco Voii",
    []
  ],
  [
    "131",
    "Bank of China Limited Sucursal Buenos Aires",
    [
      "BANK OF CHINA"
    ]
  ],
  [
    "147",
    "Bibank",
    []
  ],
  [
    "266",
    "BNP Paribas",
    []
  ],
  [
    "143",
    "Brubank",
    []
  ],
  [
    "016",
    "Citibank",
    [
      "CITIBANK N A"
    ]
  ],
  [
    "015",
    "Industrial and Commercial Bank of China",
    [
      "ICBC"
    ]
  ],
  [
    "165",
    "JPMorgan Chase Bank",
    [
      "JP MORGAN CHASE"
    ]
  ],
  [
    "386",
    "Nuevo Banco de Entre Ríos",
    [
      "BANCO ENTRE RIOS"
    ]
  ],
  [
    "330",
    "Nuevo Banco de Santa Fe",
    [
      "BANCO SANTA FE"
    ]
  ],
  [
    "311",
    "Nuevo Banco del Chaco",
    []
  ],
  [
    "339",
    "RCI Banque",
    []
  ],
  [
    "384",
    "Ualá Bank",
    [
      "UALA BANK"
    ]
  ]
]


def normalizar(s):
    s = unicodedata.normalize("NFKD", str(s or "").upper())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9 ]", " ", s)).strip()


def catalogo_bancos():
    return sorted(({"codigo": c, "nombre": n, "alias": a} for c, n, a in DATOS),
                  key=lambda x: normalizar(x["nombre"]))


def detectar_banco(texto):
    """Identificación conservadora mediante cabecera y CBU *explícita*.
    No toma las CBU de contrapartes o líneas de operaciones.
    """
    lineas = str(texto or "").splitlines()[:35]
    cabecera = " " + normalizar(" ".join(lineas)) + " "
    por_codigo = {c: (c, n, alias) for c, n, alias in DATOS}
    cbu = None
    for linea in lineas:
        if re.search(r"\bCBU\b", linea, re.I) and not re.search(
            r"beneficiario|destinatario|contraparte", linea, re.I
        ):
            match = re.search(r"\bCBU\s*[:\-]?\s*((?:\d[ -]?){22})\b", linea, re.I)
            if match:
                cbu = re.sub(r"\D", "", match.group(1))
                break
    por_cbu = por_codigo.get(cbu[:3]) if cbu else None
    encontrados = []
    for c, nombre, alias in DATOS:
        variantes = [nombre, *alias]
        # La denominación completa suele incluir sufijos societarios en los extractos.
        for variante in variantes:
            nombre_norm = normalizar(variante)
            if len(nombre_norm) >= 7 and (" " + nombre_norm + " ") in cabecera:
                encontrados.append((c, nombre))
                break
    # Quitar duplicados sin alterar el orden.
    encontrados = list(dict.fromkeys(encontrados))
    if por_cbu and any(c != por_cbu[0] for c, _ in encontrados):
        return {"estado": "conflicto", "nombre": None, "codigo": None,
                "detalle": "CBU de cabecera y denominación bancaria no coinciden."}
    if por_cbu:
        return {"estado": "identificado", "nombre": por_cbu[1], "codigo": por_cbu[0],
                "detalle": "Coincidencia por CBU de cabecera; confirmar con el operador."}
    if len(encontrados) == 1:
        c, n = encontrados[0]
        return {"estado": "identificado", "nombre": n, "codigo": c,
                "detalle": "Coincidencia por denominación en cabecera; validar cuenta."}
    if len(encontrados) > 1:
        return {"estado": "ambiguo", "nombre": None, "codigo": None,
                "detalle": "Se encontraron varias entidades; requiere selección manual."}
    return {"estado": "no_identificado", "nombre": None, "codigo": None,
            "detalle": "El banco no se pudo identificar en el texto de cabecera."}
