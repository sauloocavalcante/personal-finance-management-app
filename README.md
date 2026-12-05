# Finanças pessoais

Aplicação local para organizar gastos, cartões, contas, receitas, saldos e reembolsos. Desenvolvida com Python, Streamlit e SQLite; os dados ficam no próprio computador.

## Funcionalidades

- **Visão inicial:** compromissos do período, próximos vencimentos, faturas e valores a receber.
- **Gastos:** lançamentos manuais por cartão de crédito, débito, Pix, boleto ou dinheiro; compras parceladas; descrição complementar; categoria e divisão entre pessoas.
- **Faturas:** acompanhamento por cartão, fechamento e vencimento, pagamento, edição de datas e movimentação de lançamentos entre faturas.
- **Contas:** controle de Pix, boletos e despesas recorrentes, inclusive contas fixas cobradas no cartão.
- **Saldos e reservas:** registro de saldos por conta, histórico da evolução e valores reservados.
- **Pessoas e reembolsos:** divisão de despesas, acompanhamento de cobranças e registro do que foi devolvido.
- **Receitas:** cadastro de fontes e confirmação dos recebimentos. Previsões não são contabilizadas como dinheiro recebido.
- **Dashboards:** evolução mensal, categorias, estabelecimentos, pessoas, métodos de pagamento e orçamento versus realizado.
- **Balanço pessoal:** comparação entre receitas efetivamente recebidas e despesas efetivamente pagas.
- **Importação de fatura Nubank:** prévia antes de gravar, conciliação com lançamentos existentes, prevenção de duplicatas e regras para sugerir nome/categoria de estabelecimentos.
- **Exportação e backup:** exportação dos dados em CSV e cópias automáticas do banco SQLite.

## Requisitos

- Python 3.12
- Linux, macOS ou Windows

As dependências e versões estão em `requirements.txt`.

## Instalação

Na raiz do projeto, execute:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

No Windows, ative o ambiente com:

```powershell
.venv\Scripts\Activate.ps1
```

## Executar

Com o ambiente virtual ativado:

```bash
streamlit run app.py
```

Abra no navegador o endereço local informado pelo Streamlit (normalmente `http://localhost:8501`). A aplicação está configurada para escutar em `localhost`.

Na primeira execução, o sistema cria o diretório `data/`, inicializa o banco e aplica automaticamente as migrações do Alembic. Os cadastros iniciais também são criados quando necessário.

## Banco de dados

Por padrão, os dados são armazenados em:

```text
data/financas.db
```

É possível apontar a aplicação para outro arquivo SQLite com a variável `FINANCAS_DB`. Isso é útil para testes e demonstrações:

```bash
FINANCAS_DB=data/demo.db streamlit run app.py
```

No Windows PowerShell:

```powershell
$env:FINANCAS_DB = "data/demo.db"
streamlit run app.py
```

> **Atenção:** não apague, compartilhe ou envie o banco real. Ele contém informações financeiras pessoais. A variável `FINANCAS_DB` deve apontar para um banco separado quando for testar ou demonstrar o sistema.

## Demonstração com dados fictícios

O script `seed_demo.py` cria um banco de demonstração com pessoas, contas, cartões, compras e movimentações fictícias. Ele não deve ser usado para popular o banco real.

```bash
python seed_demo.py
FINANCAS_DB=data/demo.db streamlit run app.py
```

O script recria `data/demo.db` ao ser executado. Não use esse nome para armazenar dados reais.

## Testes

Com as dependências instaladas:

```bash
pytest
```

Os testes usam banco isolado e não devem alterar `data/financas.db`.

## Backup e restauração

- Ao iniciar o servidor, o aplicativo tenta criar uma cópia do banco antes de aplicar migrações.
- Os backups automáticos ficam em `data/backups/`; são mantidas as 10 cópias mais recentes.
- Também é possível solicitar um backup manual em **Configurações**.
- A página **Configurações** permite exportar os dados em CSV. O arquivo exportado contém informações pessoais e deve ser tratado como confidencial.

Para restaurar um backup:

1. Pare o Streamlit.
2. Faça uma cópia de segurança do banco atual, se ele ainda existir.
3. Copie o arquivo de backup desejado para `data/financas.db`.
4. Inicie novamente o aplicativo.

Exemplo no Linux:

```bash
cp data/backups/NOME_DO_BACKUP.db data/financas.db
```

Os backups ficam no mesmo disco do banco. Para se proteger contra falha ou perda do computador, mantenha também uma cópia em outro local seguro.

## Importação de faturas do Nubank

A importação espera um CSV UTF-8 com as colunas `date`, `title` e `amount`.

- Datas aceitas: `AAAA-MM-DD` ou `DD/MM/AAAA`.
- Valores aceitos: decimal com ponto (por exemplo `1234.56`) ou formato brasileiro (por exemplo `1.234,56`).
- O título pode identificar parcelas no formato `Nome da loja - Parcela 2/3`.
- A prévia classifica linhas novas, já importadas e possíveis correspondências com compras ou contas existentes. Revise as decisões antes de confirmar.
- Pagamentos de fatura e descrições reconhecidas como saldo da fatura anterior são ignorados para não virarem despesas.
- Linhas idênticas são conciliadas por ocorrência, evitando duplicação ao importar o mesmo arquivo novamente sem descartar compras legítimas repetidas.
- Regras de estabelecimento podem sugerir um nome amigável e uma categoria.

A importação disponível é específica para o formato esperado do Nubank. Outros bancos e carteiras digitais ainda não têm importador próprio.

## Organização do projeto

```text
.
├── app.py                  # Entrada e navegação do Streamlit
├── pages/                  # Telas da aplicação
├── services/               # Regras de negócio e relatórios
├── db/
│   ├── models.py            # Modelos SQLAlchemy
│   ├── session.py           # Conexão e migrações
│   └── migrations/          # Histórico Alembic
├── tests/                  # Testes automatizados
├── seed_demo.py            # Geração de dados fictícios
├── requirements.txt        # Dependências
└── README.md
```

O fluxo principal é **página → serviço → banco**. As regras de negócio ficam em `services/`, separadas da interface. Valores monetários são armazenados como inteiros em centavos; datas são persistidas no SQLite.

### Criar uma migração

Depois de alterar os modelos em `db/models.py`, gere e revise uma migração:

```bash
alembic revision --autogenerate -m "descricao_da_alteracao"
```

A aplicação das migrações pendentes ocorre automaticamente na inicialização do app. Revise sempre o arquivo gerado antes de usar em um banco com dados importantes.

## Privacidade e segurança

- A aplicação é destinada ao uso local e não possui autenticação de usuários.
- Qualquer pessoa com acesso à sua conta do sistema operacional pode acessar os dados locais.
- As estatísticas de uso do Streamlit estão desativadas.
- O `.gitignore` exclui o banco, backups, extratos, faturas, exportações, arquivos de ambiente e outros dados potencialmente sensíveis. Confira o `git status` antes de publicar alterações.
- Não coloque dados reais no `seed_demo.py`, em testes, capturas de tela ou no repositório.

## Regras importantes do sistema

- Valores monetários são tratados em centavos, sem cálculos com `float`.
- Compras no dia do fechamento do cartão ou depois entram na fatura seguinte.
- O restante de centavos na divisão de parcelas é aplicado à primeira parcela.
- Alterar o fechamento reposiciona compras manuais ainda não pagas; compras importadas ou movidas manualmente preservam sua fatura.
- O vencimento de uma fatura editada deve permanecer no mesmo mês de referência.
- Débito e dinheiro são registrados como pagos; Pix também, exceto quando agendado; boleto começa pendente.
- Contas recorrentes são geradas para o mês atual e os dois meses seguintes. Um mês excluído não é recriado automaticamente.
- Registrar pagamento ou recebimento não atualiza o saldo das contas automaticamente: registre um novo saldo em **Saldos e reservas**.
- O balanço pessoal considera recebimentos confirmados e despesas pagas, sem somar o pagamento da fatura novamente como despesa.
