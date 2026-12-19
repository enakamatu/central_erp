import json
import logging
import re
import subprocess
import sys

import pytest
from flask import render_template

from conftest import SERVICOS, esperar, token_csrf
from core import services_config
from core.painel import Ocupado
from core.services_manager import GerenciadorLinux, GerenciadorWindows

HTMX = {"HX-Request": "true"}


def postar(cliente, url):
    return cliente.post(url, data={"csrf_token": token_csrf(cliente, "/servicos")}, headers=HTMX)


def gravar(painel, **mudancas):
    with open(painel.caminho, "w", encoding="utf-8") as arquivo:
        json.dump({**SERVICOS, **mudancas}, arquivo)


def servico(ordem=1, nome="x", **extra):
    return {"order": ordem, "name": nome, "description": "X", **extra}


# --- services.json ----------------------------------------------------------

@pytest.mark.parametrize("mudancas, trecho", [
    ({"services": [servico(1, "a"), servico(1, "b")]}, '"order" 1 duplicado'),
    ({"services": [servico(nome="  ")]}, '"name" vazio'),
    ({"services": [servico(nome="--now")]}, "caracteres não permitidos"),
    ({"services": [servico(1, "a"), servico(2, "A")]}, "duplicado"),
    ({"services": [servico("1")]}, "número inteiro"),
    ({"services": []}, "pelo menos um serviço"),
    ({"check_interval_min": 0}, "check_interval_min"),
    ({"mailalert": ["sem-arroba"]}, "mailalert"),
])
def test_json_invalido(painel, mudancas, trecho):
    gravar(painel, **mudancas)
    with pytest.raises(services_config.ErroServicos, match=trecho):
        services_config.carregar(painel.caminho)


def test_recarregar_invalido_mantem_configuracao(painel, logado):
    gravar(painel, services=[])
    assert "pelo menos um serviço" in postar(logado, "/servicos/recarregar").get_data(as_text=True)
    assert len(painel.config.servicos) == 3
    gravar(painel, services=[servico()])
    assert "Configuração recarregada" in postar(logado, "/servicos/recarregar").get_data(as_text=True)
    assert len(painel.config.servicos) == 1


# --- Tela -------------------------------------------------------------------

def test_tela_na_ordem_com_status_e_icones(logado, ger):
    html = logado.get("/servicos/tabela", headers=HTMX).get_data(as_text=True)
    assert html.index("Serviço A") < html.index("Serviço B") < html.index("Serviço C")
    assert "every 30s" in html

    def disponiveis(ordem):
        return {acao for acao, resto in re.findall(
            rf'<button type="button" id="servico-{ordem}-(\w+)"([^>]*)>', html) if "disabled" not in resto}
    assert "status-ativo" in html and disponiveis(1) == {"parar", "desabilitar"}
    assert "status-parado" in html and disponiveis(2) == {"ativar", "desabilitar"}
    assert "status-desligado" in html and disponiveis(3) == {"ativar"}
    del ger.estados["svc-a"]
    assert "status-desconhecido" in logado.get("/servicos").get_data(as_text=True)


def test_confirmacao_antes_da_acao(logado, ger):
    modal = logado.get("/servicos/servico/svc-a/parar", headers=HTMX).get_data(as_text=True)
    assert "Parar Serviço A?" in modal and "<dialog" in modal
    assert "Parar todos os serviços?" in logado.get("/servicos/lote/parar").get_data(as_text=True)
    assert ger.comandos == []


def test_nome_fora_do_json_e_recusado(logado, ger):
    ger.estados["Spooler"] = "ativo"
    assert postar(logado, "/servicos/servico/Spooler/parar").status_code == 404
    assert postar(logado, "/servicos/servico/svc-a/excluir").status_code == 404
    assert postar(logado, "/servicos/lote/desabilitar").status_code == 404
    assert ger.comandos == []


# --- Ações ------------------------------------------------------------------

def test_acoes_individuais_e_log(logado, painel, ger, caplog):
    caplog.set_level(logging.INFO, "acoes")
    assert postar(logado, "/servicos/servico/svc-c/ativar").status_code == 200
    assert esperar(painel).ok
    assert ger.comandos == [("habilitar", "svc-c"), ("iniciar", "svc-c")]
    postar(logado, "/servicos/servico/svc-a/desabilitar")
    assert esperar(painel).ok
    assert ger.comandos[2:] == [("parar", "svc-a"), ("desabilitar", "svc-a")]
    assert "usuario=ana@teste.local servico=svc-c acao=ativar resultado=sucesso" in caplog.text


def test_acao_indisponivel(painel, ger):
    painel.executar(painel.config.buscar("svc-a"), "ativar", "ana")
    resultado = esperar(painel)
    assert not resultado.ok and "indisponível" in resultado.titulo and ger.comandos == []


def test_ativar_todos_em_ordem_ignora_desligado(logado, painel, ger):
    ger.estados["svc-a"] = "parado"
    postar(logado, "/servicos/lote/ativar")
    resultado = esperar(painel)
    assert resultado.ok and "Serviço C: ignorado (Desligado)" in resultado.detalhes
    assert ger.comandos == [("iniciar", "svc-a"), ("iniciar", "svc-b")]
    assert "ignorado (Desligado)" in logado.get("/servicos").get_data(as_text=True)


def test_parar_todos_em_ordem_inversa(painel, ger):
    ger.estados.update({"svc-b": "ativo", "svc-c": "ativo"})
    painel.executar_lote("parar", "ana")
    assert esperar(painel).ok
    assert ger.comandos == [("parar", "svc-c"), ("parar", "svc-b"), ("parar", "svc-a")]


def test_lote_interrompe_na_falha_e_no_timeout(painel, ger):
    ger.estados.update({"svc-a": "parado", "svc-c": "parado"})
    ger.falhar.add(("iniciar", "svc-a"))
    painel.executar_lote("ativar", "ana")
    resultado = esperar(painel)
    assert not resultado.ok and "Serviço A" in resultado.titulo
    assert ger.comandos == [("iniciar", "svc-a")]
    ger.falhar.clear()
    ger.ignorar.add(("iniciar", "svc-b"))
    painel.executar_lote("ativar", "ana")
    resultado = esperar(painel)
    assert "Serviço B" in resultado.titulo and "tempo esgotado após 1s" in resultado.detalhes[-1]
    assert ("iniciar", "svc-c") not in ger.comandos


def test_bloqueio_durante_a_acao(logado, painel, ger):
    ger.ignorar.add(("iniciar", "svc-b"))
    html = postar(logado, "/servicos/servico/svc-b/ativar").get_data(as_text=True)
    assert "every 2s" in html and "Ação em andamento" in html and "servico-2-" not in html
    with pytest.raises(Ocupado):
        painel.executar(painel.config.buscar("svc-b"), "ativar", "ana")
    with pytest.raises(Ocupado):
        painel.executar_lote("parar", "ana")
    with pytest.raises(Ocupado):
        painel.recarregar()
    esperar(painel)
    painel.executar_lote("ativar", "ana")
    assert all(not linha["acoes"] for linha in painel.situacao()["linhas"])
    esperar(painel)


# --- Monitor ----------------------------------------------------------------

def modelos(emails):
    return [e["modelo"] for e in emails]


def test_queda_gera_um_email_e_volta_gera_normalizado(painel, ger, emails):
    painel.verificar()
    assert emails == []
    ger.estados["svc-a"] = "parado"
    painel.verificar()
    painel.verificar()
    assert modelos(emails) == ["servico_caiu"]
    assert emails[0]["para"] == ("alerta@teste.local",)
    assert (emails[0]["anterior"], emails[0]["atual"]) == ("Ativo", "Parado")
    ger.estados["svc-a"] = "ativo"
    painel.verificar()
    painel.verificar()
    assert modelos(emails) == ["servico_caiu", "servico_normalizado"]


def test_desconhecido_tambem_alerta(painel, ger, emails):
    painel.verificar()
    del ger.estados["svc-a"]
    painel.verificar()
    ger.estados["svc-a"] = "parado"
    painel.verificar()
    assert modelos(emails) == ["servico_caiu"]


def test_envio_que_falhou_e_repetido(painel, ger, emails):
    painel.verificar()
    ger.estados["svc-a"], emails.ok = "parado", False
    painel.verificar()
    emails.ok = True
    painel.verificar()
    painel.verificar()
    assert modelos(emails) == ["servico_caiu"]


def test_parada_pelo_painel_nao_alerta(painel, ger, emails):
    painel.verificar()
    painel.executar(painel.config.buscar("svc-a"), "parar", "ana")
    esperar(painel)
    painel.verificar()
    assert emails == []
    # Depois de ativado de novo, uma queda real volta a alertar
    painel.executar(painel.config.buscar("svc-a"), "ativar", "ana")
    esperar(painel)
    ger.estados["svc-a"] = "parado"
    painel.verificar()
    assert modelos(emails) == ["servico_caiu"]


def test_parada_do_painel_que_termina_apos_o_timeout_nao_alerta(painel, ger, emails):
    painel.verificar()
    ger.ignorar.add(("parar", "svc-a"))
    painel.executar(painel.config.buscar("svc-a"), "parar", "ana")
    assert not esperar(painel).ok
    painel.verificar()
    ger.estados["svc-a"] = "parado"
    painel.verificar()
    assert emails == []


def test_parada_recusada_pelo_sistema_nao_esconde_queda(painel, ger, emails):
    painel.verificar()
    ger.falhar.add(("parar", "svc-a"))
    painel.executar(painel.config.buscar("svc-a"), "parar", "ana")
    assert not esperar(painel).ok
    ger.estados["svc-a"] = "parado"
    painel.verificar()
    assert modelos(emails) == ["servico_caiu"]


@pytest.mark.parametrize("modelo", ["servico_caiu", "servico_normalizado"])
def test_modelos_de_email(app, painel, modelo):
    dados = dict(servico=painel.config.servicos[0], anterior="Ativo", atual="Parado", quando="agora")
    for extensao in ("txt", "html"):
        with app.app_context():
            texto = render_template(f"email/{modelo}.{extensao}", **dados)
        assert all(parte in texto for parte in ("Serviço A", "svc-a", "Ativo", "Parado", "agora"))


# --- Sistema operacional ----------------------------------------------------

@pytest.mark.skipif(sys.platform != "win32", reason="somente Windows")
def test_windows_consulta_real():
    ger = GerenciadorWindows()
    assert ger.status("EventLog") == "ativo"
    assert ger.status("servico-que-nao-existe") == "desconhecido"


@pytest.mark.parametrize("saida, esperado", [
    ("LoadState=loaded\nActiveState=active\nUnitFileState=enabled", "ativo"),
    ("LoadState=loaded\nActiveState=failed\nUnitFileState=enabled", "parado"),
    ("LoadState=loaded\nActiveState=inactive\nUnitFileState=disabled", "desligado"),
    ("LoadState=not-found\nActiveState=inactive\nUnitFileState=", "desconhecido"),
])
def test_linux_status(monkeypatch, saida, esperado):
    chamadas = []

    def run(args, **kwargs):
        chamadas.append(args)
        assert "shell" not in kwargs
        return subprocess.CompletedProcess(args, 0, saida, "")
    monkeypatch.setattr(subprocess, "run", run)
    assert GerenciadorLinux().status("svc") == esperado
    assert chamadas[0][-2:] == ["--", "svc"]
