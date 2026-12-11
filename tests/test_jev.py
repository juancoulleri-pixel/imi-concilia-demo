"""Tests del adaptador JEV: jamás se requiere un servicio JEV real en CI."""
from datetime import date
from decimal import Decimal
import json
import pytest

from core import Movimiento
from jev_client import (JevError, consulta_choice, evaluar_pendientes,
                        endpoint_jev, contexto_minimo)


def _mov(id, importe, dia, concepto="Pago de prueba"):
    return Movimiento(id, date(2026, 5, dia), Decimal(str(importe)), concepto,
                      None, id + "REF")


def _pares():
    banco = _mov("B003", "-75000", 10, "TRANSFERENCIA REALIZADA")
    a = _mov("L001", "-75000", 10, "Compra de útiles")
    b = _mov("L002", "-75000", 11, "Pago de servicios")
    return [
        {"estado": "Pendiente banco", "banco": banco, "libro": None},
        {"estado": "Pendiente libro", "banco": None, "libro": a},
        {"estado": "Pendiente libro", "banco": None, "libro": b},
    ]


def _transport(req, timeout):
    assert req.full_url == "https://localhost.ejemplo/jev/v1/decide"
    assert req.headers["Authorization"] == "Bearer token-de-prueba"
    assert timeout == 6
    payload = json.loads(req.data)
    assert payload["decisions"][0]["type"] == "choice"
    assert payload["decisions"][0]["options"] == ["NINGUNO", "L001", "L002"]
    assert "B003" in payload["context"]
    assert "L002" in payload["context"]
    return json.dumps({
        "decisions": {
            "match_concilia": {
                "type": "choice", "selected": "L002",
                "probabilities": {"NINGUNO": 0.10, "L001": 0.17, "L002": 0.73},
            },
        },
        "model": "openjev-test",
    }).encode()


def test_endpoint_con_prefijo_y_https():
    assert endpoint_jev("https://localhost.ejemplo/jev") == (
        "https://localhost.ejemplo/jev/v1/decide")
    assert endpoint_jev("http://localhost:8005") == "http://localhost:8005/v1/decide"
    with pytest.raises(JevError, match="HTTPS"):
        endpoint_jev("http://192.0.2.9:8005")
    with pytest.raises(JevError):
        endpoint_jev("not-a-url")


def test_decision_choice_y_sin_alterar_pares():
    pares = _pares()
    copia = [dict(p) for p in pares]
    salida = evaluar_pendientes(
        pares, base_url="https://localhost.ejemplo/jev",
        token="token-de-prueba", transport=_transport)
    assert len(salida) == 1
    assert salida[0]["banco_id"] == "B003"
    assert salida[0]["libro_id"] == "L002"
    assert salida[0]["resultado"] == "Sugerencia para revisión"
    assert salida[0]["probabilidad_reportada"] == 0.73
    assert salida[0]["conflicto"] is False
    assert pares == copia


def test_choice_ninguno_respetado():
    def transport(_req, _timeout):
        return json.dumps({
            "decisions": {
                "match_concilia": {
                    "type": "choice", "selected": "NINGUNO",
                    "probabilities": {"NINGUNO": .8}
                },
            },
        }).encode()
    r = evaluar_pendientes(_pares(), base_url="https://localhost.ejemplo",
                          token="token", transport=transport)
    assert r[0]["libro_id"] == ""
    assert r[0]["resultado"] == "Sin correspondencia sugerida"


def test_servidor_no_puede_elegir_opcion_inventada():
    def transport(_req, _timeout):
        return b'{"decisions":{"match_concilia":{"type":"choice","selected":"L999"}}}'
    with pytest.raises(JevError, match="no fue ofrecida"):
        evaluar_pendientes(_pares(), base_url="https://localhost.ejemplo",
                           token="token", transport=transport)


def test_no_consultar_sin_candidatos():
    banco = _mov("B001", "-75000", 1)
    libro = _mov("L001", "75000", 1)
    pares = [{"estado":"Pendiente banco","banco":banco,"libro":None},
             {"estado":"Pendiente libro","banco":None,"libro":libro}]
    salida = evaluar_pendientes(pares, base_url="", token="")
    assert salida == []


def test_no_evaluar_conciliaciones_exactas():
    a, b = _mov("B001", "1000", 1), _mov("L001", "1000", 1)
    pares = [{"estado":"Conciliado exacto","banco":a,"libro":b}]
    assert evaluar_pendientes(pares, base_url="", token="") == []


def test_probabilidad_invalida_se_rechaza():
    def transport(_req, _timeout):
        return b'{"decisions":{"match_concilia":{"type":"choice","selected":"L001","probabilities":{"L001":1.4}}}}'
    with pytest.raises(JevError, match="fuera de rango"):
        evaluar_pendientes(_pares(), base_url="https://localhost.ejemplo",
                           token="token", transport=transport)


def test_requiere_token():
    with pytest.raises(JevError, match="JEV_AUTH_TOKEN"):
        evaluar_pendientes(_pares(), base_url="http://localhost:8005", token="")



def test_caso_5_sigue_pendiente_y_jev_sugiere_sin_aprobar():
    from core import leer_pdf, leer_libro_xlsx, conciliar
    from generar_demo import crear_casos
    from collections import Counter
    casos = crear_casos()
    nombre, (pdf, xlsx) = list(casos.items())[4]
    assert "JEV" in nombre
    banco, _ = leer_pdf(pdf)
    libro, _ = leer_libro_xlsx(xlsx)
    pares = conciliar(banco, libro)
    assert dict(Counter(p["estado"] for p in pares)) == {
        "Conciliado exacto": 1, "Pendiente banco": 1, "Pendiente libro": 2
    }

    def fake_jev(req, _timeout):
        req_json = json.loads(req.data)
        assert req_json["decisions"][0]["options"] == [
            "NINGUNO", "L002", "L003"
        ]
        return json.dumps({
            "decisions": {
                "match_concilia": {
                    "type": "choice", "selected": "L002",
                    "probabilities": {"NINGUNO": 0.05, "L002": 0.85, "L003": 0.1}
                }
            },
            "model": "simulacion-test",
        }).encode()

    salida = evaluar_pendientes(
        pares, base_url="http://localhost:8005", token="token",
        transport=fake_jev)
    assert len(salida) == 1
    assert salida[0]["libro_id"] == "L002"
    assert pares[1]["estado"] == "Pendiente banco"
    assert sum(p["estado"] == "Conciliado exacto" for p in pares) == 1
