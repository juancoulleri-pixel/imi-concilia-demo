"""Adaptadores de lectura y sugerencias de agrupación para IMI Concilia.

No incluye información de instituciones o personas. No muta fuentes ni
aprueba reconciliaciones. Retenciones solo se registran como alertas.
"""
from __future__ import annotations
from collections import defaultdict
from decimal import Decimal
from io import BytesIO
import re
import unicodedata

from core import Movimiento, fecha, money, leer_pdf, leer_libro_xlsx, saldos_extracto

MAX_SIZE = 12 * 1024 * 1024
CENT = Decimal("0.01")
FILA_BANCO = re.compile(
    r"^\s*(\d{2}/\d{2}/\d{4})\s+\$\s*(-?[\d.]+,\d{2})\s+"
    r"(\S+)\s+(.+?)\s+\$\s+([\d.]+,\d{2})\s*$"
)
CUENTA_BANCO = re.compile(r"\bCC\s*\$\s*(\d{10,})")
PERIODO_BANCO = re.compile(
    r"Fecha\s+Desde:\s*(\d{2}/\d{2}/\d{4})\s+"
    r"Fecha\s+Hasta:\s*(\d{2}/\d{2}/\d{4})", re.I)
CUENTA_LIBRO = re.compile(
    r"(?:CTA\s*C\s*T\s*E?\.?|CTA\.?|CUENTA)[^\d]{0,28}([\d\s/\-]{12,24})",
    re.I)


def _normalizar(valor):
    x = unicodedata.normalize("NFKD", str(valor or ""))
    x = "".join(c for c in x if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]", "", x)


def _vacio(x):
    import pandas as pd
    return x is None or bool(pd.isna(x)) or str(x).strip() == ""


def _importe(x):
    return Decimal(0) if _vacio(x) else money(x)


def leer_extracto_pdf(data):
    """Detecta el formato digital de movimientos y conserva la maqueta anterior."""
    import pdfplumber
    if not data or len(data) > MAX_SIZE:
        raise ValueError("Extracto PDF vacío o superior al límite de 12 MB.")
    with pdfplumber.open(BytesIO(data)) as pdf:
        if not 1 <= len(pdf.pages) <= 30:
            raise ValueError("El extracto admite entre 1 y 30 páginas.")
        texto = "\n".join(page.extract_text() or "" for page in pdf.pages)
    tipo_real = (
        ("últimos movimientos" in texto.lower() or
         "ultimos movimientos" in texto.lower()) and
        ("N° de Comprobante" in texto or "Nº de Comprobante" in texto) and
        "Saldo" in texto
    )
    if not tipo_real:
        return leer_pdf(data)
    items = []
    for linea in texto.splitlines():
        m = FILA_BANCO.match(linea)
        if not m:
            continue
        dt, monto, ref, concepto, saldo = m.groups()
        d = fecha(dt)
        if d:
            items.append(Movimiento(f"B{len(items)+1:03}", d, money(monto),
                                    concepto.strip(), money(saldo), ref))
    if not items:
        raise ValueError("No se reconocieron movimientos del extracto digital. "
                         "Requiere otro adaptador o un OCR verificado.")
    if len(items) > 1:
        errors_direct = len(saldos_extracto(items)[2])
        errors_reverse = len(saldos_extracto(list(reversed(items)))[2])
        if errors_reverse < errors_direct:
            items.reverse()
    items = [Movimiento(f"B{i:03}", x.fecha, x.importe, x.concepto,
                        x.saldo, x.referencia) for i, x in enumerate(items, 1)]
    inicio, final, errores = saldos_extracto(items)
    cuenta = CUENTA_BANCO.search(texto)
    periodo = PERIODO_BANCO.search(texto)
    advertencias = []
    if errores:
        advertencias.append(f"Cadena bancaria inconsistente en {len(errores)} movimientos.")
    if not cuenta:
        advertencias.append("No se identificó una cuenta bancaria verificable.")
    if periodo and any(not (fecha(periodo.group(1)) <= x.fecha <=
                           fecha(periodo.group(2))) for x in items):
        advertencias.append("Hay movimientos fuera del período bancario.")
    return items, {
        "formato": "Extracto digital de movimientos bancarios",
        "cuenta": cuenta.group(1) if cuenta else None,
        "fecha_desde": fecha(periodo.group(1)) if periodo else None,
        "fecha_hasta": fecha(periodo.group(2)) if periodo else None,
        "saldo_inicial": inicio, "saldo_final": final,
        "advertencias": advertencias,
    }


def _es_libro_institucional(data):
    import pandas as pd
    cab = pd.read_excel(BytesIO(data), sheet_name=0, header=None,
                        skiprows=5, nrows=1, usecols="A:K")
    if cab.empty:
        return False
    cols = {_normalizar(c) for c in cab.iloc[0].tolist()}
    return {"fecha", "beneficiario", "debitos", "creditos",
            "retenciones", "saldo"}.issubset(cols)


def leer_libro_auto(data, *, periodo=None):
    """Compatible con las once columnas de v3 y con la hoja institucional."""
    if not data or len(data) > MAX_SIZE:
        raise ValueError("Libro banco vacío o superior al límite de 12 MB.")
    if not _es_libro_institucional(data):
        return leer_libro_xlsx(data)
    if periodo is None:
        raise ValueError("El libro institucional requiere un período de extracto.")
    return leer_libro_institucional(data, periodo)


def leer_libro_institucional(data, periodo):
    """Extrae débitos/créditos del mes. Conserva retenciones como alertas."""
    import pandas as pd
    if not isinstance(periodo, tuple) or len(periodo) != 2:
        raise ValueError("Período inválido (año, mes).")
    anio, mes = map(int, periodo)
    intro = pd.read_excel(BytesIO(data), sheet_name=0, header=None,
                          nrows=5, usecols="A")
    encabezado = " ".join(str(v) for v in intro.iloc[:, 0]
                          if not _vacio(v))
    cuenta_m = CUENTA_LIBRO.search(encabezado)
    if not cuenta_m:
        raise ValueError("No se pudo identificar la cuenta del libro institucional.")
    cuenta = re.sub(r"\D", "", cuenta_m.group(1))
    df = pd.read_excel(BytesIO(data), sheet_name=0, header=5,
                       nrows=1500, usecols="A:K")
    cols = {_normalizar(col): col for col in df.columns}
    requeridas = {"fecha", "beneficiario", "debitos", "creditos",
                  "retenciones", "saldo"}
    if not requeridas.issubset(cols):
        raise ValueError("Faltan columnas de la hoja principal del libro.")
    registros, fallas, prev_saldo = [], [], None
    detalles_diferencias_saldo = []
    altas_de_prueba = []
    for idx, row in df.iterrows():
        deb, cred, ret = (_importe(row[cols[c]]) for c in
                          ("debitos", "creditos", "retenciones"))
        if not (deb or cred or ret):
            continue
        fila = idx + 7
        valor_fecha = row[cols["fecha"]]
        d = None if _vacio(valor_fecha) else fecha(valor_fecha)
        if not d:
            raise ValueError(f"Libro banco: fecha ausente o inválida en fila {fila}.")
        if min(deb, cred, ret) < 0 or (deb and cred):
            raise ValueError(f"Libro banco: débitos/créditos inválidos en fila {fila}.")
        sal = row[cols["saldo"]]
        if _vacio(sal):
            raise ValueError(f"Libro banco: falta saldo en fila {fila}.")
        saldo = money(sal)
        if prev_saldo is not None and abs(prev_saldo + cred - deb - ret - saldo) > CENT:
            fallas.append((fila, d))
            esperado = prev_saldo + cred - deb - ret
            detalles_diferencias_saldo.append({
                "fila": fila, "fecha": d.isoformat(),
                "saldo_previo": str(prev_saldo),
                "credito": str(cred), "debito": str(deb),
                "retencion": str(ret), "saldo_esperado": str(esperado),
                "saldo_informado": str(saldo),
                "diferencia": str(saldo - esperado),
            })
        prev_saldo = saldo
        concepto = row[cols["beneficiario"]]
        ref = row[cols["expediente"]] if "expediente" in cols else None
        # Marcador explícito en K: un asiento construido a partir del
        # propio extracto NO puede considerarse prueba independiente
        # de conciliación ni habilitar cierre del mes.
        tipo_comp = str(row.iloc[10] or "") if len(row) >= 11 else ""
        if "ALTA DE PRUEBA" in tipo_comp.upper():
            altas_de_prueba.append({
                "fila": fila, "fecha": d.isoformat(),
                "sin_respaldo": "SIN RESPALDO" in tipo_comp.upper(),
            })
        registros.append({
            "fila": fila, "fecha": d, "debito": deb, "credito": cred,
            "retencion": ret, "saldo": saldo,
            "concepto": "" if _vacio(concepto) else str(concepto)[:180],
            "referencia": "" if _vacio(ref) else str(ref)[:80],
        })
    target = (anio, mes)
    del_mes = [x for x in registros
               if (x["fecha"].year, x["fecha"].month) == target]
    if not del_mes:
        raise ValueError(f"No hay operaciones del período {mes:02}/{anio} en el libro.")
    movimientos = []
    altas_por_fila = {x["fila"]:x for x in altas_de_prueba}
    for r in del_mes:
        if r["debito"] or r["credito"]:
            libro_id = f"L{len(movimientos)+1:03}"
            movimientos.append(Movimiento(
                libro_id, r["fecha"],
                r["credito"] - r["debito"], r["concepto"],
                r["saldo"], r["referencia"]))
            if r["fila"] in altas_por_fila:
                altas_por_fila[r["fila"]]["libro_id"] = libro_id
    retenciones = [r for r in del_mes if r["retencion"]]
    primero = del_mes[0]
    saldo_inicial = (primero["saldo"] - primero["credito"] +
                     primero["debito"] + primero["retencion"])
    desfasadas = [r["fila"] for r in registros
                  if (r["fecha"].year, r["fecha"].month) != target and
                  del_mes[0]["fila"] <= r["fila"] <= del_mes[-1]["fila"]]
    # El libro contiene varios meses: no atribuir al período elegido
    # inconsistencias detectadas en otros meses del mismo Excel.
    fallas_mes = [fila for fila, d in fallas if (d.year, d.month) == target]
    fallas_otros = [fila for fila, d in fallas if (d.year, d.month) != target]
    avisos = []
    if desfasadas:
        avisos.append(f"{len(desfasadas)} asiento(s) de otro mes intercalados "
                      "en la secuencia: revisar fecha y retenciones.")
    if retenciones:
        avisos.append(f"{len(retenciones)} retención(es) no conciliadas "
                      "como transferencias bancarias.")
    if fallas_mes:
        avisos.append(f"{len(fallas_mes)} inconsistencia(s) de saldo "
                      f"en {mes:02d}/{anio}: revisar filas del libro original.")
    if fallas_otros:
        avisos.append(f"{len(fallas_otros)} inconsistencia(s) de saldo "
                      "fuera del período seleccionado; no se atribuyen a "
                      f"{mes:02d}/{anio}, pero requieren revisión por separado.")
    altas_mes = [
        x for x in altas_de_prueba
        if x["fecha"][:7] == f"{anio:04d}-{mes:02d}"
    ]
    if altas_mes:
        avisos.append(
            f"{len(altas_mes)} asiento(s) importado(s) desde un LIBRO "
            "DE PRUEBA GENERADO POR CONCILIA: NO constituyen "
            "conciliaciones independientes ni habilitan el cierre.")
    return movimientos, {
        "formato": "Libro Banco institucional IMI",
        "cuenta": cuenta,
        "altas_sin_aprobacion": altas_mes,
        "altas_sin_respaldo": sum(x["sin_respaldo"] for x in altas_mes),
        "saldo_inicial": saldo_inicial,
        "saldo_final": del_mes[-1]["saldo"],
        "saldo_coherente": not bool(fallas_mes),
        "errores_saldo": fallas_mes[:20],
        "errores_saldo_otros_periodos": fallas_otros[:20],
        "diagnostico_saldos": [
            x for x in detalles_diferencias_saldo
            if tuple(map(int, (x["fecha"][:4], x["fecha"][5:7]))) == target
        ][:30],
        "asientos_intercalados_detalle": [
            {
                "fila": r["fila"], "fecha": r["fecha"].isoformat(),
                "debito": str(r["debito"]), "credito": str(r["credito"]),
                "retencion": str(r["retencion"]),
                "fecha_contexto_previa": next(
                    (x["fecha"].isoformat() for x in reversed(registros)
                     if x["fila"] < r["fila"] and
                     (x["fecha"].year, x["fecha"].month) == target), None),
                "fecha_contexto_siguiente": next(
                    (x["fecha"].isoformat() for x in registros
                     if x["fila"] > r["fila"] and
                     (x["fecha"].year, x["fecha"].month) == target), None),
            }
            for r in registros
            if r["fila"] in desfasadas
        ][:30],
        "retenciones_detalle": [
            {"fila": r["fila"], "fecha": r["fecha"].isoformat(),
             "importe": str(r["retencion"])}
            for r in retenciones
        ][:300],
        "retenciones_cantidad": len(retenciones),
        "retenciones_total": sum((r["retencion"] for r in retenciones), Decimal(0)),
        "periodo": f"{mes:02d}/{anio}",
        "advertencias": avisos,
        "asientos_fuera_periodo_intercalados": desfasadas[:20],
    }


def sugerir_agrupaciones(pares, *, tolerancia_dias=3):
    """Proponer 1 asiento del libro contra N movimientos de un día.

    Incluye (a) grupos del mismo signo y (b) grupos con débitos y
    créditos cuyo NETO coincide con el asiento. Los segundos son
    hipótesis de compensación, NO devoluciones comprobadas.
    Se excluyen movimientos ya conciliados y no se alteran los pares.
    """
    bancos = [p["banco"] for p in pares
              if p["estado"] == "Pendiente banco" and p["banco"] is not None]
    libros = [p["libro"] for p in pares
              if p["estado"] == "Pendiente libro" and p["libro"] is not None]
    por_dia = defaultdict(list)
    por_signo = defaultdict(list)
    for b in bancos:
        signo = 1 if b.importe > 0 else -1
        por_dia[b.fecha].append(b)
        por_signo[(b.fecha, signo)].append(b)

    propuestas = []
    combinaciones = []
    for (dia, _signo), bs in por_signo.items():
        combinaciones.append((dia, bs, "Mismo signo"))
    for dia, bs in por_dia.items():
        if len(bs) >= 2 and any(b.importe > 0 for b in bs) and any(
                b.importe < 0 for b in bs):
            combinaciones.append((dia, bs, "Neto con créditos compensatorios"))

    for l in libros:
        for dia, bs, tipo in combinaciones:
            if len(bs) < 2 or abs((l.fecha - dia).days) > tolerancia_dias:
                continue
            total = sum((b.importe for b in bs), Decimal(0))
            if abs(total - l.importe) > CENT:
                continue
            debitos = sum((b.importe for b in bs if b.importe < 0), Decimal(0))
            creditos = sum((b.importe for b in bs if b.importe > 0), Decimal(0))
            propuestas.append({
                "libro_id": l.id,
                "fecha_libro": l.fecha.isoformat(),
                "fecha_banco": dia.isoformat(),
                "importe_libro": str(l.importe),
                "importe_banco": str(total),
                "tipo": tipo,
                "cantidad_movimientos_banco": len(bs),
                "cantidad_debitos": sum(b.importe < 0 for b in bs),
                "cantidad_creditos": sum(b.importe > 0 for b in bs),
                "total_debitos": str(debitos),
                "total_creditos": str(creditos),
                "ids_movimientos_banco": [b.id for b in bs],
                "diferencia": str(total - l.importe),
                "estado": "Sugerencia para revisión humana",
                "advertencia": (
                    "El crédito puede pertenecer a otra operación. "
                    "Verificar su origen, beneficiario y comprobantes."
                    if tipo == "Neto con créditos compensatorios" else ""
                ),
            })

    libro_cont, banco_cont = defaultdict(int), defaultdict(int)
    for r in propuestas:
        libro_cont[r["libro_id"]] += 1
        for bid in r["ids_movimientos_banco"]:
            banco_cont[bid] += 1
    for r in propuestas:
        r["conflicto"] = (
            libro_cont[r["libro_id"]] > 1 or
            any(banco_cont[i] > 1 for i in r["ids_movimientos_banco"]))
    return propuestas
