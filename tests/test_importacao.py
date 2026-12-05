"""Os CSVs aqui são fictícios, no formato date,title,amount."""

from datetime import date

import pytest
from sqlalchemy import select

from db.models import Categoria, Compra, Lancamento, Pessoa, Rateio, RegraEstabelecimento
from services import cadastros, faturas, gastos, importacao, recorrencias
from services.importacao import ErroImportacao

DEZ, JAN = date(2026, 12, 1), date(2027, 1, 1)
NUBANK = 1


@pytest.fixture
def banco(sessao):
    cadastros.criar_dados_iniciais(sessao)
    sessao.add_all([Pessoa(nome="Mãe"), Categoria(nome="Mercado")])
    sessao.commit()
    return sessao


def csv(*linhas) -> bytes:
    return "\n".join(["date,title,amount", *linhas]).encode()


def importar(sessao, conteudo, mes=DEZ, **campos):
    return importacao.importar(
        sessao, cartao_id=NUBANK, mes=mes, arquivo="f.csv", conteudo=conteudo, **campos
    )


def previa(sessao, conteudo, mes=DEZ):
    return importacao.previa(sessao, NUBANK, mes, conteudo)


def lancamentos(sessao):
    consulta = select(Lancamento).order_by(Lancamento.compra_id, Lancamento.parcela_numero)
    return list(sessao.scalars(consulta))


def compras(sessao):
    return list(sessao.scalars(select(Compra).order_by(Compra.id)))


def comprar(sessao, **campos):
    dados = dict(metodo="credito", cartao_id=NUBANK, data_compra=date(2026, 11, 10), nome="Loja")
    return gastos.criar_compra(sessao, **{**dados, **campos})


# --- leitura ---
def test_leitura_dos_formatos():
    linhas = importacao.ler_csv(
        csv("2026-11-10,Loja - Parcela 2/3,50.5", '11/11/2026,"Outra, Ltda","1.234,56"')
    )
    assert (linhas[0]["base"], linhas[0]["parcela"], linhas[0]["total_parcelas"]) == ("Loja", 2, 3)
    assert [x["valor"] for x in linhas] == [5050, 123456]


@pytest.mark.parametrize(
    "conteudo",
    [b"data;valor", b"", csv("ontem,Loja,1.00"), csv("2026-11-10,Loja,abc")],
)
def test_arquivo_invalido(conteudo):
    with pytest.raises(ErroImportacao):
        importacao.ler_csv(conteudo)


# --- duplicação ---
def test_reimportar_nao_duplica_e_linhas_iguais_sao_duas_compras(banco):
    arquivo = csv("2026-11-10,Padaria,10.00", "2026-11-10,Padaria,10.00")
    assert importar(banco, arquivo)["criadas"] == 2
    assert importar(banco, arquivo) == {"criadas": 0, "vinculadas": 0, "ignoradas": 2}
    assert len(compras(banco)) == 2
    # arquivo atualizado com uma terceira linha igual: só ela entra
    maior = csv(*["2026-11-10,Padaria,10.00"] * 3)
    assert importar(banco, maior)["criadas"] == 1


def test_mes_escolhido_define_a_fatura(banco):
    importar(banco, csv("2026-11-30,Loja,10.00"), mes=DEZ)
    assert lancamentos(banco)[0].data_vencimento == DEZ


def test_pagamento_ignorado_e_estorno_negativo(banco):
    arquivo = csv("2026-11-01,Pagamento recebido,-500.00", "2026-11-02,Estorno Loja,-20.00")
    assert importar(banco, arquivo) == {"criadas": 1, "vinculadas": 0, "ignoradas": 1}
    assert [x.valor for x in lancamentos(banco)] == [-2000]


# --- parcelas ---
def test_parcelas_das_faturas_seguintes_se_ligam(banco):
    importar(banco, csv("2026-11-10,Loja - Parcela 1/3,33.34"))
    assert [(x.parcela_numero, x.data_vencimento) for x in lancamentos(banco)] == [(1, DEZ)]
    janeiro = csv("2026-12-10,Loja - Parcela 2/3,33.33")
    assert importar(banco, janeiro, mes=JAN)["vinculadas"] == 1
    assert len(compras(banco)) == 1
    assert [(x.parcela_numero, x.valor) for x in lancamentos(banco)] == [(1, 3334), (2, 3333)]
    assert importar(banco, janeiro, mes=JAN)["vinculadas"] == 0


def test_importar_parcelas_uma_por_vez_sem_gerar_as_proximas(banco):
    importar(banco, csv("2026-11-10,Loja - Parcela 1/3,33.34"))
    assert [(x.parcela_numero, x.valor) for x in lancamentos(banco)] == [(1, 3334)]
    importar(banco, csv("2026-12-10,Loja - Parcela 2/3,33.33"), mes=JAN)
    assert [(x.parcela_numero, x.valor) for x in lancamentos(banco)] == [(1, 3334), (2, 3333)]
    importar(banco, csv("2027-01-10,Loja - Parcela 3/3,33.33"), mes=date(2027, 2, 1))
    assert [(x.parcela_numero, x.valor) for x in lancamentos(banco)] == [
        (1, 3334), (2, 3333), (3, 3333),
    ]
    assert len(compras(banco)) == 1 and compras(banco)[0].valor_total == 10000


def test_comecando_no_meio_e_depois_o_arquivo_anterior(banco):
    importar(banco, csv("2026-12-10,Loja - Parcela 2/3,30.00"), mes=JAN)
    assert [x.parcela_numero for x in lancamentos(banco)] == [2]
    importar(banco, csv("2026-11-10,Loja - Parcela 1/3,30.00"), mes=DEZ)
    assert len(compras(banco)) == 1
    assert [x.parcela_numero for x in lancamentos(banco)] == [1, 2]
    assert compras(banco)[0].valor_total == 6000


def test_liga_compra_manual_e_mantem_a_divisao(banco):
    comprar(banco, valor_total=9000, num_parcelas=3, partes_de_outros={2: 9000})
    resultado = importar(banco, csv("2026-11-10,LOJA - Parcela 1/3,30.01"))
    assert resultado["vinculadas"] == 1
    assert len(compras(banco)) == 1
    primeiro = lancamentos(banco)[0]
    assert primeiro.valor == 3001
    rateio = banco.scalars(select(Rateio).where(Rateio.lancamento_id == primeiro.id)).one()
    assert (rateio.pessoa_id, rateio.valor) == (2, 3001)


def test_nome_diferente_vira_possivel_duplicata(banco):
    comprar(banco, nome="Notebook", valor_total=9000, num_parcelas=3)
    item = previa(banco, csv("2026-11-10,Amazon - Parcela 1/3,30.00"))[0]
    assert (item["tipo"], item["situacao"]) == ("vincular", "Possível duplicata: Notebook")
    # você pode discordar e criar outra
    importar(banco, csv("2026-11-10,Amazon - Parcela 1/3,30.00"), decisoes={0: {"acao": "criar"}})
    assert len(compras(banco)) == 2


def test_compra_repetida_meses_depois_nao_se_confunde(banco):
    comprar(banco, data_compra=date(2026, 5, 10), valor_total=9000, num_parcelas=3)
    item = previa(banco, csv("2026-11-10,Loja - Parcela 1/3,30.00"))[0]
    assert item["tipo"] == "novo"


# --- conciliação à vista ---
def test_compra_digitada_antes_nao_duplica(banco):
    comprar(banco, nome="Padaria do Zé", valor_total=1250)
    importar(banco, csv("2026-11-11,PADARIA XYZ,12.50"))
    assert [c.nome for c in compras(banco)] == ["Padaria do Zé"]


def test_conta_fixa_no_cartao_recebe_o_valor_do_banco(banco):
    recorrencias.salvar(
        banco, descricao="Streaming", valor=3990, dia_vencimento=10, metodo="credito",
        cartao_id=NUBANK, pessoa_id=1, inicio=date(2026, 11, 1), hoje=date(2026, 11, 5),
    )
    antes = len(compras(banco))
    assert importar(banco, csv("2026-11-10,Streaming BR,44.90"))["vinculadas"] == 1
    assert len(compras(banco)) == antes
    assert lancamentos(banco)[0].valor == 4490


# --- regras, rateio, pagamento ---
def test_salva_e_aplica_regra(banco):
    importar(
        banco, csv("2026-11-10,MERC SILVA 123,10.00"),
        decisoes={0: {"nome": "Mercado", "categoria_id": 1, "salvar_regra": True}},
    )
    assert banco.scalars(select(RegraEstabelecimento)).one().padrao_texto == "MERC SILVA 123"
    item = previa(banco, csv("2026-11-12,Merc Silva 123,20.00"))[0]
    assert (item["nome"], item["categoria_id"], item["tem_regra"]) == ("Mercado", 1, True)


def test_rateio_na_previa_vale_para_a_parcela_importada(banco):
    importar(
        banco, csv("2026-11-10,Loja - Parcela 1/3,30.00"),
        decisoes={0: {"pessoa_id": 2, "parte": 1000}},
    )
    valores = [(r.pessoa_id, r.valor) for r in banco.scalars(select(Rateio))]
    assert sorted(valores) == [(1, 2000), (2, 1000)]


def test_erro_nao_grava_nada(banco):
    arquivo = csv("2026-11-10,A,10.00", "2026-11-10,B,10.00")
    with pytest.raises(ErroImportacao):
        importar(banco, arquivo, decisoes={1: {"pessoa_id": 2, "parte": 9999}})
    assert compras(banco) == []


def test_fatura_ja_paga(banco):
    importar(banco, csv("2026-10-10,Loja,10.00"), mes=date(2026, 11, 1),
             paga_em=date(2026, 11, 1), hoje=date(2026, 11, 28))
    assert lancamentos(banco)[0].pago_em == date(2026, 11, 1)
    assert faturas.obter_fatura(banco, NUBANK, date(2026, 11, 1)).paga_em



def test_descricao_livre_e_salva_na_importacao(banco):
    importar(
        banco,
        csv("2026-11-10,Mp *Izaias,5.00"),
        decisoes={0: {"descricao": "Água de coco"}},
    )
    assert compras(banco)[0].descricao == "Água de coco"


def test_saldo_anterior_e_pagamento_nao_entram_na_previa_nem_sao_importados(banco):
    arquivo = csv(
        "2026-12-01,Valor pendente do mês anterior,1055.02",
        "2026-12-02,Pagamento recebido,-1055.02",
        "2026-11-30,Shopee *Loja - Parcela 1/4,6.21",
        "2026-12-02,IOF por fatura atrasada,4.10",
        "2026-12-02,Multa por fatura atrasada,21.18",
    )
    itens = previa(banco, arquivo, mes=JAN)
    assert [item["tipo"] for item in itens] == [
        "saldo_anterior", "pagamento", "novo", "novo", "novo"
    ]
    assert importar(banco, arquivo, mes=JAN) == {
        "criadas": 3, "vinculadas": 0, "ignoradas": 2
    }
    assert [compra.descricao_original for compra in compras(banco)] == [
        "Shopee *Loja - Parcela 1/4",
        "IOF por fatura atrasada",
        "Multa por fatura atrasada",
    ]


@pytest.mark.parametrize(
    "titulo",
    [
        "Valor pendente do mês anterior",
        "Saldo pendente do mês anterior",
        "Saldo anterior",
        "Saldo da fatura anterior",
        "Saldo do mês anterior",
    ],
)
def test_variacoes_de_saldo_anterior_sao_identificadas(banco, titulo):
    item = previa(banco, csv(f"2026-12-01,{titulo},100.00"), mes=JAN)[0]
    assert item["tipo"] == "saldo_anterior"
    assert item["acao"] == "ignorar"
