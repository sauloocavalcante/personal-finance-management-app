"""Exportação para CSV.

O zip traz gastos.csv, legível em planilha (R$ com vírgula, datas dd/mm/aaaa),
e tabelas/*.csv, cópia fiel do banco (centavos inteiros e datas ISO).
"""

import io
import zipfile

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from db.models import Base, Cartao, Categoria, Compra, Lancamento, Pessoa, Rateio


def _texto_seguro(texto: str) -> str:
    """Impede que a planilha interprete um nome como fórmula."""
    return f"'{texto}" if texto.startswith(("=", "+", "-", "@")) else texto


def _decimal(centavos: int) -> str:
    sinal = "-" if centavos < 0 else ""
    reais, resto = divmod(abs(centavos), 100)
    return f"{sinal}{reais},{resto:02d}"


def _gastos(sessao: Session) -> pd.DataFrame:
    """Uma linha por parte do rateio."""
    consulta = (
        select(Rateio.valor, Lancamento, Compra, Pessoa.nome, Categoria.nome, Cartao.nome)
        .join(Lancamento, Rateio.lancamento_id == Lancamento.id)
        .join(Compra, Lancamento.compra_id == Compra.id)
        .join(Pessoa, Rateio.pessoa_id == Pessoa.id)
        .outerjoin(Categoria, Compra.categoria_id == Categoria.id)
        .outerjoin(Cartao, Compra.cartao_id == Cartao.id)
        .order_by(Compra.data_compra, Lancamento.id)
    )
    linhas = [
        {
            "data_compra": f"{compra.data_compra:%d/%m/%Y}",
            "vencimento": f"{lanc.data_vencimento:%d/%m/%Y}",
            "pago_em": f"{lanc.pago_em:%d/%m/%Y}" if lanc.pago_em else "",
            "nome": _texto_seguro(compra.nome),
            "categoria": _texto_seguro(categoria or ""),
            "metodo": compra.metodo,
            "cartao": _texto_seguro(cartao or ""),
            "parcela": f"{lanc.parcela_numero} de {compra.num_parcelas}",
            "pessoa": _texto_seguro(pessoa),
            "valor": _decimal(valor),
        }
        for valor, lanc, compra, pessoa, categoria, cartao in sessao.execute(consulta)
    ]
    colunas = [
        "data_compra", "vencimento", "pago_em", "nome", "categoria",
        "metodo", "cartao", "parcela", "pessoa", "valor",
    ]
    return pd.DataFrame(linhas, columns=colunas)


def exportar_zip(sessao: Session) -> bytes:
    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, "w", zipfile.ZIP_DEFLATED) as pacote:
        # ";" e BOM: abre direto em planilhas configuradas em português.
        texto = _gastos(sessao).to_csv(index=False, sep=";")
        pacote.writestr("gastos.csv", texto.encode("utf-8-sig"))
        for tabela in Base.metadata.sorted_tables:
            resultado = sessao.execute(select(tabela))
            dados = pd.DataFrame(resultado.all(), columns=list(resultado.keys()), dtype=object)
            pacote.writestr(f"tabelas/{tabela.name}.csv", dados.to_csv(index=False))
    return memoria.getvalue()
