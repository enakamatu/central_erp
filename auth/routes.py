"""Rotas de login, logout, esqueci a senha e redefinição."""
import logging
import threading
import time

from flask import current_app, flash, g, request, session, url_for

import mailer
from auth import bp, marca_senha, usuarios
from auth.limitador import Limitador
from web import redirecionar, responder

log = logging.getLogger(__name__)
limite_login = Limitador(maximo=5, janela_seg=15 * 60)
limite_reset = Limitador(maximo=5, janela_seg=15 * 60)


def _formulario(nome, status=200, **contexto):
    partial = f"partials/{nome}.html"
    return responder(partial, "pages/auth.html", status, formulario=partial, **contexto)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.usuario:
        return redirecionar(url_for("core.inicio"))
    if request.method == "GET":
        return _formulario("login")

    email = usuarios.normalizar_email(request.form.get("email"))
    ip = request.remote_addr
    if limite_login.bloqueado(ip):
        return _formulario("login", 429, email=email,
                           erro="Muitas tentativas. Aguarde 15 minutos e tente de novo.")
    usuario = usuarios.autenticar(email, request.form.get("senha", ""))
    if not usuario:
        limite_login.registrar(ip)
        log.warning("Falha de login a partir de %s", ip)
        return _formulario("login", 422, email=email, erro="E-mail ou senha inválidos.")

    limite_login.zerar(ip)
    session.clear()
    session.permanent = True
    session["usuario_id"] = usuario["id"]
    session["marca"] = marca_senha(usuario["senha_hash"])
    session["atividade"] = time.time()
    log.info("Login de %s", usuario["email"])
    return redirecionar(url_for("core.inicio"))


@bp.post("/logout")
def logout():
    session.clear()
    return redirecionar(url_for("auth.login"))


def _enviar_link(app, usuario, link):
    with app.app_context():
        mailer.enviar([usuario["email"]], "Redefinição de senha - Central ERP", "redefinir_senha",
                      nome=usuario["nome"], link=link,
                      validade=app.config["RESET_TOKEN_EXPIRY_MIN"])


@bp.route("/esqueci-senha", methods=["GET", "POST"])
def esqueci():
    if request.method == "GET":
        return _formulario("esqueci")
    ip = request.remote_addr
    if limite_reset.bloqueado(ip):
        return _formulario("esqueci", 429,
                           erro="Muitos pedidos. Aguarde 15 minutos e tente de novo.")
    limite_reset.registrar(ip)
    usuario = usuarios.por_email(request.form.get("email"))
    if usuario and usuario["ativo"]:
        cfg = current_app.config
        token = usuarios.gerar_token(usuario["id"], cfg["RESET_TOKEN_EXPIRY_MIN"])
        link = cfg["APP_BASE_URL"] + url_for("auth.redefinir", token=token)
        # Em segundo plano, para o tempo de resposta não revelar se o e-mail existe
        threading.Thread(target=_enviar_link, daemon=True,
                         args=(current_app._get_current_object(), usuario, link)).start()
    return _formulario("esqueci", enviado=True)


@bp.route("/redefinir-senha/<token>", methods=["GET", "POST"])
def redefinir(token):
    if not usuarios.token_valido(token):
        return _formulario("redefinir", 422, invalido=True)
    if request.method == "GET":
        return _formulario("redefinir", token=token)
    senha = request.form.get("senha", "")
    erro = usuarios.validar_senha(senha, request.form.get("confirmacao", ""))
    if erro:
        return _formulario("redefinir", 422, token=token, erro=erro)
    if not usuarios.redefinir_senha(token, senha):
        return _formulario("redefinir", 422, invalido=True)
    session.clear()
    flash("Senha alterada. Entre com a nova senha.", "sucesso")
    return redirecionar(url_for("auth.login"))
