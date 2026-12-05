"""Compras, parcelas, rateio e pagamentos fora do cartão. Valores em centavos."""

from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from db.models import METODOS, Cartao, Compra, Lancamento, Pessoa, Rateio
from services.faturas import data_no_mes, garantir_fatura, mes_da_compra, somar_meses


class ErroGasto(ValueError):
    """Erro com mensagem pronta para mostrar ao usuário."""


def dividir_parcelas(total: int, quantidade: int) -> list[int]:
    """A sobra de centavos vai na primeira parcela. Vale também para negativos."""
    sinal = -1 if total < 0 else 1
    base = abs(total) // quantidade
    primeira = abs(total) - base * (quantidade - 1)
    return [sinal * v for v in [primeira] + [base] * (quantidade - 1)]


def validar_rateio(total: int, rateio: dict[int, int]) -> dict[int, int]:
    """Confere a soma e descarta partes zeradas. rateio = {pessoa_id: centavos}."""
    limpo = {pessoa: valor for pessoa, valor in rateio.items() if valor}
    if sum(limpo.values()) != total:
        raise ErroGasto("A soma do rateio precisa ser igual ao valor.")
    if any((valor < 0) != (total < 0) for valor in limpo.values()):
        raise ErroGasto("Todas as partes do rateio precisam ter o mesmo sinal do valor.")
    return limpo


def repartir(valor: int, pesos: dict[int, int]) -> dict[int, int]:
    """Divide um valor na proporção dos pesos, sem perder centavos."""
    total_pesos = sum(pesos.values())
    contas = {p: divmod(peso * valor, total_pesos) for p, peso in pesos.items()}
    partes = {p: inteiro for p, (inteiro, _) in contas.items()}
    # Os centavos que sobraram vão para os maiores restos da divisão.
    sobra = valor - sum(partes.values())
    for pessoa in sorted(contas, key=lambda p: contas[p][1], reverse=True)[:sobra]:
        partes[pessoa] += 1
    return partes


def dividir_rateio(parcelas: list[int], rateio: dict[int, int]) -> list[dict[int, int]]:
    """Espalha o rateio da compra inteira pelas parcelas.

    Cada parcela soma o próprio valor e cada pessoa soma exatamente a parte dela.
    """
    sinal = -1 if sum(parcelas) < 0 else 1
    falta = {pessoa: abs(valor) for pessoa, valor in rateio.items()}
    resultado = []
    for parcela in map(abs, parcelas):
        partes = repartir(parcela, falta)
        for pessoa, valor in partes.items():
            falta[pessoa] -= valor
        resultado.append({p: sinal * v for p, v in partes.items() if v})
    return resultado


def id_de_quem_sou(sessao: Session) -> int:
    return sessao.scalars(select(Pessoa.id).where(Pessoa.sou_eu)).one()


def _calcular_parcelas(valor_total, valor_parcela, num_parcelas, parcela_inicial) -> list[int]:
    if not 1 <= parcela_inicial <= num_parcelas:
        raise ErroGasto("A parcela inicial precisa estar entre 1 e o número de parcelas.")
    if parcela_inicial == 1:
        if valor_total is None or valor_parcela is not None:
            raise ErroGasto("Informe o valor total da compra.")
        if abs(valor_total) < num_parcelas:
            raise ErroGasto("O valor é pequeno demais para esse número de parcelas.")
        return dividir_parcelas(valor_total, num_parcelas)
    if not valor_parcela or valor_total is not None:
        raise ErroGasto("Informe o valor da parcela.")
    # A lista completa serve apenas para calcular o rateio proporcional;
    # criar_compra persiste somente a primeira parcela dessa lista.
    return [valor_parcela] * (num_parcelas - parcela_inicial + 1)


def criar_compra(
    sessao: Session,
    *,
    metodo: str,
    data_compra: date,
    nome: str,
    cartao_id: int | None = None,
    vencimento: date | None = None,
    valor_total: int | None = None,
    num_parcelas: int = 1,
    parcela_inicial: int = 1,
    valor_parcela: int | None = None,
    rateio: dict[int, int] | None = None,
    partes_de_outros: dict[int, int] | None = None,
    categoria_id: int | None = None,
    descricao_original: str | None = None,
    descricao: str | None = None,
    dinheiro_reservado: bool = False,
    mes_primeira: date | None = None,
    recorrencia_id: int | None = None,
    importacao_id: int | None = None,
    commit: bool = True,
    pago: bool | None = None,
    hoje: date | None = None,
) -> Compra:
    """Cria a compra e somente o lançamento da parcela atual, com seu rateio.

    - Compra nova: informe valor_total; é calculado e gravado apenas o valor da
      primeira parcela.
    - Em andamento (parcela_inicial > 1): informe valor_parcela.
    - rateio é calculado para a parcela registrada. Como atalho, partes_de_outros
      informa só a parte dos outros e o resto é seu. Sem nenhum, é tudo seu.
    - Crédito: mes_primeira escolhe a fatura da parcela registrada.
    - Fora do crédito: vencimento é o da parcela registrada (padrão: a data).
    """
    if metodo not in METODOS:
        raise ErroGasto("Método de pagamento inválido.")
    if not nome.strip():
        raise ErroGasto("Informe o nome.")
    if (metodo == "credito") != (cartao_id is not None):
        raise ErroGasto("Informe o cartão somente para compras no crédito.")
    if valor_total == 0:
        raise ErroGasto("O valor não pode ser zero.")

    parcelas_completas = _calcular_parcelas(valor_total, valor_parcela, num_parcelas, parcela_inicial)
    total_compra = sum(parcelas_completas)
    if rateio is None:
        outros = {p: v for p, v in (partes_de_outros or {}).items() if v}
        eu = id_de_quem_sou(sessao)
        if eu in outros:
            raise ErroGasto("A sua parte é calculada pelo que sobra; não a informe.")
        rateio = {**outros, eu: total_compra - sum(outros.values())}
    partes_completas = dividir_rateio(parcelas_completas, validar_rateio(total_compra, rateio))
    # Não projetamos parcelas que ainda não foram efetivamente lançadas/importadas.
    parcelas = parcelas_completas[:1]
    partes = partes_completas[:1]
    total = sum(parcelas)

    compra = Compra(
        data_compra=data_compra,
        descricao_original=descricao_original or nome.strip(),
        descricao=(descricao or "").strip() or None,
        nome=nome.strip(),
        categoria_id=categoria_id,
        metodo=metodo,
        cartao_id=cartao_id,
        valor_total=total,
        num_parcelas=num_parcelas,
        dinheiro_reservado=dinheiro_reservado,
        recorrencia_id=recorrencia_id,
        importacao_id=importacao_id,
    )
    sessao.add(compra)
    sessao.flush()

    if metodo == "credito":
        cartao = sessao.get_one(Cartao, cartao_id)
        calculado = somar_meses(mes_da_compra(sessao, cartao, data_compra), parcela_inicial - 1)
        primeiro_mes = mes_primeira or calculado
    else:
        primeiro_vencimento = vencimento or data_compra
        if pago is None:  # débito e dinheiro nascem pagos; Pix só se não for agendado
            pago = metodo in ("debito", "dinheiro") or (
                metodo == "pix" and primeiro_vencimento <= (hoje or date.today())
            )

    for indice, (valor, parte) in enumerate(zip(parcelas, partes)):
        lancamento = Lancamento(
            compra_id=compra.id, parcela_numero=parcela_inicial + indice, valor=valor
        )
        if metodo == "credito":
            fatura = garantir_fatura(sessao, cartao, somar_meses(primeiro_mes, indice))
            lancamento.fatura_id = fatura.id
            lancamento.data_vencimento = fatura.data_vencimento
            # Lançamento retroativo em fatura já paga entra como pago.
            lancamento.pago_em = fatura.paga_em
            lancamento.fatura_manual = primeiro_mes != calculado
        else:
            mes = somar_meses(primeiro_vencimento.replace(day=1), indice)
            lancamento.data_vencimento = data_no_mes(mes, primeiro_vencimento.day)
            # Parcelas seguintes ficam pendentes mesmo que a primeira já esteja paga.
            lancamento.pago_em = primeiro_vencimento if pago and indice == 0 else None
        sessao.add(lancamento)
        sessao.flush()
        sessao.add_all(
            Rateio(lancamento_id=lancamento.id, pessoa_id=p, valor=v) for p, v in parte.items()
        )
    sessao.flush()
    if commit:
        sessao.commit()
    return compra


def criar_compra_credito(sessao: Session, *, cartao_id: int, **campos) -> Compra:
    return criar_compra(sessao, metodo="credito", cartao_id=cartao_id, **campos)


def definir_rateio(
    sessao: Session, lancamento_id: int, rateio: dict[int, int], commit: bool = True
) -> None:
    """Troca o rateio de um lançamento."""
    lancamento = sessao.get_one(Lancamento, lancamento_id)
    limpo = validar_rateio(lancamento.valor, rateio)
    sessao.execute(delete(Rateio).where(Rateio.lancamento_id == lancamento_id))
    sessao.add_all(
        Rateio(lancamento_id=lancamento_id, pessoa_id=p, valor=v) for p, v in limpo.items()
    )
    sessao.flush()
    if commit:
        sessao.commit()


def alterar_valor(sessao: Session, lancamento_id: int, valor: int) -> None:
    """Corrige o valor de uma conta ainda não paga, mantendo a proporção do rateio."""
    lancamento = sessao.get_one(Lancamento, lancamento_id)
    compra = sessao.get_one(Compra, lancamento.compra_id)
    if compra.num_parcelas > 1:
        raise ErroGasto("Compra parcelada: exclua e lance de novo.")
    if lancamento.pago_em:
        raise ErroGasto("Já está pago. Desfaça o pagamento antes.")
    if not valor or (valor < 0) != (lancamento.valor < 0):
        raise ErroGasto("Informe um valor válido.")
    ajustar_valor(sessao, lancamento, valor)
    sessao.commit()


def ajustar_valor(sessao: Session, lancamento: Lancamento, valor: int) -> None:
    """Troca o valor, corrige o total da compra e o rateio na mesma proporção."""
    if valor == lancamento.valor:
        return
    antigo = sessao.execute(
        select(Rateio.pessoa_id, Rateio.valor).where(Rateio.lancamento_id == lancamento.id)
    )
    sinal = -1 if valor < 0 else 1
    partes = repartir(abs(valor), {pessoa: abs(v) for pessoa, v in antigo})
    compra = sessao.get_one(Compra, lancamento.compra_id)
    compra.valor_total += valor - lancamento.valor
    lancamento.valor = valor
    rateio = {p: sinal * v for p, v in partes.items()}
    definir_rateio(sessao, lancamento.id, rateio, commit=False)


def editar_lancamento(
    sessao: Session,
    lancamento_id: int,
    *,
    nome: str,
    categoria_id: int | None,
    partes_de_outros: dict[int, int],
    descricao: str | None = None,
    dinheiro_reservado: bool | None = None,
) -> None:
    """Nome e categoria valem para a compra; o rateio, só para este lançamento."""
    lancamento = sessao.get_one(Lancamento, lancamento_id)
    compra = sessao.get_one(Compra, lancamento.compra_id)
    if not nome.strip():
        raise ErroGasto("Informe o nome.")
    outros = {p: v for p, v in partes_de_outros.items() if v}
    eu = id_de_quem_sou(sessao)
    rateio = {**outros, eu: lancamento.valor - sum(outros.values())}
    definir_rateio(sessao, lancamento_id, rateio, commit=False)
    compra.nome = nome.strip()
    compra.categoria_id = categoria_id
    compra.descricao = (descricao or "").strip() or None
    if dinheiro_reservado is not None:
        compra.dinheiro_reservado = dinheiro_reservado
    sessao.commit()


def excluir_compra(sessao: Session, compra_id: int) -> None:
    """Apaga a compra com todas as parcelas e rateios (cascata no banco)."""
    sessao.execute(delete(Compra).where(Compra.id == compra_id))
    sessao.commit()


def _fora_do_cartao(sessao: Session, lancamento_id: int) -> Lancamento:
    lancamento = sessao.get_one(Lancamento, lancamento_id)
    if lancamento.fatura_id:
        raise ErroGasto("Compra no crédito é paga pela fatura.")
    return lancamento


def marcar_pago(sessao: Session, lancamento_id: int, data: date) -> None:
    """Marca como pago. Não mexe no saldo."""
    _fora_do_cartao(sessao, lancamento_id).pago_em = data
    sessao.commit()


def desfazer_pago(sessao: Session, lancamento_id: int) -> None:
    _fora_do_cartao(sessao, lancamento_id).pago_em = None
    sessao.commit()


def _linhas(sessao: Session, consulta) -> list[dict]:
    return [
        {
            "id": lancamento.id,
            "compra_id": compra.id,
            "nome": compra.nome,
            "descricao": compra.descricao,
            "metodo": compra.metodo,
            "parcela": f"{lancamento.parcela_numero}/{compra.num_parcelas}",
            "valor": lancamento.valor,
            "vencimento": lancamento.data_vencimento,
            "pago_em": lancamento.pago_em,
        }
        for lancamento, compra in sessao.execute(consulta)
    ]


def _consulta_lancamentos():
    return select(Lancamento, Compra).join(Compra, Lancamento.compra_id == Compra.id)


def pendentes(sessao: Session) -> list[dict]:
    """Pix, boletos e contas fixas fora do cartão ainda não pagos."""
    consulta = (
        _consulta_lancamentos()
        .where(Lancamento.fatura_id.is_(None), Lancamento.pago_em.is_(None))
        .order_by(Lancamento.data_vencimento, Lancamento.id)
    )
    return _linhas(sessao, consulta)


def pagos_recentes(sessao: Session, limite: int = 20) -> list[dict]:
    consulta = (
        _consulta_lancamentos()
        .where(Lancamento.fatura_id.is_(None), Lancamento.pago_em.is_not(None))
        .order_by(Lancamento.pago_em.desc(), Lancamento.id.desc())
        .limit(limite)
    )
    return _linhas(sessao, consulta)


def contas_fixas_em_aberto(sessao: Session) -> list[dict]:
    """Lançamentos de contas fixas não pagos, inclusive os que estão em fatura."""
    consulta = (
        _consulta_lancamentos()
        .where(Compra.recorrencia_id.is_not(None), Lancamento.pago_em.is_(None))
        .order_by(Lancamento.data_vencimento, Lancamento.id)
    )
    return _linhas(sessao, consulta)


def ultimas_compras(sessao: Session, limite: int = 15) -> list[dict]:
    """As últimas cadastradas (contas fixas geradas sozinhas ficam de fora)."""
    consulta = (
        select(Compra)
        .where(Compra.recorrencia_id.is_(None))
        .order_by(Compra.id.desc())
        .limit(limite)
    )
    return [
        {
            "id": c.id,
            "data": c.data_compra,
            "nome": c.nome,
            "descricao": c.descricao,
            "metodo": c.metodo,
            "valor": c.valor_total,
            "parcelas": c.num_parcelas,
        }
        for c in sessao.scalars(consulta)
    ]
