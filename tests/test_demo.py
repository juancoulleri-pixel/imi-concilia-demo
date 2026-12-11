from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from decimal import Decimal
from core import (leer_pdf, leer_libro_xlsx, conciliar, comprobar_cuentas,
                  saldos_extracto, money, fecha)
from generar_demo import crear_casos
from reportes import exportar_pdf, exportar_xlsx, preparar_hojas
from collections import Counter
from io import BytesIO
from openpyxl import load_workbook

def test_parseos():
    assert money("$ -1.775,00") == Decimal("-1775.00")
    assert fecha("05/05/2026").isoformat() == "2026-05-05"

def test_casos_y_reportes():
    ejemplos = crear_casos()
    assert len(ejemplos) == 5
    esperado = [
        {"Conciliado exacto":6},
        {"Conciliado exacto":3, "Revisar fecha":1, "Revisar importe":1,
         "Pendiente banco":1, "Pendiente libro":1},
        {"Conciliado exacto":3, "Revisar importe":1, "Pendiente banco":1,
         "Pendiente libro":1},
        None,  # Caso 4 bloqueado por cuenta diferente.
        {"Conciliado exacto":1, "Pendiente banco":1, "Pendiente libro":2},
    ]
    for idx, (_, (pdf, xlsx)) in enumerate(ejemplos.items()):
        banco, mb = leer_pdf(pdf)
        libro, ml = leer_libro_xlsx(xlsx)
        valido, _ = comprobar_cuentas(mb, ml)
        if idx == 3:
            assert not valido
            continue
        assert valido
        assert ml["saldo_coherente"]
        assert saldos_extracto(banco)[2] == []
        pares = conciliar(banco, libro)
        assert dict(Counter(x["estado"] for x in pares)) == esperado[idx]
        meta = {"banco":"Banco de Corrientes","periodo":"05/2026",
                "cuenta_oculta":"****0000","extracto":"demo.pdf","libro":"demo.xlsx"}
        xb = exportar_xlsx(preparar_hojas(pares, {}, meta))
        assert load_workbook(BytesIO(xb)).sheetnames == ["Resumen","Movimientos","Por_revisar"]
        pb = exportar_pdf(pares, {}, meta)
        assert pb.startswith(b"%PDF")
