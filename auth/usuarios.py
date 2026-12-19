"""Regras de usuários e tokens de redefinição de senha."""
import hashlib
import re
import secrets
import time
from datetime import datetime, timezone

from werkzeug.security import check_password_hash, generate_password_hash

import db

SENHA_MINIMA = 8
# Conferido quando o e-mail não existe, para o tempo de resposta ser parecido
HASH_FALSO = generate_password_hash(secrets.token_hex(16))


def agora_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normalizar_email(email):
    return (email or "").strip().lower()


def email_valido(email):
    return bool(re.fullmatch(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+", email))


def validar_senha(senha, confirmacao):
    if len(senha) < SENHA_MINIMA:
        return f"A senha deve ter pelo menos {SENHA_MINIMA} caracteres."
    if senha != confirmacao:
        return "As senhas não conferem."
    return None


def criar(nome, email, senha):
    db.executar(
        "INSERT INTO usuarios (nome, email, senha_hash, criado_em) VALUES (?, ?, ?, ?)",
        (nome, email, generate_password_hash(senha), agora_iso()))


def por_email(email):
    return db.consultar_um("SELECT * FROM usuarios WHERE email = ?", (normalizar_email(email),))


def autenticar(email, senha):
    usuario = por_email(email)
    confere = check_password_hash(usuario["senha_hash"] if usuario else HASH_FALSO, senha)
    if not (usuario and confere and usuario["ativo"]):
        return None
    db.executar("UPDATE usuarios SET ultimo_login = ? WHERE id = ?", (agora_iso(), usuario["id"]))
    return usuario


def _hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def gerar_token(usuario_id, validade_min):
    """Cria um token novo e invalida os anteriores do mesmo usuário."""
    token = secrets.token_urlsafe(32)
    with db.conectar() as con:
        con.execute("UPDATE reset_senha SET usado = 1 WHERE usuario_id = ?", (usuario_id,))
        con.execute(
            "INSERT INTO reset_senha (usuario_id, token_hash, expira_em) VALUES (?, ?, ?)",
            (usuario_id, _hash_token(token), int(time.time()) + validade_min * 60))
    return token


def token_valido(token):
    return db.consultar_um(
        "SELECT r.id, r.usuario_id FROM reset_senha r JOIN usuarios u ON u.id = r.usuario_id "
        "WHERE r.token_hash = ? AND r.usado = 0 AND r.expira_em > ? AND u.ativo = 1",
        (_hash_token(token), int(time.time())))


def redefinir_senha(token, senha):
    """Troca a senha e consome o token. Devolve False se o token não vale mais."""
    registro = token_valido(token)
    if not registro:
        return False
    novo_hash = generate_password_hash(senha)
    with db.conectar() as con:
        consumido = con.execute(
            "UPDATE reset_senha SET usado = 1 WHERE id = ? AND usado = 0",
            (registro["id"],)).rowcount
        if consumido != 1:
            return False
        con.execute("UPDATE usuarios SET senha_hash = ? WHERE id = ?",
                    (novo_hash, registro["usuario_id"]))
    return True
