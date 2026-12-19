"""Fábrica da aplicação."""
import logging
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

from flask import Flask, flash, render_template, request, url_for
from flask.sessions import SecureCookieSessionInterface
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix

import config
import db
from web import htmx, icone, redirecionar

CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-eval'; "  # o Alpine avalia expressões
    "img-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)


class SessaoSegura(SecureCookieSessionInterface):
    """Marca o cookie como Secure sempre que a requisição chega por HTTPS."""

    def get_cookie_secure(self, app):
        return request.is_secure


class ProxyLocal:
    """Aceita X-Forwarded-* só do proxy local, para o cliente não forjar o próprio IP."""

    def __init__(self, wsgi):
        self.direto = wsgi
        self.via_proxy = ProxyFix(wsgi, x_for=1, x_proto=1, x_host=1)

    def __call__(self, environ, start_response):
        local = environ.get("REMOTE_ADDR") in ("127.0.0.1", "::1")
        return (self.via_proxy if local else self.direto)(environ, start_response)


def configurar_logs(cfg):
    pasta = Path(cfg["LOG_DIR"])
    pasta.mkdir(parents=True, exist_ok=True)
    formato = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")

    def arquivo(nome, dias):
        handler = TimedRotatingFileHandler(
            pasta / nome, when="midnight", backupCount=dias, encoding="utf-8", delay=True)
        handler.setFormatter(formato)
        return handler

    raiz = logging.getLogger()
    raiz.setLevel(cfg["LOG_LEVEL"])
    raiz.addHandler(arquivo("app.log", 30))
    if cfg["APP_ENV"] == "development":
        raiz.addHandler(logging.StreamHandler())
    # Trilha das ações nos serviços (RN06), gravada em qualquer LOG_LEVEL
    acoes = logging.getLogger("acoes")
    acoes.setLevel(logging.INFO)
    acoes.addHandler(arquivo("acoes.log", 365))


def create_app(cfg=None, gerenciador=None):
    """cfg e gerenciador permitem trocar a configuração e o controle de serviços nos testes."""
    from auth import bp as auth_bp, carregar_usuario, usuario_atual
    from auth.comandos import criar_usuario
    from core import bp as core_bp
    from core.painel import Painel

    app = Flask(__name__)
    app.config.update(cfg or config.carregar())
    if not app.config.get("TESTING"):
        configurar_logs(app.config)
    app.session_interface = SessaoSegura()
    app.wsgi_app = ProxyLocal(app.wsgi_app)
    CSRFProtect(app)
    htmx.init_app(app)
    with app.app_context():
        db.criar_tabelas()
    app.extensions["painel"] = Painel(app, gerenciador)

    app.before_request(carregar_usuario)
    app.register_blueprint(auth_bp)
    app.register_blueprint(core_bp)
    app.cli.add_command(criar_usuario)
    app.jinja_env.globals.update(icone=icone, usuario_atual=usuario_atual)

    @app.errorhandler(CSRFError)
    def csrf_invalido(_erro):
        flash("Sua sessão expirou. Entre novamente.", "erro")
        return redirecionar(url_for("auth.login"), 400)

    @app.errorhandler(404)
    def nao_encontrado(_erro):
        return render_template("pages/erro.html", mensagem="Página não encontrada."), 404

    @app.errorhandler(500)
    def erro_interno(_erro):
        return render_template(
            "pages/erro.html", mensagem="Erro interno. Consulte o log da aplicação."), 500

    @app.after_request
    def cabecalhos(resposta):
        resposta.headers["Content-Security-Policy"] = CSP
        resposta.headers["X-Content-Type-Options"] = "nosniff"
        resposta.headers["X-Frame-Options"] = "DENY"
        resposta.headers["Referrer-Policy"] = "same-origin"
        if request.endpoint != "static":
            resposta.headers["Cache-Control"] = "no-store"
            resposta.vary.add("HX-Request")
        return resposta

    return app
