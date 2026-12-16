"""Controles de validación parcial por FECHA, sin habilitar cierre mensual.

No modifica el motor, los movimientos ni las incidencias del libro.
Una incidencia de saldo/fecha no localizable bloquea TODAS las
validaciones parciales. Las incidencias posteriores permiten revisión
de transacciones anteriores, no certificar saldos ni cerrar el mes.
"""
from datetime import date


class ControlParcialError(ValueError):
    pass


def _fecha_iso(value):
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError) as exc:
        raise ControlParcialError("Fecha de incidencia no interpretable.") from exc


def incidencias_del_periodo(meta_l):
    """Eventos localizados; los intercalados usan contexto temporal del libro."""
    eventos = []
    desconocidas = False
    saldos = meta_l.get("diagnostico_saldos", []) or []
    intercalados = meta_l.get("asientos_intercalados_detalle", []) or []
    for r in saldos:
        try:
            fecha = _fecha_iso(r["fecha"])
            eventos.append({
                "fecha": fecha,
                "fila": int(r["fila"]),
                "tipo": "Diferencia de saldo",
                "detalle": f'Fila {r["fila"]}: saldo informado y calculado difieren.',
            })
        except (ControlParcialError, KeyError, TypeError, ValueError):
            desconocidas = True
    for r in intercalados:
        # Una fecha en diciembre intercalada entre asientos de agosto
        # NO representa el riesgo en diciembre. Su fecha de riesgo es
        # la fecha de los asientos vecinos del mes seleccionado.
        previa = r.get("fecha_contexto_previa")
        siguiente = r.get("fecha_contexto_siguiente")
        try:
            fechas = [_fecha_iso(x) for x in (previa, siguiente) if x]
            if not fechas:
                desconocidas = True
                continue
            eventos.append({
                "fecha": min(fechas), "fila": int(r["fila"]),
                "tipo": "Fecha intercalada de otro período",
                "detalle": (
                    f'Fila {r["fila"]}: fecha del asiento {r["fecha"]}; '
                    'fecha de riesgo derivada del contexto de filas próximas.'
                ),
            })
        except (ControlParcialError, KeyError, TypeError, ValueError):
            desconocidas = True

    if (meta_l.get("errores_saldo") and
            len(saldos) < len(meta_l["errores_saldo"])):
        desconocidas = True
    if (meta_l.get("asientos_fuera_periodo_intercalados") and
            len(intercalados) <
            len(meta_l["asientos_fuera_periodo_intercalados"])):
        desconocidas = True
    if meta_l.get("saldo_coherente") is False and not saldos:
        desconocidas = True
    return sorted(eventos, key=lambda x: (x["fecha"], x["fila"])), desconocidas


def estado_cierre_mensual(meta_l, *, cuentas_compatibles=True,
                          errores=None, saldos_extracto_errores=None):
    """Determina si el cierre mensual sigue bloqueado (independiente de cobertura)."""
    eventos, sin_localizar = incidencias_del_periodo(meta_l)
    razones = []
    if not cuentas_compatibles:
        razones.append("Cuentas de extracto y libro incompatibles.")
    if errores:
        razones.append("Hay errores de importación/identificación documental.")
    if saldos_extracto_errores:
        razones.append("La cadena de saldos bancarios presenta diferencias.")
    if meta_l.get("altas_sin_aprobacion"):
        razones.append(
            "El libro incluye asientos propuestos desde el extracto: "
            "no son conciliaciones independientes ni permiten cierre.")
    if eventos:
        razones.append(
            f"{len(eventos)} incidencia(s) de saldo o fecha intercalada en el libro.")
    if sin_localizar:
        razones.append(
            "Hay incidencias contables que no pueden ubicarse cronológicamente.")
    return {
        "habilitado": not razones,
        "razones": razones,
        "incidencias": eventos,
        "incidencias_sin_fecha": sin_localizar,
        "primera_fecha_riesgo": (
            eventos[0]["fecha"].isoformat() if eventos else None),
    }


def evaluar_operacion(meta_l, fecha_banco, fecha_libro, *,
                      cuentas_compatibles=True, errores=None,
                      saldos_extracto_errores=None):
    """Autorizar solo revisión PARCIAL anterior a todas las incidencias.

    Requisitos: misma cuenta, importación sin error, cadena de saldos
    bancaria consistente, fechas interpretables dentro del mes importado.
    Los invariantes del grupo (suma exacta, exclusividad y evidencia)
    siguen controlados por revision_agrupaciones.py.
    """
    cierre = estado_cierre_mensual(
        meta_l, cuentas_compatibles=cuentas_compatibles,
        errores=errores, saldos_extracto_errores=saldos_extracto_errores)
    if not cuentas_compatibles or errores or saldos_extracto_errores:
        return {
            "permitido": False, "parcial": False,
            "motivo": "Hay incompatibilidad de cuenta, error de documento "
                      "o diferencia de saldos del extracto.",
            "cierre": cierre,
        }
    if meta_l.get("altas_sin_aprobacion"):
        return {
            "permitido": False, "parcial": False,
            "motivo": "El libro es un borrador con altas propuestas, "
                      "no apto para validar nuevos movimientos.",
            "cierre": cierre,
        }
    if cierre["incidencias_sin_fecha"]:
        return {
            "permitido": False, "parcial": False,
            "motivo": "Las incidencias del libro no están localizadas: "
                      "no se puede aislar la operación con seguridad.",
            "cierre": cierre,
        }
    try:
        f_banco = _fecha_iso(fecha_banco)
        f_libro = _fecha_iso(fecha_libro)
    except ControlParcialError:
        return {"permitido": False, "parcial": False,
                "motivo": "Fechas de la operación no interpretables.",
                "cierre": cierre}
    periodo = meta_l.get("periodo")
    if periodo:
        try:
            mes, anio = map(int, str(periodo).split("/"))
        except (ValueError, TypeError):
            return {"permitido": False, "parcial": False,
                    "motivo": "Período del libro no interpretable.",
                    "cierre": cierre}
        if (f_banco.month, f_banco.year) != (mes, anio) or (
                f_libro.month, f_libro.year) != (mes, anio):
            return {"permitido": False, "parcial": False,
                    "motivo": "El lote no está íntegramente dentro "
                              "del período contable seleccionado.",
                    "cierre": cierre}
    primera = cierre["primera_fecha_riesgo"]
    if primera and max(f_banco, f_libro) >= _fecha_iso(primera):
        return {
            "permitido": False, "parcial": False,
            "motivo": "La operación es contemporánea o posterior a "
                      f"una incidencia del libro ({primera}). "
                      "Primero debe aclararse esa incidencia.",
            "cierre": cierre,
        }
    if cierre["habilitado"]:
        return {
            "permitido": True, "parcial": False,
            "motivo": "No hay incidencias contables bloqueantes en el período.",
            "cierre": cierre,
        }
    return {
        "permitido": True, "parcial": True,
        "motivo": "Lote anterior a las incidencias del libro; "
                  "solo habilita validación operativa parcial. "
                  "El cierre mensual permanece BLOQUEADO.",
        "cierre": cierre,
    }
