"""Revisión humana, cobertura y trazabilidad de propuestas agrupadas (1:N).

El motor contable original nunca se modifica. Las confirmaciones son
provisionales y quedan en memoria de sesión hasta exportar un borrador.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
import re


ESTADOS = ("Pendiente", "Validada por operador", "Rechazada")


class RevisionAgrupacionError(ValueError):
    pass


def clave_grupo(grupo):
    """Identificador estable de los movimientos, fechas y montos propuestos."""
    campos = {
        "libro_id": grupo["libro_id"],
        "fecha_libro": grupo["fecha_libro"],
        "fecha_banco": grupo["fecha_banco"],
        "importe_libro": str(grupo["importe_libro"]),
        "importe_banco": str(grupo["importe_banco"]),
        "ids": sorted(grupo["ids_movimientos_banco"]),
    }
    return sha256(json.dumps(campos, sort_keys=True, ensure_ascii=True).encode()).hexdigest()[:20]


def _validar_candidato(grupo, pares):
    """El grupo debe referirse exclusivamente a pendientes actuales."""
    por_banco = {p["banco"].id: p["banco"] for p in pares
                 if p["estado"] == "Pendiente banco" and p["banco"]}
    por_libro = {p["libro"].id: p["libro"] for p in pares
                 if p["estado"] == "Pendiente libro" and p["libro"]}
    ids = grupo["ids_movimientos_banco"]
    if (not ids or len(ids) < 2 or len(ids) != len(set(ids))
            or grupo["libro_id"] not in por_libro
            or any(x not in por_banco for x in ids)):
        raise RevisionAgrupacionError("La propuesta ya no corresponde a movimientos pendientes.")
    libro = por_libro[grupo["libro_id"]]
    bancos = [por_banco[x] for x in ids]
    dias = {b.fecha for b in bancos}
    if len(dias) != 1 or abs((libro.fecha - bancos[0].fecha).days) > 3:
        raise RevisionAgrupacionError("Las fechas exceden la ventana de agrupación.")
    tipo = grupo.get("tipo", "Mismo signo")
    if tipo == "Mismo signo":
        if not all((b.importe > 0) == (libro.importe > 0) for b in bancos):
            raise RevisionAgrupacionError("Hay importes con signo incompatible.")
    elif tipo == "Neto con créditos compensatorios":
        debitos = [b for b in bancos if b.importe < 0]
        creditos = [b for b in bancos if b.importe > 0]
        if not debitos or not creditos:
            raise RevisionAgrupacionError(
                "La propuesta neta requiere débitos y créditos de compensación.")
    else:
        raise RevisionAgrupacionError("Tipo de agrupación no reconocido.")
    if grupo.get("cantidad_debitos") is not None and (
            sum(b.importe < 0 for b in bancos) != grupo["cantidad_debitos"]
            or sum(b.importe > 0 for b in bancos) != grupo["cantidad_creditos"]):
        raise RevisionAgrupacionError("La composición de débitos y créditos cambió.")
    if (grupo.get("total_debitos") is not None and
            (sum((b.importe for b in bancos if b.importe < 0), Decimal(0))
             != Decimal(str(grupo["total_debitos"]))
             or sum((b.importe for b in bancos if b.importe > 0), Decimal(0))
             != Decimal(str(grupo["total_creditos"])))):
        raise RevisionAgrupacionError("Los subtotales de la propuesta cambiaron.")
    suma = sum((b.importe for b in bancos), Decimal(0))
    if (suma != libro.importe
            or suma != Decimal(str(grupo["importe_banco"]))
            or libro.importe != Decimal(str(grupo["importe_libro"]))):
        raise RevisionAgrupacionError("La suma ya no coincide con el asiento del libro.")
    return True


def cobertura(pares, grupos, revisiones):
    """Métricas ajustadas sin convertir las propuestas en exactas."""
    banco_total = sum(p["estado"] == "Pendiente banco" for p in pares)
    libro_total = sum(p["estado"] == "Pendiente libro" for p in pares)
    usados_b, usados_l, confirmados = set(), set(), []
    for grupo in grupos:
        clave = clave_grupo(grupo)
        revision = revisiones.get(clave, {})
        if revision.get("decision") != "Validada por operador":
            continue
        # Recalcular la validez antes de contabilizar cobertura.
        if grupo.get("conflicto"):
            continue
        try:
            _validar_candidato(grupo, pares)
        except RevisionAgrupacionError:
            continue
        ids = set(grupo["ids_movimientos_banco"])
        if usados_b.intersection(ids) or grupo["libro_id"] in usados_l:
            continue
        confirmados.append(grupo)
        usados_b.update(ids)
        usados_l.add(grupo["libro_id"])
    return {
        "grupos_validados": len(confirmados),
        "movimientos_banco_vinculados": len(usados_b),
        "asientos_libro_vinculados": len(usados_l),
        "pendientes_banco_originales": banco_total,
        "pendientes_libro_originales": libro_total,
        "pendientes_banco_ajustados": banco_total - len(usados_b),
        "pendientes_libro_ajustados": libro_total - len(usados_l),
        "ids_banco_vinculados": usados_b,
        "ids_libro_vinculados": usados_l,
        "grupos_validados_detalle": confirmados,
    }


def guardar_revisiones(grupos, pares, guardadas, cambios, *,
                      revisor, documento_id, evidencia_verificada=False,
                      puede_confirmar=True, validacion_parcial=False,
                      salvedades_control="", ahora=None):
    """Operación atómica: errores no devuelven aprobaciones parciales.

    cambios: [{clave, decision, observaciones}]; no admite claves inventadas.
    La identidad del revisor es DECLARADA, no autenticada.
    """
    if not documento_id or len(str(documento_id)) < 32:
        raise RevisionAgrupacionError("Falta una identificación válida de documentos.")
    if not str(revisor or "").strip():
        raise RevisionAgrupacionError("Identificá quién revisó los comprobantes.")
    disponibles = {clave_grupo(g): g for g in grupos}
    if len(disponibles) != len(grupos):
        raise RevisionAgrupacionError("Existen propuestas duplicadas.")
    nuevas = {k: dict(v) for k, v in guardadas.items()}
    eventos = []
    fecha_iso = (ahora or datetime.now(timezone.utc)).isoformat()
    for cambio in cambios:
        clave = str(cambio.get("clave", ""))
        if clave not in disponibles:
            raise RevisionAgrupacionError("La propuesta no pertenece a esta conciliación.")
        decision = cambio.get("decision")
        if decision not in ESTADOS:
            raise RevisionAgrupacionError("Estado de revisión inválido.")
        nota = str(cambio.get("observaciones") or "").strip()
        concepto = str(cambio.get(
            "tipo_operacion", nuevas.get(clave, {}).get("tipo_operacion", ""))).strip()
        periodo_beneficio = str(cambio.get(
            "periodo_beneficio",
            nuevas.get(clave, {}).get("periodo_beneficio", ""))).strip()
        if len(nota) > 500 or len(concepto) > 100:
            raise RevisionAgrupacionError("Las observaciones o el concepto son extensos.")
        if periodo_beneficio and not re.fullmatch(
                r"(0[1-9]|1[0-2])/\d{4}", periodo_beneficio):
            raise RevisionAgrupacionError(
                "El período del beneficio debe indicarse como MM/AAAA.")
        previo = nuevas.get(clave, {}).get("decision", "Pendiente")
        es_parcial = bool(
            decision == "Validada por operador" and validacion_parcial)
        motivo_parcial = (str(salvedades_control).strip()[:500]
                          if es_parcial else "")
        if es_parcial and not motivo_parcial:
            raise RevisionAgrupacionError(
                "La validación parcial requiere registrar las salvedades.")
        if (previo == decision
                and nuevas.get(clave, {}).get("observaciones", "") == nota
                and nuevas.get(clave, {}).get("tipo_operacion", "") == concepto
                and nuevas.get(clave, {}).get("periodo_beneficio", "") ==
                periodo_beneficio
                and nuevas.get(clave, {}).get("validacion_parcial", False)
                == es_parcial
                and nuevas.get(clave, {}).get("salvedades_control", "")
                == motivo_parcial):
            continue
        if decision != "Pendiente" and not nota:
            raise RevisionAgrupacionError("Explicá la decisión en Observaciones.")
        grupo = disponibles[clave]
        if decision == "Validada por operador":
            if not evidencia_verificada:
                raise RevisionAgrupacionError(
                    "Para validar, confirmá que revisaste la evidencia documental.")
            if not puede_confirmar:
                raise RevisionAgrupacionError(
                    "Hay advertencias de cuentas o saldos que impiden validar.")
            if grupo.get("conflicto"):
                raise RevisionAgrupacionError(
                    "No se pueden validar grupos con propuestas superpuestas.")
            _validar_candidato(grupo, pares)
            for k, reg in nuevas.items():
                if k == clave or reg.get("decision") != "Validada por operador":
                    continue
                otro = disponibles.get(k)
                if not otro:
                    continue
                if (grupo["libro_id"] == otro["libro_id"] or
                        set(grupo["ids_movimientos_banco"]) &
                        set(otro["ids_movimientos_banco"])):
                    raise RevisionAgrupacionError(
                        "Un movimiento ya está validado en otra agrupación.")
        nuevas[clave] = {
            "decision": decision, "observaciones": nota,
            "revisor_declarado": str(revisor).strip()[:100],
            "fecha_utc": fecha_iso,
            "documentos_sha256": str(documento_id),
            "tipo_operacion": concepto,
            "periodo_beneficio": periodo_beneficio,
            "validacion_parcial": es_parcial,
            "salvedades_control": motivo_parcial,
        }
        eventos.append({
            "fecha_utc": fecha_iso, "documentos_sha256": str(documento_id),
            "grupo": clave, "libro_id": grupo["libro_id"],
            "movimientos_banco": ", ".join(grupo["ids_movimientos_banco"]),
            "decision_anterior": previo, "decision_nueva": decision,
            "observaciones": nota,
            "revisor_declarado": str(revisor).strip()[:100],
            "tipo_operacion": concepto,
            "periodo_beneficio": periodo_beneficio,
            "validacion_parcial": es_parcial,
            "salvedades_control": motivo_parcial,
            "identidad_autenticada": "No",
        })
    return nuevas, eventos


def pendientes_detallados(pares, grupos, revisiones):
    """Devuelve operaciones todavía no vinculadas por revisión grupal.

    Solo salidas locales de análisis; no modifica los estados originales.
    No agrega documentos, personas o cuentas al código fuente.
    """
    estado = cobertura(pares, grupos, revisiones)
    usados_b = estado["ids_banco_vinculados"]
    usados_l = estado["ids_libro_vinculados"]
    banco = []
    libro = []
    for par in pares:
        mov_b = par.get("banco")
        mov_l = par.get("libro")
        if par["estado"] == "Pendiente banco" and mov_b and mov_b.id not in usados_b:
            banco.append({
                "ID": mov_b.id, "Fecha": mov_b.fecha.strftime("%d/%m/%Y"),
                "Importe (ARS)": float(mov_b.importe),
                "Descripción": mov_b.concepto,
                "Referencia": mov_b.referencia,
                "Situación": "Solo en extracto (sin vincular)",
            })
        if par["estado"] == "Pendiente libro" and mov_l and mov_l.id not in usados_l:
            libro.append({
                "ID": mov_l.id, "Fecha": mov_l.fecha.strftime("%d/%m/%Y"),
                "Importe (ARS)": float(mov_l.importe),
                "Descripción": mov_l.concepto,
                "Referencia": mov_l.referencia,
                "Situación": "Solo en libro (sin vincular)",
            })
    assert len(banco) == estado["pendientes_banco_ajustados"]
    assert len(libro) == estado["pendientes_libro_ajustados"]
    return {"banco": banco, "libro": libro}


ESTADO_GRUPO_CONCILIADO = "Conciliado por agrupación"


def estados_conciliados(pares, grupos, revisiones):
    """Vista final reconciliada, sin mutar el resultado automático.

    Cada movimiento bancario o asiento del libro incluido en un grupo
    efectivamente validado deja de ser pendiente. El vínculo por grupo
    se anota con su ID y asiento relacionado. No constituye aprobación.
    """
    estado = cobertura(pares, grupos, revisiones)
    bancos = {}
    libros = {}
    for grupo in estado["grupos_validados_detalle"]:
        clave = clave_grupo(grupo)
        for banco_id in grupo["ids_movimientos_banco"]:
            if banco_id in bancos:
                raise RevisionAgrupacionError("Movimiento incluido en más de un grupo validado.")
            bancos[banco_id] = (clave, grupo["libro_id"])
        if grupo["libro_id"] in libros:
            raise RevisionAgrupacionError("Asiento incluido en más de un grupo validado.")
        libros[grupo["libro_id"]] = clave
    salida = []
    for par in pares:
        banco = par.get("banco")
        libro = par.get("libro")
        x = dict(par)
        x["estado_automatico"] = par["estado"]
        x["grupo_conciliacion"] = ""
        x["asiento_vinculado"] = ""
        grupo = None
        if par["estado"] == "Pendiente banco" and banco is not None:
            dato = bancos.get(banco.id)
            if dato:
                grupo, asiento = dato
                x["asiento_vinculado"] = asiento
        elif par["estado"] == "Pendiente libro" and libro is not None:
            grupo = libros.get(libro.id)
            if grupo:
                x["asiento_vinculado"] = libro.id
        if grupo:
            x["estado"] = ESTADO_GRUPO_CONCILIADO
            x["grupo_conciliacion"] = grupo
            x["revision"] = False  # Ya revisado; no debe reaparecer como pendiente.
            x["observacion"] = (
                "Vinculado a un grupo revisado por operador; "
                "no equivale a aprobación contable.")
        salida.append(x)
    return salida
