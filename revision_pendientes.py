"""Diagnóstico y revisión conservadora de operaciones no resueltas.

No altera core.conciliar ni empareja beneficiarios de pagos repetidos.
Dos vías:
- Desfase: pareja única del motor con importe idéntico y fecha distinta.
- Lote N:N: mismo día, mismo importe y misma cantidad en banco y libro.
  El lote se verifica por multiplicidad, NO asigna personas individualmente.
Todo registro de revisión es experimental y no equivale a aprobación.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
import re
import unicodedata
from hashlib import sha256
import json

ESTADOS = ("Pendiente", "Verificado por operador", "Rechazado")
ESTADO_LOTE = "Conciliado por bloque de importes (sin asignación individual)"
ESTADO_FECHA = "Conciliado con diferencia de fecha revisada"


class RevisionComplementariaError(ValueError):
    pass


def clave_caso(caso):
    payload = {
        "tipo": caso["tipo"],
        "bancos": sorted(caso["ids_banco"]),
        "libros": sorted(caso["ids_libro"]),
        "importe": str(caso["importe"]),
        "fechas_banco": list(caso["fechas_banco"]),
        "fechas_libro": list(caso["fechas_libro"]),
    }
    return sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()[:20]


def proponer_casos(pares, grupos=None):
    """Candidatos de la conciliación original, excluyendo grupos 1:N sugeridos.

    Solo propone lotes con las mismas fechas y las mismas multiplicidades;
    una suma global igual no convierte importes distintos en coincidencias.
    """
    reservados_b = set()
    reservados_l = set()
    for g in grupos or []:
        reservados_b.update(g["ids_movimientos_banco"])
        reservados_l.add(g["libro_id"])
    pendientes_b,pendientes_l = defaultdict(list),defaultdict(list)
    propuestas = []
    for p in pares:
        b,l=p.get("banco"),p.get("libro")
        if p["estado"]=="Revisar fecha" and b and l:
            propuestas.append({
                "tipo":"Desfase de fecha",
                "ids_banco":[b.id], "ids_libro":[l.id],
                "importe":str(b.importe),
                "cantidad_banco":1,"cantidad_libro":1,
                "fechas_banco":[b.fecha.isoformat()],
                "fechas_libro":[l.fecha.isoformat()],
                "dias_desfase":abs((b.fecha-l.fecha).days),
                "evidencia":"Coincidencia única de importe, con fecha distinta.",
                "asignacion_individual":True,
            })
        elif (p["estado"]=="Pendiente banco" and b
              and b.id not in reservados_b):
            pendientes_b[(b.fecha,b.importe)].append(b)
        elif (p["estado"]=="Pendiente libro" and l
              and l.id not in reservados_l):
            pendientes_l[(l.fecha,l.importe)].append(l)
    for key,bs in pendientes_b.items():
        ls=pendientes_l.get(key,[])
        if len(bs)<2 or len(ls)<2 or len(bs)!=len(ls):
            continue
        dia,monto=key
        propuestas.append({
            "tipo":"Bloque N:N mismo importe",
            "ids_banco":sorted(b.id for b in bs),
            "ids_libro":sorted(l.id for l in ls),
            "importe":str(monto),
            "cantidad_banco":len(bs),"cantidad_libro":len(ls),
            "fechas_banco":[dia.isoformat()],
            "fechas_libro":[dia.isoformat()],
            "dias_desfase":0,
            "evidencia":(
                "Igual fecha, valor y multiplicidad en ambas fuentes. "
                "NO identifica a qué beneficiario corresponde cada transferencia."),
            "asignacion_individual":False,
        })
    # Segunda pasada: pagos múltiples de un beneficiario realizados con
    # desfase de 1-2 días. Conservamos los bloques anteriores sin cambiarlos.
    def nombre_resumido(concepto):
        s = unicodedata.normalize("NFKD", str(concepto or "").upper())
        s = "".join(c for c in s if not unicodedata.combining(c))
        s = re.sub(r"^TRF\s*:\s*\d+\s*", "", s)
        partes = re.findall(r"[A-Z]{3,}", s)
        return partes[:2]

    def nombres_compatibles(bs, ls):
        n_b = [nombre_resumido(b.concepto) for b in bs]
        n_l = [nombre_resumido(l.concepto) for l in ls]
        if any(len(x) < 2 for x in n_b + n_l):
            return False
        # Indicio de denominación común, NO identificación confirmada.
        base = n_l[0]
        def coincide(x):
            return (x[0] == base[0] and
                    (x[1].startswith(base[1][:4])
                     or base[1].startswith(x[1][:4])))
        return all(coincide(x) for x in n_b+n_l)

    ya_b = {b for p in propuestas for b in p["ids_banco"]}
    ya_l = {l for p in propuestas for l in p["ids_libro"]}
    por_importe_b = defaultdict(list)
    por_importe_l = defaultdict(list)
    for (fecha, monto), bs in pendientes_b.items():
        por_importe_b[monto].extend(b for b in bs if b.id not in ya_b)
    for (fecha, monto), ls in pendientes_l.items():
        por_importe_l[monto].extend(l for l in ls if l.id not in ya_l)
    for monto, ls_todos in por_importe_l.items():
        bs_todos = por_importe_b.get(monto, [])
        if len(ls_todos) < 2 or len(bs_todos) < 2:
            continue
        for dia_l in sorted({l.fecha for l in ls_todos}):
            ls = [l for l in ls_todos if l.fecha == dia_l and l.id not in ya_l]
            if len(ls) < 2:
                continue
            bs = [b for b in bs_todos
                  if b.id not in ya_b and
                  0 <= (b.fecha-dia_l).days <= 2]
            # Nunca seleccionar subconjuntos arbitrarios: ante muchos
            # candidatos, no se propone el bloque.
            if len(bs) != len(ls) or not any(b.fecha != dia_l for b in bs):
                continue
            if not nombres_compatibles(bs, ls):
                continue
            propuesta = {
                "tipo": "Bloque N:N con desfase de ejecución",
                "ids_banco": sorted(b.id for b in bs),
                "ids_libro": sorted(l.id for l in ls),
                "importe": str(monto),
                "cantidad_banco": len(bs),
                "cantidad_libro": len(ls),
                "fechas_banco": sorted({b.fecha.isoformat() for b in bs}),
                "fechas_libro": [dia_l.isoformat()],
                "dias_desfase": max((b.fecha-dia_l).days for b in bs),
                "evidencia": (
                    "Mismo importe, cantidad, nombre compatible y registro "
                    "del libro en un día; débitos ejecutados en hasta 2 días "
                    "posteriores. NO se asignan transferencias a expedientes "
                    "individuales ni se verifica identidad solo por nombre."),
                "asignacion_individual": False,
            }
            propuestas.append(propuesta)
            ya_b.update(propuesta["ids_banco"])
            ya_l.update(propuesta["ids_libro"])
    return sorted(propuestas,key=lambda p:(
        p["fechas_banco"][0],p["tipo"],p["importe"]))


def _validar_integridad(caso,pares):
    bancos={p["banco"].id:p["banco"] for p in pares if p.get("banco")}
    libros={p["libro"].id:p["libro"] for p in pares if p.get("libro")}
    ids_b=caso["ids_banco"];ids_l=caso["ids_libro"]
    if (not ids_b or not ids_l or len(ids_b)!=len(set(ids_b))
            or len(ids_l)!=len(set(ids_l))):
        raise RevisionComplementariaError("IDs repetidos o vacíos en propuesta.")
    if any(i not in bancos for i in ids_b) or any(i not in libros for i in ids_l):
        raise RevisionComplementariaError("Hay movimientos ausentes en los documentos.")
    bs=[bancos[i] for i in ids_b];ls=[libros[i] for i in ids_l]
    monto=Decimal(str(caso["importe"]))
    if any(x.importe!=monto for x in bs+ls):
        raise RevisionComplementariaError("Los importes de la propuesta cambiaron.")
    if caso["tipo"]=="Desfase de fecha":
        if len(bs)!=1 or len(ls)!=1 or bs[0].fecha==ls[0].fecha:
            raise RevisionComplementariaError("La pareja de fecha no es válida.")
        if abs((bs[0].fecha-ls[0].fecha).days)>3:
            raise RevisionComplementariaError("Diferencia de fecha superior a tres días.")
        if not any(
            p["estado"]=="Revisar fecha" and p.get("banco")==bs[0]
            and p.get("libro")==ls[0] for p in pares):
            raise RevisionComplementariaError("La pareja fue modificada.")
    elif caso["tipo"] in (
            "Bloque N:N mismo importe", "Bloque N:N con desfase de ejecución"):
        if len(bs)<2 or len(bs)!=len(ls):
            raise RevisionComplementariaError("El bloque no contiene multiplicidades iguales.")
        if caso["tipo"]=="Bloque N:N mismo importe":
            if len({x.fecha for x in bs+ls})!=1:
                raise RevisionComplementariaError("Los movimientos no tienen la misma fecha.")
        else:
            if len({x.fecha for x in ls}) != 1:
                raise RevisionComplementariaError("El bloque tiene fechas de libro ambiguas.")
            dia=ls[0].fecha
            if not all(0 <= (b.fecha-dia).days <= 2 for b in bs):
                raise RevisionComplementariaError("Desfase fuera de tolerancia de 2 días.")
            if not any(b.fecha != dia for b in bs):
                raise RevisionComplementariaError("No hay desfase de ejecución.")
        if (any(not any(p["estado"]=="Pendiente banco" and
                        p.get("banco")==b for p in pares) for b in bs)
                or any(not any(p["estado"]=="Pendiente libro" and
                               p.get("libro")==l for p in pares) for l in ls)):
            raise RevisionComplementariaError("El bloque ya no corresponde a pendientes.")
    else:
        raise RevisionComplementariaError("Tipo de caso desconocido.")
    return True


def guardar_casos(casos,pares,previos,cambios,*,revisor,documentos_sha256,
                 evidencia_verificada=False,puede_confirmar=True,ahora=None):
    """Guardado atómico, sin identidad institucional autenticada."""
    if len(str(documentos_sha256 or ""))<32:
        raise RevisionComplementariaError("No hay identificador de documentos.")
    if not str(revisor or "").strip():
        raise RevisionComplementariaError("Indicá quién revisa los casos.")
    disponibles={clave_caso(c):c for c in casos}
    if len(disponibles)!=len(casos):
        raise RevisionComplementariaError("Propuestas complementarias duplicadas.")
    salida={k:dict(v) for k,v in previos.items()}
    eventos=[]
    ahora_iso=(ahora or datetime.now(timezone.utc)).isoformat()
    for cambio in cambios:
        clave=cambio.get("clave","")
        if clave not in disponibles:
            raise RevisionComplementariaError("La propuesta no pertenece a estos documentos.")
        estado=cambio.get("decision")
        if estado not in ESTADOS:
            raise RevisionComplementariaError("Decisión inválida.")
        nota=str(cambio.get("observaciones") or "").strip()
        if len(nota)>500:
            raise RevisionComplementariaError("Observación demasiado extensa.")
        anterior=salida.get(clave,{}).get("decision","Pendiente")
        if estado!="Pendiente" and not nota:
            raise RevisionComplementariaError("Documentá el criterio de revisión.")
        if estado=="Verificado por operador":
            if not evidencia_verificada:
                raise RevisionComplementariaError(
                    "No consta el cotejo documental de la propuesta.")
            if not puede_confirmar:
                raise RevisionComplementariaError(
                    "El libro tiene saldos o períodos inconsistentes. "
                    "Los casos pueden diagnosticarse, pero no cerrarse todavía.")
            caso=disponibles[clave]
            _validar_integridad(caso,pares)
            for otra,reg in salida.items():
                if otra==clave or reg.get("decision")!="Verificado por operador":
                    continue
                caso_otro=disponibles.get(otra)
                if caso_otro and (
                    set(caso_otro["ids_banco"]) & set(caso["ids_banco"])
                    or set(caso_otro["ids_libro"]) & set(caso["ids_libro"])):
                    raise RevisionComplementariaError(
                        "El mismo movimiento figura en dos casos verificados.")
        if (anterior==estado and
                salida.get(clave,{}).get("observaciones","")==nota):
            continue
        salida[clave]={
            "decision":estado, "observaciones":nota,
            "revisor_declarado":str(revisor).strip()[:100],
            "fecha_utc":ahora_iso,
            "documentos_sha256":str(documentos_sha256),
        }
        caso=disponibles[clave]
        eventos.append({
            "fecha_utc":ahora_iso,"id_caso":clave,"tipo":caso["tipo"],
            "ids_banco":",".join(caso["ids_banco"]),
            "ids_libro":",".join(caso["ids_libro"]),
            "decision_anterior":anterior,"decision_nueva":estado,
            "observaciones":nota,
            "revisor_declarado":str(revisor).strip()[:100],
            "identidad_autenticada":"No",
        })
    return salida,eventos


def estado_complementario(pares,casos,decisiones):
    """Aplicar solo verificaciones íntegras, sin mutar pares originales."""
    por_banco={};por_libro={}
    for caso in casos:
        clave=clave_caso(caso)
        if decisiones.get(clave,{}).get("decision")!="Verificado por operador":
            continue
        try:
            _validar_integridad(caso,pares)
        except RevisionComplementariaError:
            continue
        if any(i in por_banco for i in caso["ids_banco"]):
            continue
        if any(i in por_libro for i in caso["ids_libro"]):
            continue
        estado=ESTADO_FECHA if caso["tipo"]=="Desfase de fecha" else ESTADO_LOTE
        for i in caso["ids_banco"]:
            por_banco[i]=(clave,estado)
        for i in caso["ids_libro"]:
            por_libro[i]=(clave,estado)
    salida=[]
    for p in pares:
        nuevo=dict(p)
        b,l=p.get("banco"),p.get("libro")
        key_b=por_banco.get(b.id) if b else None
        key_l=por_libro.get(l.id) if l else None
        if p["estado"] in ("Pendiente banco","Pendiente libro","Revisar fecha"):
            id_estado=key_b or key_l
            if id_estado:
                if key_b and key_l and key_b!=key_l:
                    raise RevisionComplementariaError("Casos incompatibles.")
                nuevo["estado_automatico"]=p.get("estado_automatico",p["estado"])
                nuevo["estado"]=id_estado[1]
                nuevo["grupo_conciliacion"]=id_estado[0]
                nuevo["revision"]=False
                nuevo["observacion"]=(
                    "Verificado por operador; bloque N:N sin atribución individual "
                    "de beneficiario." if id_estado[1]==ESTADO_LOTE
                    else "Desfase de fecha verificado documentalmente.")
        salida.append(nuevo)
    return salida


def hoja_casos(casos,decisiones,historial):
    headers=[
        "ID caso","Tipo","ID banco","ID libro","Fecha banco","Fecha libro",
        "Importe unitario (ARS)","Cantidad banco","Cantidad libro",
        "Asignación individual","Estado","Revisor","Fecha UTC",
        "Observaciones","Criterio","SHA256 documentos"]
    filas=[headers]
    for c in casos:
        id_c=clave_caso(c)
        rev=decisiones.get(id_c,{})
        filas.append([
            id_c,c["tipo"],", ".join(c["ids_banco"]),
            ", ".join(c["ids_libro"]),
            ", ".join(c["fechas_banco"]),", ".join(c["fechas_libro"]),
            float(Decimal(c["importe"])),c["cantidad_banco"],
            c["cantidad_libro"],
            "No" if not c["asignacion_individual"] else "Pareja única de fecha",
            rev.get("decision","Pendiente"),
            rev.get("revisor_declarado",""),rev.get("fecha_utc",""),
            rev.get("observaciones",""),c["evidencia"],
            rev.get("documentos_sha256",""),
        ])
    his=[[
        "Fecha UTC","ID caso","Tipo","IDs banco","IDs libro","Antes",
        "Después","Observaciones","Revisor declarado","Autenticado"
    ]]
    for h in historial or []:
        his.append([
            h.get("fecha_utc",""),h.get("id_caso",""),
            h.get("tipo",""),h.get("ids_banco",""),h.get("ids_libro",""),
            h.get("decision_anterior",""),h.get("decision_nueva",""),
            h.get("observaciones",""),h.get("revisor_declarado",""),
            h.get("identidad_autenticada","No")
        ])
    return {"Casos_complementarios":filas,
            "Historial_complementarios":his}



def pendientes_efectivos(pares_actualizados):
    """Listas de pendientes reales, excluyendo los que ya se verificaron."""
    resultado={"banco":[],"libro":[]}
    for p in pares_actualizados:
        if p["estado"]=="Pendiente banco" and p.get("banco"):
            b=p["banco"]
            resultado["banco"].append({
                "ID":b.id,"Fecha":b.fecha.strftime("%d/%m/%Y"),
                "Importe (ARS)":float(b.importe),"Descripción":b.concepto,
                "Referencia":b.referencia,
                "Situación":"Solo en extracto (sin vincular)"})
        elif p["estado"]=="Alta propuesta desde extracto (no aprobada)" and p.get("banco"):
            b=p["banco"]
            resultado["banco"].append({
                "ID":b.id,"Fecha":b.fecha.strftime("%d/%m/%Y"),
                "Importe (ARS)":float(b.importe),"Descripción":b.concepto,
                "Referencia":b.referencia,
                "Situación":"Alta creada en borrador - PENDIENTE de aprobación"})
        elif p["estado"]=="Pendiente libro" and p.get("libro"):
            l=p["libro"]
            resultado["libro"].append({
                "ID":l.id,"Fecha":l.fecha.strftime("%d/%m/%Y"),
                "Importe (ARS)":float(l.importe),"Descripción":l.concepto,
                "Referencia":l.referencia,
                "Situación":"Solo en libro (sin vincular)"})
    return resultado
