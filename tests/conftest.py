import json
import re
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
import mailer  # noqa: E402
from app import create_app  # noqa: E402
from auth import routes, usuarios  # noqa: E402
from core.painel import Painel  # noqa: E402
from core.services_manager import ErroServico  # noqa: E402

SENHA = "senha-de-teste"
SERVICOS = {
    "mailalert": ["alerta@teste.local"],
    "check_interval_min": 15,
    "action_timeout_sec": 1,
    "services": [
        {"order": 3, "name": "svc-c", "description": "Serviço C"},
        {"order": 1, "name": "svc-a", "description": "Serviço A"},
        {"order": 2, "name": "svc-b", "description": "Serviço B"},
    ],
}


class GerenciadorFalso:
    """Simula os serviços em memória e guarda a ordem dos comandos."""

    def __init__(self, **estados):
        self.estados = estados
        self.comandos = []
        self.falhar = set()    # (comando, nome) que devolvem erro
        self.ignorar = set()   # (comando, nome) que não mudam o status

    def status(self, nome):
        return self.estados.get(nome, "desconhecido")

    def _executar(self, comando, nome, novo):
        self.comandos.append((comando, nome))
        if (comando, nome) in self.falhar:
            raise ErroServico("acesso negado")
        if (comando, nome) not in self.ignorar:
            self.estados[nome] = novo

    def iniciar(self, nome):
        self._executar("iniciar", nome, "ativo")

    def parar(self, nome):
        self._executar("parar", nome, "parado")

    def habilitar(self, nome):
        self._executar("habilitar", nome, "parado")

    def desabilitar(self, nome):
        self._executar("desabilitar", nome, "desligado")


@pytest.fixture
def ger():
    return GerenciadorFalso(**{"svc-a": "ativo", "svc-b": "parado", "svc-c": "desligado"})


@pytest.fixture
def emails(monkeypatch):
    """Captura os e-mails. Com emails.ok = False, o envio falha."""
    class Caixa(list):
        ok = True
    caixa = Caixa()

    def enviar(destinatarios, assunto, modelo, **contexto):
        if caixa.ok:
            caixa.append({"para": destinatarios, "assunto": assunto, "modelo": modelo, **contexto})
        return caixa.ok
    monkeypatch.setattr(mailer, "enviar", enviar)
    return caixa


@pytest.fixture
def app(tmp_path, ger, emails, monkeypatch):
    monkeypatch.setattr(Painel, "INTERVALO_ESPERA", 0.02)
    monkeypatch.setattr(routes.limite_login, "_tentativas", {})
    monkeypatch.setattr(routes.limite_reset, "_tentativas", {})
    caminho = tmp_path / "services.json"
    caminho.write_text(json.dumps(SERVICOS), encoding="utf-8")
    cfg = config.carregar({"SECRET_KEY": "x" * 32, "APP_BASE_URL": "http://localhost"})
    cfg.update(TESTING=True, LIBSQL_PATH=str(tmp_path / "teste.db"), SERVICES_JSON=str(caminho))
    app = create_app(cfg, ger)
    with app.app_context():
        usuarios.criar("Ana", "ana@teste.local", SENHA)
    # Fora do contexto: com ele aberto, o "g" seria compartilhado entre as requisições
    return app


@pytest.fixture
def painel(app):
    return app.extensions["painel"]


@pytest.fixture
def anonimo(app):
    return app.test_client()


def token_csrf(cliente, url="/login"):
    html = cliente.get(url).get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def entrar(cliente, senha=SENHA, email="ana@teste.local"):
    return cliente.post("/login", data={
        "email": email, "senha": senha, "csrf_token": token_csrf(cliente)})


@pytest.fixture
def logado(anonimo):
    assert entrar(anonimo).status_code == 302
    return anonimo


def esperar(painel, limite=8):
    fim = time.monotonic() + limite
    while painel.situacao()["ocupado"]:
        assert time.monotonic() < fim, "a ação não terminou"
        time.sleep(0.01)
    return painel.resultado
