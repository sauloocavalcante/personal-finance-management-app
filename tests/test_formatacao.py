import pytest

from services.formatacao import formatar_reais, para_centavos


@pytest.mark.parametrize(
    "centavos, texto",
    [(0, "R$ 0,00"), (5, "R$ 0,05"), (123456, "R$ 1.234,56"), (-2059, "-R$ 20,59")],
)
def test_ida_e_volta(centavos, texto):
    assert formatar_reais(centavos) == texto
    assert para_centavos(texto) == centavos


@pytest.mark.parametrize("texto, centavos", [("1701,44", 170144), ("15", 1500), ("0,5", 50)])
def test_entradas_digitadas(texto, centavos):
    assert para_centavos(texto) == centavos


# "10.50" é recusado: com ponto decimal o valor ficaria ambíguo.
@pytest.mark.parametrize("texto", ["", "abc", "10.50", "1,234", "1.23,00"])
def test_recusa_valor_invalido(texto):
    with pytest.raises(ValueError):
        para_centavos(texto)
