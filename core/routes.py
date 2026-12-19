"""Rotas dos módulos Serviços, Manutenção e Monitor."""
from flask import abort, current_app, g, redirect, render_template, url_for

import mailer
from auth import login_required
from core import bp
from core.painel import ACOES, Ocupado
from core.services_config import ErroServicos
from web import htmx, responder


def _painel():
    return current_app.extensions["painel"]


def _tela(**contexto):
    """Painel de serviços: fragmento para HTMX, página inteira sem HTMX."""
    return responder("partials/painel.html", "pages/servicos.html", **_painel().situacao(),
                     sem_smtp=not mailer.configurado(), **contexto)


@bp.get("/")
@login_required
def inicio():
    return redirect(url_for("core.servicos"))


@bp.get("/servicos")
@login_required
def servicos():
    return _tela()


@bp.get("/servicos/tabela")
@login_required
def tabela():
    return _tela()


def _confirmacao(**contexto):
    if htmx:
        return render_template("partials/confirmar.html", **contexto)
    return _tela(confirmar=True, **contexto)


def _validar_lote(acao):
    if acao not in ("ativar", "parar"):
        abort(404)


def _validar_servico(nome, acao):
    """Aceita apenas ações conhecidas e nomes presentes no services.json."""
    servico = _painel().config.buscar(nome)
    if not servico or acao not in ACOES:
        abort(404)
    return servico


@bp.get("/servicos/lote/<acao>")
@login_required
def confirmar_lote(acao):
    _validar_lote(acao)
    texto = ("Os serviços serão iniciados um por vez, na ordem configurada. "
             "Serviços desligados serão ignorados." if acao == "ativar" else
             "Os serviços serão parados um por vez, na ordem inversa. "
             "Quem estiver usando o sistema perderá o acesso.")
    return _confirmacao(titulo=f"{ACOES[acao]} todos os serviços?", texto=texto,
                        botao=f"{ACOES[acao]} todos", perigo=acao != "ativar",
                        destino=url_for("core.executar_lote", acao=acao))


@bp.post("/servicos/lote/<acao>")
@login_required
def executar_lote(acao):
    _validar_lote(acao)
    return _executar(lambda: _painel().executar_lote(acao, g.usuario["email"]))


@bp.get("/servicos/servico/<nome>/<acao>")
@login_required
def confirmar_servico(nome, acao):
    servico = _validar_servico(nome, acao)
    texto = {
        "ativar": "O serviço será iniciado. Se estiver desligado, será habilitado antes.",
        "parar": "O serviço será parado e poderá ser ativado de novo pelo painel.",
        "desabilitar": "O serviço será parado e não iniciará mais, nem com o servidor, "
                       "até ser ativado de novo.",
    }[acao]
    return _confirmacao(titulo=f"{ACOES[acao]} {servico.descricao}?", texto=texto,
                        botao=ACOES[acao], perigo=acao != "ativar",
                        destino=url_for("core.executar_servico", nome=nome, acao=acao))


@bp.post("/servicos/servico/<nome>/<acao>")
@login_required
def executar_servico(nome, acao):
    servico = _validar_servico(nome, acao)
    return _executar(lambda: _painel().executar(servico, acao, g.usuario["email"]))


def _executar(acao):
    aviso = None
    try:
        acao()
    except Ocupado as erro:
        aviso = {"ok": False, "texto": str(erro)}
    if htmx or aviso:
        return _tela(aviso=aviso, fechar_modal=True)
    return redirect(url_for("core.servicos"))


@bp.post("/servicos/recarregar")
@login_required
def recarregar():
    try:
        _painel().recarregar()
        aviso = {"ok": True, "texto": "Configuração recarregada."}
    except (ErroServicos, Ocupado) as erro:
        aviso = {"ok": False, "texto": str(erro)}
    return _tela(aviso=aviso)


@bp.get("/manutencao")
@login_required
def manutencao():
    return responder("partials/em_construcao.html", "pages/em_construcao.html", titulo="Manutenção")


@bp.get("/monitor")
@login_required
def monitor():
    return responder("partials/em_construcao.html", "pages/em_construcao.html", titulo="Monitor")
