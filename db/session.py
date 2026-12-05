"""Conexão com o SQLite e aplicação das migrações."""

import os
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

RAIZ = Path(__file__).resolve().parent.parent
# A variável FINANCAS_DB permite usar outro arquivo (testes, dados de demonstração).
CAMINHO_BANCO = Path(os.environ.get("FINANCAS_DB", RAIZ / "data" / "financas.db"))


def criar_engine(caminho: Path = CAMINHO_BANCO) -> Engine:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{caminho}")

    # O SQLite só respeita chaves estrangeiras se for ligado em cada conexão.
    @event.listens_for(engine, "connect")
    def _ligar_chaves_estrangeiras(conexao, _registro):
        conexao.execute("PRAGMA foreign_keys=ON")

    return engine


def migrar(engine: Engine) -> None:
    """Leva o banco até a versão mais recente (alembic upgrade head)."""
    config = Config()
    config.set_main_option("script_location", str(RAIZ / "db" / "migrations"))
    with conexao_para_migracao(engine) as conexao:
        config.attributes["connection"] = conexao
        command.upgrade(config, "head")


@contextmanager
def conexao_para_migracao(engine: Engine):
    """Conexão com as chaves estrangeiras desligadas.

    No SQLite, o Alembic às vezes recria uma tabela inteira. Com as chaves
    ligadas, apagar a tabela antiga apagaria em cascata os dados ligados a ela.
    """
    with engine.connect() as conexao:
        conexao.exec_driver_sql("PRAGMA foreign_keys=OFF")
        conexao.commit()
        try:
            with conexao.begin():
                yield conexao
        finally:
            conexao.exec_driver_sql("PRAGMA foreign_keys=ON")
            conexao.commit()


def criar_fabrica(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)
