"""Acesso ao libSQL com SQL puro. Uma conexão curta por operação."""
from contextlib import contextmanager
from pathlib import Path

import libsql
from flask import current_app

TABELAS = (
    """CREATE TABLE IF NOT EXISTS usuarios (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nome TEXT NOT NULL,
        email TEXT NOT NULL UNIQUE,
        senha_hash TEXT NOT NULL,
        ativo INTEGER NOT NULL DEFAULT 1,
        criado_em TEXT NOT NULL,
        ultimo_login TEXT)""",
    """CREATE TABLE IF NOT EXISTS reset_senha (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
        token_hash TEXT NOT NULL UNIQUE,
        expira_em INTEGER NOT NULL,
        usado INTEGER NOT NULL DEFAULT 0)""",
    # parada_painel_em: epoch da parada pedida pelo painel (0 = nenhuma)
    # alerta: nenhum | queda_pendente | queda_enviada | volta_pendente
    """CREATE TABLE IF NOT EXISTS servico_status (
        nome TEXT PRIMARY KEY,
        status TEXT,
        verificado_em TEXT,
        parada_painel_em INTEGER NOT NULL DEFAULT 0,
        alerta TEXT NOT NULL DEFAULT 'nenhum')""",
)


@contextmanager
def conectar():
    """Abre a conexão, confirma no fim e desfaz em caso de erro."""
    con = libsql.connect(current_app.config["LIBSQL_PATH"])
    try:
        con.execute("PRAGMA busy_timeout = 5000").fetchall()
        yield con
        con.commit()
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()


def consultar(sql, params=()):
    """Devolve as linhas como lista de dicionários."""
    with conectar() as con:
        cursor = con.execute(sql, tuple(params))
        linhas = cursor.fetchall()
        colunas = [c[0] for c in cursor.description]
    return [dict(zip(colunas, linha)) for linha in linhas]


def consultar_um(sql, params=()):
    linhas = consultar(sql, params)
    return linhas[0] if linhas else None


def executar(sql, params=()):
    """Executa um comando e devolve a quantidade de linhas afetadas."""
    with conectar() as con:
        return con.execute(sql, tuple(params)).rowcount


def criar_tabelas():
    Path(current_app.config["LIBSQL_PATH"]).parent.mkdir(parents=True, exist_ok=True)
    with conectar() as con:
        con.execute("PRAGMA journal_mode = WAL").fetchall()
        for tabela in TABELAS:
            con.execute(tabela)
