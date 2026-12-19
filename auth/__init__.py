"""Autenticação: sessão, login e recuperação de senha."""
import hashlib
import time
from functools import wraps

from flask import Blueprint, current_app, flash, g, has_request_context, request, session, url_for

import db
from web import redirecionar

bp = Blueprint("auth", __name__)

# A atualização automática da tela não conta como atividade do usuário
ENDPOINTS_AUTOMATICOS = {"core.tabela"}


def marca_senha(senha_hash):
    """Trocar a senha muda esta marca e derruba as sessões antigas."""
    return hashlib.sha256(senha_hash.encode()).hexdigest()[:16]


def carregar_usuario():
    """Antes de cada requisição: valida a sessão e carrega o usuário em g."""
    g.usuario = None
    if request.endpoint == "static" or "usuario_id" not in session:
        return
    agora = time.time()
    limite = current_app.config["SESSION_TIMEOUT_MIN"] * 60
    usuario = db.consultar_um(
        "SELECT id, nome, email, senha_hash FROM usuarios WHERE id = ? AND ativo = 1",
        (session["usuario_id"],))
    if (not usuario or agora - session.get("atividade", 0) > limite
            or session.get("marca") != marca_senha(usuario["senha_hash"])):
        session.clear()
        flash("Sua sessão expirou. Entre novamente.", "erro")
        return
    if request.endpoint not in ENDPOINTS_AUTOMATICOS or request.args.get("manual"):
        session["atividade"] = agora
    g.usuario = usuario


def usuario_atual():
    return g.get("usuario") if has_request_context() else None


def login_required(rota):
    @wraps(rota)
    def protegida(*args, **kwargs):
        if not g.usuario:
            return redirecionar(url_for("auth.login"), 401)
        return rota(*args, **kwargs)
    return protegida


from auth import routes  # noqa: E402,F401  (registra as rotas no blueprint)
