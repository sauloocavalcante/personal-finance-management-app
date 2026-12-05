"""Conversão entre centavos (int) e o texto que aparece na tela."""

import re
from datetime import date
from decimal import Decimal

# Aceita "1234", "1234,5", "1.234,56", "-R$ 10,00"
_VALOR = re.compile(r"^(-?)(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{1,2}))?$")


def formatar_reais(centavos: int) -> str:
    sinal = "-" if centavos < 0 else ""
    reais, resto = divmod(abs(centavos), 100)
    milhar = f"{reais:,}".replace(",", ".")
    return f"{sinal}R$ {milhar},{resto:02d}"


def para_centavos(texto: str) -> int:
    """Converte um valor em formato brasileiro para centavos, sem usar float."""
    limpo = texto.replace("R$", "").replace(" ", "").replace(" ", "")
    achado = _VALOR.match(limpo)
    if not achado:
        raise ValueError(f"Valor inválido: {texto!r}. Use o formato 1.234,56.")
    sinal, reais, decimais = achado.groups()
    valor = Decimal(f"{reais.replace('.', '')}.{decimais or '0'}")
    return int(valor * 100) * (-1 if sinal else 1)


def formatar_data(data: date) -> str:
    return data.strftime("%d/%m/%Y")
