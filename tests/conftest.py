import pytest

from db.session import criar_engine, criar_fabrica, migrar


@pytest.fixture
def sessao(tmp_path):
    """Banco novo, criado pelas migrações, para cada teste."""
    engine = criar_engine(tmp_path / "teste.db")
    migrar(engine)
    with criar_fabrica(engine)() as s:
        yield s
    engine.dispose()
