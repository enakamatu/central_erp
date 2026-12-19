import re
import time

import pytest

import config
import db
from auth import usuarios
from conftest import SENHA, entrar, token_csrf

HTMX = {"HX-Request": "true"}


def esperar_email(emails):
    fim = time.monotonic() + 5
    while not emails:
        assert time.monotonic() < fim, "e-mail não enviado"
        time.sleep(0.01)
    return emails[-1]


def test_env_obrigatorio_e_invalido():
    with pytest.raises(config.ErroConfiguracao) as erro:
        config.carregar({"HTTP_PORT": "abc", "HTTPS_ENABLED": "true"})
    for trecho in ("SECRET_KEY é obrigatório", "APP_BASE_URL é obrigatório", "HTTP_PORT", "SSL_CERT_PATH"):
        assert trecho in str(erro.value)


@pytest.mark.parametrize("url", ["/", "/servicos", "/servicos/tabela", "/manutencao", "/monitor",
                                 "/servicos/lote/parar", "/servicos/servico/svc-a/parar"])
def test_rotas_exigem_login(anonimo, url):
    resposta = anonimo.get(url)
    assert resposta.status_code == 302 and resposta.location == "/login"
    resposta = anonimo.get(url, headers=HTMX)
    assert resposta.status_code == 401 and resposta.headers["HX-Redirect"] == "/login"


def test_login_logout_e_cookie(anonimo):
    resposta = entrar(anonimo)
    cookie = resposta.headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Secure" not in cookie
    assert anonimo.get("/servicos").status_code == 200
    anonimo.post("/logout", data={"csrf_token": token_csrf(anonimo, "/servicos")})
    assert anonimo.get("/servicos").status_code == 302


def test_proxy_local_https_marca_cookie_secure(app):
    cliente = app.test_client()
    resposta = cliente.get("/login", headers={"X-Forwarded-Proto": "https"})
    assert "Secure" in resposta.headers["Set-Cookie"]


def test_cliente_remoto_nao_forja_ip(app, anonimo):
    token = token_csrf(anonimo)
    for i in range(6):
        resposta = anonimo.post(
            "/login", data={"email": "x@y.com", "senha": "errada", "csrf_token": token},
            headers={"X-Forwarded-For": f"9.9.9.{i}"}, environ_overrides={"REMOTE_ADDR": "10.0.0.5"})
    assert resposta.status_code == 429


def test_mensagem_generica(anonimo):
    for email, senha in (("ana@teste.local", "errada"), ("ninguem@teste.local", SENHA)):
        resposta = entrar(anonimo, senha, email)
        assert resposta.status_code == 422
        assert "E-mail ou senha inválidos." in resposta.get_data(as_text=True)


def test_limite_de_tentativas(anonimo):
    for _ in range(5):
        entrar(anonimo, "errada")
    assert entrar(anonimo).status_code == 429


def test_usuario_inativo_perde_acesso(app, logado):
    with app.app_context():
        db.executar("UPDATE usuarios SET ativo = 0")
    assert logado.get("/servicos").status_code == 302
    assert entrar(logado).status_code == 422


def test_sessao_expira_e_atualizacao_automatica_nao_renova(logado):
    def recuar(segundos):
        with logado.session_transaction() as sessao:
            sessao["atividade"] = time.time() - segundos
    recuar(59 * 60)
    logado.get("/servicos/tabela", headers=HTMX)
    with logado.session_transaction() as sessao:
        assert time.time() - sessao["atividade"] > 58 * 60
    logado.get("/servicos/tabela?manual=1", headers=HTMX)
    with logado.session_transaction() as sessao:
        assert time.time() - sessao["atividade"] < 60
    recuar(61 * 60)
    assert logado.get("/servicos").status_code == 302


def test_csrf_obrigatorio(logado):
    for url in ("/servicos/lote/parar", "/servicos/recarregar", "/logout"):
        assert logado.post(url, headers=HTMX).status_code == 400
    assert logado.get("/servicos").status_code == 200


def test_redefinicao_de_senha(app, anonimo, logado, emails):
    outro = app.test_client()
    resposta = outro.post("/esqueci-senha", data={
        "email": "ANA@teste.local", "csrf_token": token_csrf(outro, "/esqueci-senha")})
    assert "Se o e-mail existir" in resposta.get_data(as_text=True)
    link = esperar_email(emails)["link"]
    token = link.rsplit("/", 1)[1]
    with app.app_context():
        assert token not in str(db.consultar("SELECT * FROM reset_senha"))

    url = f"/redefinir-senha/{token}"
    dados = {"senha": "nova-senha-1", "confirmacao": "diferente", "csrf_token": token_csrf(outro, url)}
    assert outro.post(url, data=dados).status_code == 422
    dados["confirmacao"] = "nova-senha-1"
    assert outro.post(url, data=dados).status_code == 302
    assert outro.get(url).status_code == 422  # uso único
    assert logado.get("/servicos").status_code == 302  # a sessão antiga caiu
    assert entrar(outro, "nova-senha-1").status_code == 302


def test_esqueci_com_email_inexistente_responde_igual(app, anonimo, emails):
    def pedir(email):
        html = anonimo.post("/esqueci-senha", data={
            "email": email, "csrf_token": token_csrf(anonimo, "/esqueci-senha")}).get_data(as_text=True)
        return re.sub(r'value="[^"]+"', "", html)
    assert pedir("ninguem@teste.local") == pedir("ana@teste.local")
    esperar_email(emails)
    assert len(emails) == 1


def test_token_expirado(app):
    with app.app_context():
        token = usuarios.gerar_token(1, 30)
        assert usuarios.token_valido(token)
        db.executar("UPDATE reset_senha SET expira_em = ?", (int(time.time()) - 1,))
        assert not usuarios.token_valido(token)


def test_comando_criar_usuario(app):
    executor = app.test_cli_runner()
    args = ["criar-usuario", "--nome", "Bia", "--email", "bia@teste.local", "--senha", "senha-da-bia"]
    assert "criado" in executor.invoke(args=args).output
    assert "Já existe" in executor.invoke(args=args).output
    with app.app_context():
        assert usuarios.por_email("bia@teste.local")["senha_hash"].startswith("scrypt:")


def test_htmx_recebe_fragmento_e_pagina_sem_recurso_externo(logado):
    for url in ("/servicos", "/manutencao", "/monitor"):
        pagina = logado.get(url).get_data(as_text=True)
        assert "<!doctype html>" in pagina
        assert not re.search(r'(?:src|href)="(?:https?:)?//', pagina)
        assert "<!doctype html>" not in logado.get(url, headers=HTMX).get_data(as_text=True)
