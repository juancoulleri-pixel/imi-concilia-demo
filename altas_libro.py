"""Altas propuestas a libro banco a partir de débitos/créditos SOLO en extracto.

Nunca edita el XLSX original, ni ordena pagos, ni aprueba contabilidad.
El libro reconstruido para prueba incluye trazabilidad y saldos proyectados.
La autorización administrativa y el control de registros son obligatorios
para generar un libro aumentado. Los pendientes de evidencia se exportan
únicamente como propuestas, NO como asientos.
"""
from __future__ import annotations
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
import re

from core import fecha, money


class AltaLibroError(ValueError):
    pass


MAX_LIBRO_BYTES = 12 * 1024 * 1024
MAX_ALTAS = 60


def pendientes_del_banco(pares):
    """El estado actual, ya descontadas revisiones y grupos confirmados."""
    return {p["banco"].id: p["banco"]
            for p in pares if p["estado"] == "Pendiente banco"
            and p.get("banco") is not None}


ESTADO_ALTA_PENDIENTE = "Alta propuesta desde extracto (no aprobada)"


def marcar_altas_no_aprobadas(pares, metadatos_libro):
    """Desclasifica coincidencias que el propio borrador creó.

    Preserva todos los objetos y estados de core en los casos normales.
    Un libro aumentado construido desde el banco no es una segunda
    fuente independiente de conciliación.
    """
    ids={
        a.get("libro_id")
        for a in metadatos_libro.get("altas_sin_aprobacion", [])
        if a.get("libro_id")
    }
    if not ids:
        return pares
    salida=[]
    for p in pares:
        l=p.get("libro")
        if l and l.id in ids:
            q=dict(p)
            q["estado_automatico"]=p["estado"]
            q["estado"]=ESTADO_ALTA_PENDIENTE
            q["revision"]=True
            q["observacion"]=(
                "La correspondencia fue creada incorporando el movimiento "
                "bancario a un libro DE PRUEBA. Requiere registro autorizado "
                "independiente; NO está conciliado ni habilita cierre.")
            salida.append(q)
        else:
            salida.append(p)
    return salida


def asientos_similares(movimiento, movimientos_libro, tolerancia_dias=3):
    """Evita agregar al libro asientos que podrían existir ya (otra fecha)."""
    return [
        l for l in movimientos_libro
        if l.importe == movimiento.importe
        and abs((l.fecha-movimiento.fecha).days) <= tolerancia_dias
    ]


def sugerir_beneficiario(concepto):
    """Solo una sugerencia para editar, nunca identifica a una persona."""
    s=re.sub(r"^\s*TRF:\s*\d+\s*", "", str(concepto or ""),flags=re.I)
    return s.strip()[:120]


def validar_propuesta(movimiento, *, beneficiario, expediente, observaciones,
                      revisor, documentos_id, cuenta, respaldo_confirmado=False,
                      fecha_contable=None):
    if movimiento is None:
        raise AltaLibroError("El movimiento ya no figura solo en el extracto.")
    if not documentos_id or len(str(documentos_id)) < 32:
        raise AltaLibroError("Falta la huella del extracto y libro de origen.")
    if not cuenta or len(re.sub(r"\D","",str(cuenta))) < 8:
        raise AltaLibroError("La cuenta del libro no está identificada.")
    if not beneficiario or len(str(beneficiario).strip())<3:
        raise AltaLibroError("Indicá el beneficiario o concepto contable.")
    if not revisor or len(str(revisor).strip())<3:
        raise AltaLibroError("Identificá quién prepara la propuesta.")
    if not observaciones or len(str(observaciones).strip())<10:
        raise AltaLibroError("Explicá por qué se propone el asiento faltante.")
    if len(str(observaciones))>500 or len(str(beneficiario))>120:
        raise AltaLibroError("El texto de la propuesta es demasiado extenso.")
    expediente=str(expediente or "").strip()[:100]
    if expediente and len(expediente)<5:
        raise AltaLibroError("Número de expediente incompleto.")
    d=fecha(fecha_contable) if fecha_contable else movimiento.fecha
    if not d:
        raise AltaLibroError("Fecha de asiento contable inválida.")
    if (d.month,d.year) != (movimiento.fecha.month,movimiento.fecha.year):
        raise AltaLibroError("El asiento propuesto debe pertenecer al mes del extracto.")
    if abs((d-movimiento.fecha).days)>3:
        raise AltaLibroError("La fecha del asiento difiere más de tres días; "
                             "requiere un análisis separado.")
    if movimiento.importe == 0:
        raise AltaLibroError("No se registra un asiento de importe cero.")
    if respaldo_confirmado and not expediente:
        raise AltaLibroError(
            "Para incorporar al libro de trabajo, informá un expediente "
            "y confirmá que autoriza la operación.")
    tipo="Egreso" if movimiento.importe < 0 else "Ingreso"
    return {
        "id_banco":movimiento.id,
        "fecha_banco":movimiento.fecha.isoformat(),
        "fecha_contable":d.isoformat(),
        "importe":str(movimiento.importe),
        "tipo":tipo,
        "beneficiario":str(beneficiario).strip()[:120],
        "referencia_banco":str(movimiento.referencia or "")[:80],
        "concepto_banco":str(movimiento.concepto or "")[:180],
        "expediente":expediente,
        "observaciones":str(observaciones).strip(),
        "revisor_declarado":str(revisor).strip()[:100],
        "documentos_sha256":str(documentos_id),
        "cuenta_mascarada":"••••"+re.sub(r"\D","",str(cuenta))[-4:],
        "respaldo_confirmado":bool(respaldo_confirmado),
        "estado":("Propuesta con respaldo cotejado - NO aprobada"
                  if respaldo_confirmado else
                  "Propuesta pendiente de respaldo"),
    }


def registrar_propuesta(pares_actualizados, anteriores, nueva):
    candidatos=pendientes_del_banco(pares_actualizados)
    bid=nueva["id_banco"]
    if bid not in candidatos:
        raise AltaLibroError("El movimiento ya no está pendiente en el extracto.")
    m=candidatos[bid]
    if (nueva["fecha_banco"] != m.fecha.isoformat()
            or Decimal(nueva["importe"]) != m.importe):
        raise AltaLibroError("La propuesta no coincide con el movimiento de origen.")
    if len(anteriores)>MAX_ALTAS:
        raise AltaLibroError("Hay demasiadas propuestas en esta sesión.")
    salida={k:dict(v) for k,v in anteriores.items()}
    if bid in salida:
        anterior=salida[bid]
        if (anterior["fecha_banco"] != nueva["fecha_banco"]
                or Decimal(anterior["importe"]) != Decimal(nueva["importe"])):
            raise AltaLibroError("No se puede reutilizar el ID para otro movimiento.")
    salida[bid]=dict(nueva)
    return salida


def _celda(valor):
    """Datos de pandas a valores básicos serializables de Excel."""
    import pandas as pd
    if valor is None:
        return None
    if isinstance(valor, (date,datetime)):
        return valor.to_pydatetime() if hasattr(valor,"to_pydatetime") else valor
    if pd.isna(valor):
        return None
    if hasattr(valor,"item"):
        valor=valor.item()
    return valor


def _fuente(data):
    """Carga solo A:K de la primera hoja de la plantilla institucional."""
    import pandas as pd
    if not data or len(data)>MAX_LIBRO_BYTES:
        raise AltaLibroError("Libro ausente o mayor que 12 MB.")
    try:
        tabla=pd.read_excel(BytesIO(data),sheet_name=0,header=None,
                            nrows=1500,usecols="A:K")
    except Exception as exc:
        raise AltaLibroError("No pudo leerse la hoja del libro banco.") from exc
    rows=[[_celda(x) for x in fila]
          for fila in tabla.itertuples(index=False,name=None)]
    rows=[(fila+[None]*11)[:11] for fila in rows]
    if len(rows)<7 or str(rows[5][0]).strip().lower()!="fecha":
        raise AltaLibroError("Formato desconocido: falta cabecera Fecha en A6.")
    columnas=("Beneficiario","Debitos","Creditos","RETENCIONES","Saldo",
              "EXPEDIENTE")
    if any(x not in [str(c).strip() for c in rows[5]] for x in columnas):
        raise AltaLibroError("La estructura del libro es distinta a la institucional.")
    while len(rows)>6 and not any(x is not None for x in rows[-1]):
        rows.pop()
    return rows


def _suma_fila(row):
    d=money(row[3]); c=money(row[4]); r=money(row[5])
    return c-d-r


def _fecha_fila(row):
    return fecha(row[0])


def _alta_fila(a):
    d=date.fromisoformat(a["fecha_contable"])
    m=Decimal(a["importe"])
    marca = ("ALTA DE PRUEBA CON RESPALDO - NO APROBADA"
             if a["respaldo_confirmado"] else
             "ALTA DE PRUEBA SIN RESPALDO - NO APROBADA")
    return [d,"Transf.",a["beneficiario"],
            float(-m) if m<0 else None,float(m) if m>0 else None,
            None,None,a["expediente"],None,d,marca]


def _altas_tabla(altas):
    encabezado=["ID banco","Fecha extracto","Fecha contable",
                "Importe banco (ARS)","Beneficiario","Expediente",
                "Estado documental","Preparó","Observaciones",
                "Documento SHA256","Referencia banco"]
    return [encabezado]+[[
        a["id_banco"],a["fecha_banco"],a["fecha_contable"],
        float(Decimal(a["importe"])),a["beneficiario"],a["expediente"],
        a["estado"],a["revisor_declarado"],a["observaciones"],
        a["documentos_sha256"],a["referencia_banco"]]
        for a in altas]


def preparar_hojas_propuestas(altas):
    vals=list(altas)
    return {
        "Resumen":[
            ["IMI CONCILIA - PROPUESTAS DE ALTA / NO APROBADO",""],
            ["Propuestas por movimientos solo en extracto",len(vals)],
            ["Con respaldo cotejado",
             sum(a["respaldo_confirmado"] for a in vals)],
            ["Pendientes de respaldo",
             sum(not a["respaldo_confirmado"] for a in vals)],
            ["IMPORTANTE","Ninguna propuesta modifica el libro original ni "
             "acredita aprobación contable."]
        ],
        "Altas_propuestas":_altas_tabla(vals),
    }


def construir_libro_ensayo(data, altas, *, meta_l, documentos_id,
                          permitir_sin_respaldo=False):
    """Reconstruye libro de TRABAJO reimportable desde fuente inalterada.

    Limitación deliberada: NO copia estilos/fórmulas ni pestañas auxiliares;
    conserva A:K como valores auditables y recalcula saldos a partir de
    la primera alta. Se exporta fuente original en hoja de auditoría.
    Nunca reemplazar el libro institucional con este borrador.
    """
    entradas=list(altas)
    if not entradas:
        raise AltaLibroError("No hay altas propuestas.")
    if len(entradas)>MAX_ALTAS:
        raise AltaLibroError("Demasiadas altas para un libro de prueba.")
    sin_respaldo = [a for a in entradas if not (
        a.get("respaldo_confirmado") and a.get("expediente"))]
    if sin_respaldo and not permitir_sin_respaldo:
        raise AltaLibroError(
            "Hay propuestas sin expediente o cotejo documental. "
            "Solo pueden exportarse en un BORRADOR expresamente habilitado.")
    if any(not a.get("observaciones") or not a.get("revisor_declarado")
           for a in entradas):
        raise AltaLibroError(
            "Todas las propuestas requieren responsable y fundamento.")
    if any(not a.get("fecha_contable") or not a.get("importe")
           for a in entradas):
        raise AltaLibroError("La propuesta tiene fecha o importe incompleto.")
    if len({a["id_banco"] for a in entradas}) != len(entradas):
        raise AltaLibroError("Un movimiento del banco está seleccionado dos veces.")
    if any(a["documentos_sha256"] != documentos_id for a in entradas):
        raise AltaLibroError("La propuesta pertenece a otros documentos.")
    if not meta_l.get("saldo_coherente",False):
        raise AltaLibroError("El libro tiene saldos inconsistentes: corregí "
                              "primero una COPIA y cargala nuevamente.")
    if meta_l.get("asientos_fuera_periodo_intercalados"):
        raise AltaLibroError("El libro contiene fechas de otro mes intercaladas.")
    base=_fuente(data)
    originales=[list(x) for x in base]
    cabecera=base[:6]
    cuerpo=base[6:]
    # Conservar filas originales y orden relativo, introduciendo cada alta
    # después de los registros de su día y antes del siguiente día posterior.
    con_fuente=[(list(row),"Fuente",idx+7,None)
                for idx,row in enumerate(cuerpo)]
    insertadas=set()
    for a in sorted(entradas,key=lambda z:(z["fecha_contable"],z["id_banco"])):
        fa=date.fromisoformat(a["fecha_contable"])
        posicion=next((
            i for i,(r,_,_,_) in enumerate(con_fuente)
            if (_fecha_fila(r) and _fecha_fila(r)>fa)
        ),len(con_fuente))
        # No insertar después de filas sin fecha que puedan contener saldos
        # contables históricos; el algoritmo nunca les asigna fecha inventada.
        while posicion>0 and _fecha_fila(con_fuente[posicion-1][0]) is None:
            posicion-=1
        con_fuente.insert(posicion,(_alta_fila(a),"Propuesta",None,a["id_banco"]))
        insertadas.add(a["id_banco"])
    if insertadas!={a["id_banco"] for a in entradas}:
        raise AltaLibroError("Algunas altas no fueron incorporadas.")
    # Controles de secuencia y saldo (no se confía en fórmulas originales).
    saldo_previo=None
    hubo_alta=False
    auditoria=[[
        "Fila del libro nuevo","Origen","Fila origen XLSX","ID banco",
        "Fecha","Saldo original (ARS)","Saldo proyectado (ARS)",
        "Diferencia vs fuente por nuevo asiento (ARS)"]]
    resultado=[]
    for row,origen,fila_origen,bid in con_fuente:
        d=_fecha_fila(row)
        if origen=="Propuesta":
            hubo_alta=True
        saldo_original=(money(row[6]) if row[6] is not None else None)
        if not hubo_alta:
            saldo_propuesto=saldo_original
            if saldo_propuesto is not None:
                saldo_previo=saldo_propuesto
        elif d is not None:
            if saldo_previo is None:
                raise AltaLibroError("No hay saldo anterior para recalcular "
                                     "la secuencia del libro propuesto.")
            saldo_propuesto=saldo_previo+_suma_fila(row)
            saldo_previo=saldo_propuesto
            row[6]=float(saldo_propuesto)
        else:
            # Fila de fuente sin fecha: conservar el contenido literal sin
            # inventar una operación. Es advertida en el resumen.
            saldo_propuesto=saldo_original
        resultado.append(row)
        if hubo_alta:
            auditoria.append([
                len(resultado)+6,origen,fila_origen or "",bid or "",
                d.isoformat() if d else "",
                float(saldo_original) if saldo_original is not None else None,
                float(saldo_propuesto) if saldo_propuesto is not None else None,
                float(saldo_propuesto-saldo_original)
                    if saldo_original is not None and
                       saldo_propuesto is not None else None,
            ])
    if not resultado:
        raise AltaLibroError("El libro fuente no contiene movimientos.")
    # No usar este archivo para aprobación. Se mantiene cabecera compatible
    # con la importación de IMI Concilia para probar la nueva comparación.
    salida={"LIBRO BANCO":cabecera+resultado}
    salida["Altas_propuestas"]=_altas_tabla(entradas)
    salida["Auditoria_saldos"]=auditoria
    salida["Fuente_original_A_K"]=[["Fila original","A","B","C","D","E","F",
                                   "G","H","I","J","K"]]+[
        [idx+1]+r for idx,r in enumerate(originales)]
    salida["Advertencias"]=[
        ["LIBRO DE TRABAJO RECONSTRUIDO - NO APROBADO",""],
        ["Fuente original","Nunca se modifica el archivo cargado"],
        ["Fórmulas/estilos/otras hojas","NO conservados en esta copia experimental"],
        ["Saldos posteriores","Proyección aritmética desde la primera alta"],
        ["Cierre mensual","No habilitado por esta operación"],
        ["Incorporaciones",len(entradas)],
        ["Sin respaldo - NO CONCILIADAS",len(sin_respaldo)],
        ["Con respaldo declarado - NO APROBADAS",len(entradas)-len(sin_respaldo)],
        ["ADVERTENCIA","Las coincidencias inducidas por estas altas "
         "NO prueban una conciliación independiente."],
        ["Filas originales sin fecha",sum(
            not _fecha_fila(r) and any(v is not None for v in r[1:])
            for r in cuerpo)],
        ["Identificador de documentos",documentos_id],
    ]
    return salida
