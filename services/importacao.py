"""Importação do CSV de fatura do Nubank (colunas date,title,amount).

Cada linha importada deixa uma "chave" no lançamento. Reimportar compara a
quantidade de linhas iguais no arquivo com a de chaves já gravadas, então duas
compras idênticas continuam sendo duas, e nada é duplicado.
"""

import io
import re
import unicodedata
from collections import Counter
from datetime import date, datetime
from decimal import Decimal

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from db.models import (
    Cartao,
    Compra,
    Fatura,
    Importacao,
    Lancamento,
    Pessoa,
    Rateio,
    RegraEstabelecimento,
)
from services import faturas, gastos
from services.faturas import garantir_fatura, somar_meses
from services.formatacao import para_centavos

# "Loja - Parcela 2/3" ou "Loja Parcela 2/3"
PARCELA = re.compile(r"^(.*?)\s*(?:-\s*)?parcela\s+(\d+)\s*/\s*(\d+)\s*$", re.IGNORECASE)
PAGAMENTOS = ("pagamento recebido", "pagamento de fatura", "pagamento efetuado")
SALDOS_ANTERIORES = (
    "valor pendente do mes anterior",
    "saldo pendente do mes anterior",
    "saldo anterior",
    "saldo da fatura anterior",
    "saldo do mes anterior",
)


class ErroImportacao(ValueError):
    """Erro com mensagem pronta para mostrar ao usuário."""


def normalizar(texto: str) -> str:
    """Minúsculas, sem acentos e sem espaços repetidos, para comparar nomes."""
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(sem_acento.lower().split())


# --- leitura do arquivo ---
def _valor(texto: str) -> int:
    texto = texto.strip()
    if re.fullmatch(r"-?\d+(\.\d{1,2})?", texto):  # 1234.56
        return int(Decimal(texto) * 100)
    return para_centavos(texto)  # 1.234,56


def _data(texto: str) -> date:
    for formato in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(texto.strip(), formato).date()
        except ValueError:
            pass
    raise ValueError(f"data inválida: {texto!r}")


def ler_csv(conteudo: bytes) -> list[dict]:
    try:
        tabela = pd.read_csv(
            io.BytesIO(conteudo), dtype=str, keep_default_na=False, encoding="utf-8-sig"
        )
    except (UnicodeDecodeError, pd.errors.ParserError, pd.errors.EmptyDataError) as erro:
        raise ErroImportacao("Não consegui ler o arquivo como CSV em UTF-8.") from erro
    if not {"date", "title", "amount"} <= set(tabela.columns):
        raise ErroImportacao("O CSV do Nubank precisa ter as colunas date, title e amount.")

    linhas = []
    for numero, registro in enumerate(tabela.to_dict("records"), start=2):
        try:
            data, valor = _data(registro["date"]), _valor(registro["amount"])
        except ValueError as erro:
            raise ErroImportacao(f"Linha {numero}: {erro}") from erro
        titulo = " ".join(registro["title"].split())
        if not titulo or not valor:
            continue
        base, parcela, total = titulo, 1, 1
        if achado := PARCELA.match(titulo):
            numero_parcela, quantidade = int(achado[2]), int(achado[3])
            if achado[1] and 1 <= numero_parcela <= quantidade:
                base, parcela, total = achado[1], numero_parcela, quantidade
        linhas.append(
            {
                "data": data,
                "titulo": titulo,
                "base": base,
                "parcela": parcela,
                "total_parcelas": total,
                "valor": valor,
                "chave": f"{data.isoformat()}|{titulo}|{valor}",
            }
        )
    return linhas


# --- prévia ---
def _distancia(a: date, b: date) -> int:
    """Quantos meses de a até b."""
    return (b.year - a.year) * 12 + b.month - a.month


def _regra(regras: list, texto: str) -> RegraEstabelecimento | None:
    """A regra com o padrão mais longo contido no texto."""
    achadas = [r for r in regras if normalizar(r.padrao_texto) in normalizar(texto)]
    return max(achadas, key=lambda r: len(r.padrao_texto), default=None)


def _mesmo_nome(compra: Compra, linha: dict, regra) -> bool:
    nomes = {normalizar(linha["base"])}
    if regra:
        nomes.add(normalizar(regra.nome_amigavel))
    original = PARCELA.match(compra.descricao_original)
    atuais = {
        normalizar(compra.nome),
        normalizar(original[1] if original else compra.descricao_original),
    }
    return bool(nomes & atuais)


def _parecido(compra: Compra, linha: dict, regra) -> bool:
    nome, titulo = normalizar(compra.nome), normalizar(linha["base"])
    return _mesmo_nome(compra, linha, regra) or nome in titulo or titulo in nome


class _Conciliador:
    """Procura, no que já está lançado, o que cada linha do arquivo representa."""

    def __init__(self, sessao: Session, cartao_id: int, mes: date):
        self.mes = mes
        consulta = (
            select(Lancamento, Compra, Fatura.mes_referencia)
            .join(Compra, Lancamento.compra_id == Compra.id)
            .join(Fatura, Lancamento.fatura_id == Fatura.id)
            .where(Compra.cartao_id == cartao_id)
            .order_by(Lancamento.parcela_numero, Lancamento.id)
        )
        self.todos = sessao.execute(consulta).all()
        self.importadas = Counter(
            lanc.chave_importacao for lanc, _, _ in self.todos if lanc.chave_importacao
        )
        self.usados: set = set()

    def _livres(self):
        for lanc, compra, mes in self.todos:
            if not lanc.chave_importacao and lanc.id not in self.usados:
                yield lanc, compra, mes

    def parcela_existente(self, linha, regra):
        tolerancia = max(5, linha["total_parcelas"])  # centavos
        candidatos = [
            (not _mesmo_nome(c, linha, regra), abs(_distancia(m, self.mes)),
             abs(l.valor - linha["valor"]), l.id, l, c)
            for l, c, m in self._livres()
            if c.num_parcelas == linha["total_parcelas"]
            and l.parcela_numero == linha["parcela"]
            and abs(_distancia(m, self.mes)) <= 1
            and abs(l.valor - linha["valor"]) <= tolerancia
        ]
        if not candidatos:
            return None
        nome_diferente, *_, lanc, compra = min(candidatos, key=lambda c: c[:4])
        self.usados.add(lanc.id)
        return lanc, compra, not nome_diferente

    def parcela_anterior(self, linha, regra):
        """Compra cadastrada a partir de parcela posterior à do arquivo."""
        primeiras = {}
        for lanc, compra, mes in self.todos:
            if compra.id not in primeiras or lanc.parcela_numero < primeiras[compra.id][0].parcela_numero:
                primeiras[compra.id] = (lanc, compra, mes)
        for lanc, compra, mes in primeiras.values():
            falta = lanc.parcela_numero - linha["parcela"]
            marca = (compra.id, linha["parcela"])
            if (
                falta > 0 and marca not in self.usados
                and compra.num_parcelas == linha["total_parcelas"]
                and _mesmo_nome(compra, linha, regra)
                and abs(lanc.valor - linha["valor"]) <= max(5, compra.num_parcelas)
                and abs(_distancia(somar_meses(mes, -falta), self.mes)) <= 1
            ):
                self.usados.add(marca)
                return compra
        return None

    def parcela_seguinte(self, linha, regra):
        """Compra cuja parcela anterior já existe, mas esta ainda não foi lançada."""
        candidatos = []
        for lanc, compra, mes in self.todos:
            distancia = linha["parcela"] - lanc.parcela_numero
            marca = (compra.id, linha["parcela"])
            if (
                distancia > 0 and marca not in self.usados
                and compra.num_parcelas == linha["total_parcelas"]
                and _mesmo_nome(compra, linha, regra)
                and abs(lanc.valor - linha["valor"]) <= max(5, compra.num_parcelas)
                and abs(_distancia(somar_meses(mes, distancia), self.mes)) <= 1
            ):
                candidatos.append((distancia, compra.id, compra))
        if not candidatos:
            return None
        _, compra_id, compra = min(candidatos)
        self.usados.add((compra_id, linha["parcela"]))
        return compra

    def a_vista(self, linha, regra):
        """Conta fixa já lançada ou compra digitada à mão antes da importação."""
        candidatos = []
        for lanc, compra, mes in self._livres():
            dias = abs((compra.data_compra - linha["data"]).days)
            if compra.num_parcelas != 1 or compra.importacao_id:
                continue
            if compra.recorrencia_id:  # o valor pode variar; o nome precisa bater
                serve = (
                    dias <= 7
                    and abs(_distancia(mes, self.mes)) <= 1
                    and (lanc.valor > 0) == (linha["valor"] > 0)
                    and _parecido(compra, linha, regra)
                )
            else:
                serve = dias <= 3 and lanc.valor == linha["valor"]
            if serve:
                ordem = (not _parecido(compra, linha, regra), dias, lanc.id)
                candidatos.append((ordem, lanc, compra))
        if not candidatos:
            return None
        _, lanc, compra = min(candidatos, key=lambda c: c[0])
        self.usados.add(lanc.id)
        return lanc, compra


def previa(sessao: Session, cartao_id: int, mes: date, conteudo: bytes) -> list[dict]:
    """O que será feito com cada linha, sem gravar nada.

    tipo: novo, vincular, anterior (parcela que faltava), ja_importada, pagamento, saldo_anterior.
    """
    regras = list(sessao.scalars(select(RegraEstabelecimento)))
    conciliador = _Conciliador(sessao, cartao_id, mes)
    vistas: Counter = Counter()
    resultado = []
    for indice, linha in enumerate(ler_csv(conteudo)):
        regra = _regra(regras, linha["base"])
        item = {
            **linha,
            "indice": indice,
            "tipo": "novo",
            "situacao": "Nova",
            "acao": "criar",
            "lancamento_id": None,
            "compra_id": None,
            "nome": regra.nome_amigavel if regra else linha["base"],
            "categoria_id": regra.categoria_id if regra else None,
            "tem_regra": regra is not None,
        }
        resultado.append(item)

        titulo_normalizado = normalizar(linha["titulo"])
        if titulo_normalizado.startswith(PAGAMENTOS):
            item.update(tipo="pagamento", situacao="Pagamento de fatura", acao="ignorar")
            continue
        if any(titulo_normalizado == padrao or titulo_normalizado.startswith(padrao + " ") for padrao in SALDOS_ANTERIORES):
            item.update(tipo="saldo_anterior", situacao="Saldo da fatura anterior", acao="ignorar")
            continue
        vistas[linha["chave"]] += 1
        if vistas[linha["chave"]] <= conciliador.importadas[linha["chave"]]:
            item.update(tipo="ja_importada", situacao="Já importada", acao="ignorar")
            continue

        achado = None
        if linha["total_parcelas"] > 1:
            if existente := conciliador.parcela_existente(linha, regra):
                lanc, compra, mesmo_nome = existente
                achado = (lanc, compra)
                situacao = (
                    "Parcela já lançada" if mesmo_nome else f"Possível duplicata: {compra.nome}"
                )
            elif compra := conciliador.parcela_anterior(linha, regra):
                item.update(
                    tipo="anterior", situacao="Parcela anterior de compra já lançada",
                    acao="vincular", compra_id=compra.id,
                    nome=compra.nome, categoria_id=compra.categoria_id,
                )
            elif compra := conciliador.parcela_seguinte(linha, regra):
                item.update(
                    tipo="seguinte", situacao="Próxima parcela de compra já lançada",
                    acao="vincular", compra_id=compra.id,
                    nome=compra.nome, categoria_id=compra.categoria_id,
                )
        elif achado := conciliador.a_vista(linha, regra):
            compra = achado[1]
            situacao = (
                "Conta fixa já lançada" if compra.recorrencia_id
                else f"Possível duplicata: {compra.nome}"
            )
        if achado:
            lanc, compra = achado
            item.update(
                tipo="vincular", situacao=situacao, acao="vincular",
                lancamento_id=lanc.id, compra_id=compra.id,
                nome=compra.nome, categoria_id=compra.categoria_id,
            )
    return resultado


# --- gravação ---
def _salvar_regra(sessao: Session, padrao: str, nome: str, categoria_id: int | None) -> None:
    regra = sessao.scalar(
        select(RegraEstabelecimento).where(RegraEstabelecimento.padrao_texto == padrao)
    )
    if not regra:
        regra = RegraEstabelecimento(padrao_texto=padrao)
        sessao.add(regra)
    regra.nome_amigavel, regra.categoria_id = nome, categoria_id
    sessao.flush()


def _criar(sessao, item, decisao, cartao_id, mes, importacao_id) -> None:
    valor = item["valor"]
    quantidade = item["total_parcelas"] - item["parcela"] + 1
    outros = {}
    pessoa_id = decisao.get("pessoa_id")
    if pessoa_id and not sessao.get_one(Pessoa, pessoa_id).sou_eu:
        parte = decisao.get("parte")
        parte = abs(valor) if parte is None else abs(parte)
        if parte > abs(valor):
            raise ErroImportacao(f"{item['titulo']}: a parte da pessoa é maior que o valor.")
        outros = {pessoa_id: parte * quantidade * (1 if valor > 0 else -1)}
    primeira = item["parcela"] == 1
    compra = gastos.criar_compra(
        sessao,
        metodo="credito",
        cartao_id=cartao_id,
        data_compra=item["data"],
        nome=decisao["nome"],
        descricao=decisao.get("descricao"),
        categoria_id=decisao.get("categoria_id"),
        descricao_original=item["titulo"],
        num_parcelas=item["total_parcelas"],
        parcela_inicial=item["parcela"],
        valor_total=valor * item["total_parcelas"] if primeira else None,
        valor_parcela=None if primeira else valor,
        partes_de_outros=outros,
        mes_primeira=mes,
        importacao_id=importacao_id,
        commit=False,
    )
    lancamento = sessao.scalars(
        select(Lancamento).where(
            Lancamento.compra_id == compra.id, Lancamento.parcela_numero == item["parcela"]
        )
    ).one()
    lancamento.chave_importacao = item["chave"]


def _vincular(sessao, item, decisao, cartao: Cartao, mes: date, importacao_id: int) -> None:
    """Confirma um lançamento existente: o valor e a fatura passam a ser os do banco."""
    lancamento = sessao.get_one(Lancamento, item["lancamento_id"])
    compra = sessao.get_one(Compra, lancamento.compra_id)
    atual = sessao.get_one(Fatura, lancamento.fatura_id).mes_referencia
    if deslocamento := _distancia(atual, mes):
        # Esta parcela e as seguintes ainda não importadas andam juntas.
        seguintes = sessao.execute(
            select(Lancamento, Fatura.mes_referencia)
            .join(Fatura, Lancamento.fatura_id == Fatura.id)
            .where(
                Lancamento.compra_id == compra.id,
                Lancamento.parcela_numero >= lancamento.parcela_numero,
                Lancamento.chave_importacao.is_(None),
            )
        ).all()
        for outro, mes_dele in seguintes:
            destino = garantir_fatura(sessao, cartao, somar_meses(mes_dele, deslocamento))
            outro.fatura_id = destino.id
            outro.data_vencimento = destino.data_vencimento
            outro.pago_em = destino.paga_em
    gastos.ajustar_valor(sessao, lancamento, item["valor"])
    lancamento.chave_importacao = item["chave"]
    lancamento.fatura_manual = True
    compra.importacao_id = importacao_id
    compra.descricao_original = item["titulo"]
    compra.descricao = (decisao.get("descricao") or "").strip() or None
    if compra.num_parcelas == 1:
        compra.data_compra = item["data"]


def _acrescentar_parcela(sessao, item, decisao, cartao: Cartao, mes: date, anterior: bool) -> None:
    compra = sessao.get_one(Compra, item["compra_id"])
    compra.descricao = (decisao.get("descricao") or "").strip() or None
    consulta_modelo = select(Lancamento).where(Lancamento.compra_id == compra.id)
    if anterior:
        consulta_modelo = consulta_modelo.where(Lancamento.parcela_numero > item["parcela"])
        consulta_modelo = consulta_modelo.order_by(Lancamento.parcela_numero.asc())
    else:
        consulta_modelo = consulta_modelo.where(Lancamento.parcela_numero < item["parcela"])
        consulta_modelo = consulta_modelo.order_by(Lancamento.parcela_numero.desc())
    modelo = sessao.scalars(consulta_modelo).first()
    if modelo is None:
        raise ErroImportacao(f"{item['titulo']}: não encontrei uma parcela para copiar o rateio.")
    fatura = garantir_fatura(sessao, cartao, mes)
    lancamento = Lancamento(
        compra_id=compra.id,
        parcela_numero=item["parcela"],
        valor=item["valor"],
        fatura_id=fatura.id,
        data_vencimento=fatura.data_vencimento,
        pago_em=fatura.paga_em,
        fatura_manual=True,
        chave_importacao=item["chave"],
    )
    sessao.add(lancamento)
    sessao.flush()
    pesos = {
        r.pessoa_id: abs(r.valor)
        for r in sessao.scalars(select(Rateio).where(Rateio.lancamento_id == modelo.id))
    }
    sinal = -1 if item["valor"] < 0 else 1
    partes = gastos.repartir(abs(item["valor"]), pesos)
    sessao.add_all(
        Rateio(lancamento_id=lancamento.id, pessoa_id=p, valor=sinal * v)
        for p, v in partes.items()
        if v
    )
    compra.valor_total += item["valor"]


def importar(
    sessao: Session,
    *,
    cartao_id: int,
    mes: date,
    arquivo: str,
    conteudo: bytes,
    decisoes: dict[int, dict] | None = None,
    paga_em: date | None = None,
    hoje: date | None = None,
) -> dict[str, int]:
    """Grava a prévia. decisoes: {indice: {acao, nome, categoria_id, pessoa_id,
    parte, salvar_regra}}. Sem decisão, vale a sugestão. Tudo ou nada.

    Ao vincular, nome, categoria e divisão que você já tinha são mantidos.
    """
    decisoes = decisoes or {}
    contagem = {"criadas": 0, "vinculadas": 0, "ignoradas": 0}
    try:
        cartao = sessao.get_one(Cartao, cartao_id)
        linhas = previa(sessao, cartao_id, mes, conteudo)
        registro = Importacao(arquivo=arquivo, cartao_id=cartao_id, data_hora=datetime.now())
        sessao.add(registro)
        sessao.flush()

        for item in linhas:
            decisao = {**item, **decisoes.get(item["indice"], {})}
            acao = decisao["acao"]
            if item["tipo"] in ("pagamento", "saldo_anterior", "ja_importada") or acao == "ignorar":
                contagem["ignoradas"] += 1
                continue
            if not (decisao.get("nome") or "").strip():
                raise ErroImportacao(f"{item['titulo']}: informe o nome.")
            if acao == "vincular":
                if item["tipo"] == "vincular":
                    _vincular(sessao, item, decisao, cartao, mes, registro.id)
                elif item["tipo"] == "anterior":
                    _acrescentar_parcela(sessao, item, decisao, cartao, mes, anterior=True)
                elif item["tipo"] == "seguinte":
                    _acrescentar_parcela(sessao, item, decisao, cartao, mes, anterior=False)
                else:
                    raise ErroImportacao(f"{item['titulo']}: não há o que vincular.")
                contagem["vinculadas"] += 1
            else:
                _criar(sessao, decisao, decisao, cartao_id, mes, registro.id)
                contagem["criadas"] += 1
            if decisao.get("salvar_regra"):
                _salvar_regra(
                    sessao, item["base"], decisao["nome"].strip(), decisao.get("categoria_id")
                )

        if not contagem["criadas"] + contagem["vinculadas"]:
            sessao.delete(registro)
        if paga_em:
            fatura = garantir_fatura(sessao, cartao, mes)
            faturas.marcar_paga(sessao, fatura.id, paga_em, hoje=hoje)  # faz o commit
        sessao.commit()
    except Exception:
        sessao.rollback()
        raise
    return contagem
