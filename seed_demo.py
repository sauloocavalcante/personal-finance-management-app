"""Cria data/demo.db com dados 100% fictícios, relativos à data de hoje.

    python seed_demo.py
    FINANCAS_DB=data/demo.db streamlit run app.py

O banco real (data/financas.db) nunca é tocado.
"""

from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy import select

from db.models import (
    Cartao,
    Categoria,
    Conta,
    Fatura,
    Pessoa,
    RegraEstabelecimento,
    Reserva,
)
from db.session import RAIZ, criar_engine, criar_fabrica, migrar
from services import cadastros, faturas, gastos, pessoas, recorrencias, saldo
from services.faturas import data_no_mes, somar_meses

DESTINO = RAIZ / "data" / "demo.db"
MESES_DE_HISTORICO = 6


def popular(sessao, hoje: date) -> None:
    cadastros.criar_dados_iniciais(sessao)
    mercado = Categoria(nome="Mercado", orcamento_mensal=80000)
    transporte = Categoria(nome="Transporte", orcamento_mensal=25000)
    lazer = Categoria(nome="Lazer", orcamento_mensal=20000)
    casa = Categoria(nome="Casa")
    eletronicos = Categoria(nome="Eletrônicos")
    ana, bruno = Pessoa(nome="Ana (fictícia)"), Pessoa(nome="Bruno (fictício)")
    banco, caixinha = Conta(nome="Banco Exemplo"), Conta(nome="Caixinha")
    sessao.add_all(
        [mercado, transporte, lazer, casa, eletronicos, ana, bruno, banco, caixinha]
    )
    sessao.flush()
    sessao.add_all(
        [
            RegraEstabelecimento(
                padrao_texto="SUPERMERCADO MODELO", nome_amigavel="Supermercado",
                categoria_id=mercado.id,
            ),
            Reserva(nome="Viagem", valor=40000),
            Reserva(nome="Emergência", valor=100000),
        ]
    )
    sessao.commit()
    eu = gastos.id_de_quem_sou(sessao)
    nubank, mercado_pago = sessao.scalars(select(Cartao).order_by(Cartao.id)).all()
    inicio = somar_meses(hoje.replace(day=1), -MESES_DE_HISTORICO)

    def comprar(**campos):
        if campos["data_compra"] <= hoje:  # nada de compras no futuro
            gastos.criar_compra(sessao, hoje=hoje, **campos)

    for n in range(MESES_DE_HISTORICO + 1):
        mes = somar_meses(inicio, n)

        def dia(numero):
            return data_no_mes(mes, numero)

        comprar(metodo="credito", cartao_id=nubank.id, data_compra=dia(3), nome="Supermercado",
                categoria_id=mercado.id, valor_total=41230 + n * 1370,
                partes_de_outros={ana.id: 12000})
        comprar(metodo="pix", data_compra=dia(15), nome="Feira", categoria_id=mercado.id,
                valor_total=8500 + n * 200)
        comprar(metodo="credito", cartao_id=mercado_pago.id, data_compra=dia(8),
                nome="Aplicativo de corrida", categoria_id=transporte.id,
                valor_total=12990 + (n % 3) * 4100)
        comprar(metodo="debito", data_compra=dia(12), nome="Cinema", categoria_id=lazer.id,
                valor_total=5600)
        comprar(metodo="dinheiro", data_compra=dia(2), nome="Padaria", categoria_id=mercado.id,
                valor_total=2350)

    comprar(metodo="credito", cartao_id=nubank.id,
            data_compra=data_no_mes(somar_meses(inicio, 3), 5), nome="Notebook",
            categoria_id=eletronicos.id, valor_total=360000, num_parcelas=10,
            dinheiro_reservado=True)
    comprar(metodo="credito", cartao_id=mercado_pago.id,
            data_compra=data_no_mes(somar_meses(inicio, 4), 10), nome="Fone de ouvido",
            categoria_id=eletronicos.id, valor_total=47970, num_parcelas=3,
            partes_de_outros={bruno.id: 47970})

    for descricao, valor, vence, metodo, categoria in [
        ("Internet", 9990, 10, "boleto", casa),
        ("Streaming", 3990, 5, "credito", lazer),
        ("Academia", 8900, 20, "pix", lazer),
    ]:
        recorrencias.salvar(
            sessao, descricao=descricao, valor=valor, dia_vencimento=vence, metodo=metodo,
            pessoa_id=eu, categoria_id=categoria.id,
            cartao_id=nubank.id if metodo == "credito" else None, inicio=inicio, hoje=hoje,
        )

    # O que venceu há mais de alguns dias já foi pago.
    for item in gastos.pendentes(sessao):
        if item["vencimento"] < hoje - timedelta(days=3):
            gastos.marcar_pago(sessao, item["id"], item["vencimento"])
    antigas = sessao.scalars(
        select(Fatura).where(Fatura.data_vencimento < hoje - timedelta(days=3))
    ).all()
    for fatura in antigas:
        faturas.marcar_paga(sessao, fatura.id, fatura.data_vencimento, hoje=hoje)

    # Ana paga quase tudo; Bruno ainda não pagou nada.
    devido = next(p for p in pessoas.a_receber(sessao, hoje) if p["pessoa_id"] == ana.id)
    if devido["saldo"] > 12000:
        pessoas.registrar_reembolso(
            sessao, pessoa_id=ana.id, data=hoje - timedelta(days=4),
            valor=devido["saldo"] - 12000, conta_id=banco.id,
        )

    for semanas, no_banco, guardado in [(12, 310000, 80000), (8, 355000, 100000),
                                        (4, 298000, 130000), (0, 420000, 150000)]:
        quando = datetime.combine(hoje, datetime.min.time()) - timedelta(weeks=semanas)
        saldo.registrar(sessao, banco.id, no_banco, quando)
        saldo.registrar(sessao, caixinha.id, guardado, quando)


def criar_demo(destino: Path = DESTINO, hoje: date | None = None) -> Path:
    if destino.name == "financas.db":
        raise SystemExit("Recusado: este é o nome do banco real.")
    destino.unlink(missing_ok=True)
    engine = criar_engine(destino)
    migrar(engine)
    with criar_fabrica(engine)() as sessao:
        popular(sessao, hoje or date.today())
    engine.dispose()
    return destino


if __name__ == "__main__":
    print(f"Banco de demonstração criado em {criar_demo()}")
    print("Abra com: FINANCAS_DB=data/demo.db streamlit run app.py")
