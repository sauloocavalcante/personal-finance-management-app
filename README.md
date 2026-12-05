# Finanças pessoais

Controle financeiro de uso individual, rodando só na própria máquina.
Python 3.12, Streamlit, SQLite, SQLAlchemy, Alembic, pandas, Plotly e pytest.

- Histórico mensal, sem apagar nada
- Dois cartões com ciclos diferentes, além de Pix, boleto, débito e dinheiro
- Divisão de cada gasto entre pessoas, com reembolsos
- "Quanto posso gastar", com a conta aberta linha por linha
- Importação do CSV de fatura do Nubank, sem duplicar
- Dashboards, backup automático e exportação CSV

## Instalar

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Rodar

```bash
source .venv/bin/activate
streamlit run app.py
```

O app escuta só em `localhost` e não envia estatísticas de uso.
Não há login: qualquer pessoa com acesso à sua conta do computador vê os dados.

## Demonstração (dados fictícios)

```bash
python seed_demo.py
FINANCAS_DB=data/demo.db streamlit run app.py
```

## Testar

```bash
pytest
```

## Backup e restauração

- A cada vez que o servidor inicia, o banco é copiado para `data/backups/`
  antes de qualquer migração. Ficam os 10 mais recentes.
- Em Configurações > Dados há "Fazer backup agora" e a exportação CSV.
- Para restaurar: pare o app e copie o backup por cima do banco, por exemplo
  `cp data/backups/financas_AAAAMMDD_HHMMSS_ffffff.db data/financas.db`.
- Os backups ficam no mesmo disco. Guarde uma cópia em outro lugar de vez em quando.

## Antes de publicar no GitHub

`data/`, bancos, CSVs, planilhas e zips estão no `.gitignore`. Confira com
`git status` antes do primeiro commit e mostre o projeto só com o `seed_demo.py`.

## Arquitetura

Fluxo: página -> serviço -> banco. Os serviços não importam o Streamlit.

| Pasta / arquivo | Conteúdo |
|---|---|
| `pages/` | só interface |
| `services/faturas.py` | ciclo dos cartões |
| `services/gastos.py` | compras, parcelas e rateio |
| `services/recorrencias.py` | contas fixas |
| `services/periodo.py` | o que está comprometido agora |
| `services/disponivel.py` | quanto posso gastar |
| `services/pessoas.py` | a receber e reembolsos |
| `services/saldo.py` | registros de saldo |
| `services/importacao.py` | CSV do Nubank |
| `services/relatorios.py` | dashboards e despesas efetivamente pagas do balanço pessoal |
| `services/backup.py`, `exportacao.py` | segurança dos dados |
| `db/` | modelos, sessão e migrações |

Dinheiro é sempre um inteiro em centavos; datas são gravadas em ISO.

Mudou um modelo? `alembic revision --autogenerate -m "o que mudou"`.
A migração é aplicada quando o app inicia.

## Regras

**Cartões e parcelas**
- Compra no dia do fechamento ou depois vai para a fatura seguinte.
- A sobra de centavos das parcelas vai na primeira.
- Mudar o fechamento recoloca compras manuais não pagas; importadas e movidas à mão ficam.
- O vencimento editado precisa continuar no mesmo mês.
- Compra em andamento: informa-se a parcela; o total é a soma das que faltam.
- Só dá para marcar fatura como paga depois que ela fecha.
- Lançamento retroativo em fatura paga entra como pago.

**Fora do cartão e contas fixas**
- Débito e dinheiro nascem pagos; Pix também, salvo se agendado; boleto nasce pendente.
- Conta fixa pode ser no crédito (o dia é o da cobrança) e nunca nasce paga.
- Contas fixas são lançadas para o mês atual e os 2 seguintes; um mês excluído não volta.

**A receber e disponível**
- A receber: o que já entrou em fatura ou venceu (pago ou não), menos os reembolsos.
- Valor negativo (pagou adiantado) é descontado também do "garantido".
- Pagar ou receber não altera o saldo: registre um saldo novo.

**Dashboards e balanço pessoal**
- O dashboard geral oferece visões por consumo e vencimento; Vencimento é o padrão.
- O orçamento é comparado com o meu gasto.
- O balanço pessoal usa recebimentos confirmados na data em que entraram.
- Despesas fora do cartão usam a data de pagamento do lançamento.
- Despesas no crédito usam a data de pagamento da fatura e a parte de cada pessoa; a fatura não é somada como uma despesa adicional.
- Previsões de receita não entram nem são exibidas no balanço pessoal.

## Limitações conhecidas

- O formato do CSV do Nubank ainda não foi conferido com um arquivo real
  (assume date `AAAA-MM-DD`, valor com ponto, `Parcela X/Y`, `Pagamento recebido`).
- Sem importador do Mercado Pago (falta um arquivo de exemplo).
- Excluir um lançamento só é possível entre os 15 últimos, em Novo gasto.
- Parcela futura com dinheiro reservado que a pessoa pague adiantado é
  descontada duas vezes do disponível.
