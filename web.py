"""Utilitários compartilhados pelas rotas: HTMX, ícones e redirecionamento."""
import re
from functools import lru_cache
from pathlib import Path

from flask import make_response, redirect, render_template
from flask_htmx import HTMX
from markupsafe import Markup

htmx = HTMX()
PASTA_ICONES = Path(__file__).resolve().parent / "static" / "vendor" / "icons"


def responder(partial, pagina, status=200, **contexto):
    """Requisição HTMX recebe só o fragmento; as demais, a página inteira."""
    return render_template(partial if htmx else pagina, **contexto), status


def redirecionar(url, status_htmx=200):
    """Redireciona a página inteira, também quando o pedido veio do HTMX."""
    if htmx:
        resposta = make_response("", status_htmx)
        resposta.headers["HX-Redirect"] = url
        return resposta
    return redirect(url)


@lru_cache(maxsize=None)
def icone(nome, classe="size-4"):
    """SVG local embutido na página, para herdar a cor do texto."""
    svg = (PASTA_ICONES / f"{nome}.svg").read_text(encoding="utf-8")
    svg = re.sub(r"<!--.*?-->", "", svg, flags=re.S).strip()
    return Markup(re.sub(r'class="[^"]*"', f'class="{classe}" aria-hidden="true"', svg, count=1))
