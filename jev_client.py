"""Integración experimental y optativa con Jev Decision Microservice.

JEV solo SUGIERE vínculos entre movimientos ya pendientes. Nunca escribe ni
modifica resultados del motor determinístico ni crea asientos contables.

Contrato documentado por jev-service:
 POST /v1/decide
 Authorization: Bearer <token>
 {"context": "<texto>", "decisions": [{"id": "...", "type": "choice",
    "query": "...", "options": ["NINGUNO", "L001", ...]}]}
 Respuesta: {"decisions":{"<id>":{"type":"choice", "selected":"L001",
    "probabilities":{"L001": 0.85, "NINGUNO": 0.15}}}}
"""
from __future__ import annotations

from decimal import Decimal
import json
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError


class JevError(RuntimeError):
    """Error de configuración, conectividad o respuesta de JEV."""


def endpoint_jev(base_url: str) -> str:
    url = (base_url or "").strip().rstrip("/")
    partes = urlsplit(url)
    if partes.scheme not in {"http", "https"} or not partes.netloc:
        raise JevError("La URL de JEV debe ser una dirección HTTP(S) válida.")
    if partes.username or partes.password or partes.query or partes.fragment:
        raise JevError("La URL de JEV no debe incluir usuarios, contraseñas ni consultas.")
    if partes.scheme == "http" and partes.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise JevError("Para conectarse a JEV desde otra máquina se requiere HTTPS.")
    return url if url.endswith("/v1/decide") else url + "/v1/decide"


def consulta_choice(contexto, opciones, *, base_url, token, query=None,
                    decision_id="match_concilia", timeout=6, transport=None):
    """Consulta una opción de JEV y valida su salida; transport es solo para pruebas."""
    opciones = list(opciones)
    if not token or not str(token).strip():
        raise JevError("Falta JEV_AUTH_TOKEN.")
    if not opciones or len(set(opciones)) != len(opciones) or "NINGUNO" not in opciones:
        raise JevError("Las alternativas de decisión no son válidas.")
    if len(opciones) > 7:
        raise JevError("Se admiten hasta seis candidatos y la opción NINGUNO.")
    payload = {
        "context": str(contexto)[:3500],
        "decisions": [{
            "id": decision_id, "type": "choice",
            "query": query or (
                "¿Qué movimiento del libro banco corresponde a la operación "
                "bancaria indicada? Elegí NINGUNO ante incertidumbre."
            ),
            "options": opciones,
        }],
    }
    request = Request(
        endpoint_jev(base_url),
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": "Bearer " + str(token),
                 "Content-Type": "application/json"},
        method="POST",
    )
    try:
        if transport is not None:
            respuesta = transport(request, timeout)
        else:
            with urlopen(request, timeout=timeout) as response:
                respuesta = response.read(128 * 1024)
        if isinstance(respuesta, str):
            respuesta = respuesta.encode("utf-8")
        data = json.loads(respuesta)
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as e:
        # Nunca incluir el token ni el cuerpo remoto en los mensajes.
        raise JevError("No se pudo obtener una respuesta válida del servidor JEV.") from e

    decision = data.get("decisions", {}).get(decision_id)
    if not isinstance(decision, dict) or decision.get("type") != "choice":
        raise JevError("La respuesta de JEV no incluye la decisión choice esperada.")
    seleccionado = decision.get("selected")
    if seleccionado not in opciones:
        raise JevError("JEV devolvió una alternativa que no fue ofrecida.")
    prob = decision.get("probabilities", {})
    if not isinstance(prob, dict):
        raise JevError("Las probabilidades de JEV tienen un formato incorrecto.")
    valor = prob.get(seleccionado)
    if valor is not None:
        try:
            valor = float(valor)
            if not 0.0 <= valor <= 1.0:
                raise ValueError("Fuera de rango")
        except (TypeError, ValueError):
            raise JevError("JEV devolvió una probabilidad fuera de rango.")
    return {
        "seleccionado": seleccionado,
        "probabilidad_reportada": valor,
        "modelo": str(data.get("model", ""))[:120],
    }


def _candidatos(banco, libros, max_candidatos=5):
    """Preselección estricta por reglas: JEV nunca busca en todos los documentos."""
    candidatos = []
    for libro in libros:
        if not banco.importe or not libro.importe:
            continue
        if (banco.importe > 0) != (libro.importe > 0):
            continue
        dias = abs((banco.fecha - libro.fecha).days)
        if dias > 7:
            continue
        diferencia = abs(banco.importe - libro.importe)
        tolerancia = max(Decimal("100.00"),
                         min(abs(banco.importe) * Decimal("0.05"), Decimal("1000.00")))
        if diferencia > tolerancia:
            continue
        candidatos.append((dias, diferencia, libro))
    candidatos.sort(key=lambda v: (v[0], v[1], v[2].id))
    return [v[2] for v in candidatos[:max_candidatos]]


def _corto(value, limite=120):
    return " ".join(str(value or "").split())[:limite]


def contexto_minimo(banco, candidatos):
    """Solo campos transaccionales necesarios, nunca documento completo."""
    lineas = [
        "Evaluación experimental de correspondencias contables.",
        "El sistema no debe dar por confirmado un movimiento.",
        f"BANCO: id={banco.id}; fecha={banco.fecha.isoformat()}; "
        f"importe={banco.importe}; concepto={_corto(banco.concepto)}; "
        f"referencia={_corto(banco.referencia, 50)}",
        "CANDIDATOS EN LIBRO:",
    ]
    for libro in candidatos:
        lineas.append(
            f"id={libro.id}; fecha={libro.fecha.isoformat()}; "
            f"importe={libro.importe}; concepto={_corto(libro.concepto)}; "
            f"referencia={_corto(libro.referencia, 50)}"
        )
    lineas.append("Si no hay evidencia suficiente, seleccionar NINGUNO.")
    return "\n".join(lineas)


def evaluar_pendientes(pares, *, base_url, token, max_consultas=8,
                      transport=None):
    """Devuelve SUGERENCIAS independientes: no cambia la lista de conciliaciones."""
    bancos = [p["banco"] for p in pares
              if p["estado"] == "Pendiente banco" and p["banco"] is not None]
    libros = [p["libro"] for p in pares
              if p["estado"] == "Pendiente libro" and p["libro"] is not None]
    salida = []
    if not bancos or not libros:
        return salida
    for banco in bancos[:max_consultas]:
        candidatos = _candidatos(banco, libros)
        if not candidatos:
            continue
        opciones = ["NINGUNO"] + [c.id for c in candidatos]
        decision = consulta_choice(
            contexto_minimo(banco, candidatos), opciones, base_url=base_url,
            token=token, transport=transport,
        )
        escogido = decision["seleccionado"]
        libro = next((c for c in candidatos if c.id == escogido), None)
        salida.append({
            "banco_id": banco.id,
            "banco_fecha": banco.fecha.isoformat(),
            "banco_importe": str(banco.importe),
            "libro_id": libro.id if libro else "",
            "libro_fecha": libro.fecha.isoformat() if libro else "",
            "libro_importe": str(libro.importe) if libro else "",
            "resultado": "Sugerencia para revisión" if libro else "Sin correspondencia sugerida",
            "probabilidad_reportada": decision["probabilidad_reportada"],
            "modelo": decision["modelo"],
        })
    # Una misma operación del libro puede ser sugerida para distintos bancos.
    # En ese caso indicamos explícitamente el conflicto; jamás auto-asignamos.
    recuentos = {}
    for r in salida:
        if r["libro_id"]:
            recuentos[r["libro_id"]] = recuentos.get(r["libro_id"], 0) + 1
    for r in salida:
        r["conflicto"] = bool(r["libro_id"] and recuentos[r["libro_id"]] > 1)
    return salida
