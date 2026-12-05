from alembic import context

from db.models import Base
from db.session import conexao_para_migracao, criar_engine


def _rodar(conexao):
    # render_as_batch: o SQLite não faz ALTER TABLE completo.
    context.configure(connection=conexao, target_metadata=Base.metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


conexao_do_app = context.config.attributes.get("connection")
if conexao_do_app is not None:  # chamado por db.session.migrar()
    _rodar(conexao_do_app)
else:  # chamado pela linha de comando: alembic upgrade head
    with conexao_para_migracao(criar_engine()) as conexao:
        _rodar(conexao)
