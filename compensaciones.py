"""Sugerencias de pares débito/crédito para explorar posibles reversos.

NO confirma devoluciones, no altera movimientos ni su estado de conciliación.
Referencias triviales (0, 00, 123, vacías) no se consideran evidencia.
"""
from __future__ import annotations
from collections import defaultdict
from decimal import Decimal
import re
import unicodedata


def referencia_confiable(value):
    """Referencia de transacción distintiva, no un contador ni marcador vacío."""
    s=unicodedata.normalize("NFKD",str(value or "").upper())
    s="".join(x for x in s if not unicodedata.combining(x))
    s=re.sub(r"[^A-Z0-9]","",s)
    if not 6 <= len(s) <= 60 or len(set(s))<3:
        return ""
    if s.isdigit() and (len(s)<8 or len(set(s))<4):
        return ""
    if s in {"SINREFERENCIA","NODISPONIBLE","PENDIENTE","TRANSFERENCIA"}:
        return ""
    return s


def detectar_compensaciones(movimientos,*,grupo=None,max_dias=3):
    """Encontrar candidatos únicos de reversión por signo, monto y fecha.

    Referencia igual y válida -> evidencia reforzada.
    Misma fecha y monto, sin referencia compartida -> indicio, sin confirmación.
    Si hay varios débitos/créditos posibles no se asignan arbitrariamente.
    """
    if grupo is not None:
        ids=set(grupo["ids_movimientos_banco"])
        movimientos=[x for x in movimientos if x.id in ids]
    movs=list(movimientos)
    debitos=[x for x in movs if x.importe < 0]
    creditos=[x for x in movs if x.importe > 0]
    candidatos=[]
    for credito in creditos:
        posibilidades=[]
        for debito in debitos:
            if -debito.importe != credito.importe:
                continue
            dist=abs((credito.fecha-debito.fecha).days)
            if dist>max_dias:
                continue
            a,b=referencia_confiable(debito.referencia),referencia_confiable(credito.referencia)
            igual=bool(a and b and a==b)
            contradice=bool(a and b and a!=b)
            # Identificadores significativos contradictorios descartan el par.
            if contradice:
                continue
            if igual or dist==0:
                posibilidades.append({
                    "debito_id":debito.id,"credito_id":credito.id,
                    "fecha_debito":debito.fecha.isoformat(),
                    "fecha_credito":credito.fecha.isoformat(),
                    "importe":str(credito.importe),
                    "nivel":"Referencia coincidente" if igual else "Solo fecha e importe",
                    "requiere_verificacion":True,
                    "dias_diferencia":dist,
                })
        candidatos.extend(posibilidades)
    vecinos_d=defaultdict(int)
    vecinos_c=defaultdict(int)
    for par in candidatos:
        vecinos_d[par["debito_id"]]+=1
        vecinos_c[par["credito_id"]]+=1
    salida=[]
    for par in candidatos:
        ambiguo=(vecinos_d[par["debito_id"]]>1 or
                 vecinos_c[par["credito_id"]]>1)
        p=dict(par,ambiguo=ambiguo)
        p["mensaje"]=(
            "Hay varias operaciones candidatas: no se puede escoger un par único."
            if ambiguo else
            "Referencia compartida. Verificar ejecución y motivo del crédito."
            if par["nivel"]=="Referencia coincidente" else
            "Solo coincide fecha e importe. No confirma una devolución."
        )
        salida.append(p)
    return sorted(salida,key=lambda p:(
        p["ambiguo"],p["credito_id"],p["debito_id"]))


def compensaciones_de_grupos(pares,grupos):
    """Sugerencias con el ID de asiento y el grupo al que pertenecen."""
    por_id={p["banco"].id:p["banco"] for p in pares
            if p.get("banco") is not None}
    salida=[]
    for g in grupos:
        bs=[por_id[i] for i in g["ids_movimientos_banco"] if i in por_id]
        for par in detectar_compensaciones(bs):
            salida.append({
                "asiento_libro":g["libro_id"],
                "fecha_grupo":g["fecha_banco"],
                "importe_grupo":g["importe_banco"],
                **par,
            })
    return salida


def hoja_compensaciones(propuestas):
    header=[
        "Asiento libro","Fecha grupo","Débito bancario","Crédito bancario",
        "Fecha débito","Fecha crédito","Importe reverso potencial (ARS)",
        "Evidencia","Ambigüedad","Requiere verificación","Observación"
    ]
    rows=[]
    for p in propuestas:
        rows.append([
            p["asiento_libro"],p["fecha_grupo"],
            p["debito_id"],p["credito_id"],
            p["fecha_debito"],p["fecha_credito"],
            float(Decimal(str(p["importe"]))),p["nivel"],
            "Sí" if p["ambiguo"] else "No",
            "Sí",p["mensaje"],
        ])
    return [header]+rows
