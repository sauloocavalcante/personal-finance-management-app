"""Cópias do banco em data/backups, mantendo as 10 mais recentes."""

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

MANTER = 10


def listar(banco: Path) -> list[Path]:
    """Backups deste banco, do mais novo para o mais antigo.

    Só entram os criados aqui (nome do banco + data), então cópias feitas por
    você com outro nome nunca são apagadas.
    """
    padrao = f"{banco.stem}_????????_??????_??????.db"
    return sorted((banco.parent / "backups").glob(padrao), reverse=True)


def fazer_backup(banco: Path, agora: datetime | None = None) -> Path | None:
    """Copia o banco e apaga os backups além do limite."""
    if not banco.exists() or not banco.stat().st_size:
        return None
    pasta = banco.parent / "backups"
    pasta.mkdir(exist_ok=True)
    destino = pasta / f"{banco.stem}_{agora or datetime.now():%Y%m%d_%H%M%S_%f}.db"
    # A API de backup do SQLite gera uma cópia íntegra mesmo com o banco em uso.
    with closing(sqlite3.connect(banco)) as origem, closing(sqlite3.connect(destino)) as copia:
        origem.backup(copia)
    for antigo in listar(banco)[MANTER:]:
        antigo.unlink()
    return destino
