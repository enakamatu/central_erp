"""Ponto de entrada: Waitress em produção, servidor do Flask em desenvolvimento."""
import logging
import sys

from app import create_app
from config import ErroConfiguracao
from core.services_config import ErroServicos

log = logging.getLogger("run")


def main():
    try:
        app = create_app()
    except (ErroConfiguracao, ErroServicos) as erro:
        sys.exit(str(erro))
    cfg = app.config
    app.extensions["painel"].iniciar_monitor()

    if cfg["HTTPS_ENABLED"]:
        # O Waitress não fala TLS: HTTPS sem proxy usa o servidor do Werkzeug
        log.warning("HTTPS direto na porta %s. Em produção, prefira um proxy reverso.",
                    cfg["HTTPS_PORT"])
        app.run(cfg["HTTP_HOST"], cfg["HTTPS_PORT"], debug=False, threaded=True,
                ssl_context=(cfg["SSL_CERT_PATH"], cfg["SSL_KEY_PATH"]))
    elif cfg["APP_ENV"] == "development":
        app.config["TEMPLATES_AUTO_RELOAD"] = True
        app.run(cfg["HTTP_HOST"], cfg["HTTP_PORT"], debug=False, threaded=True)
    else:
        from waitress import serve
        log.info("Waitress em %s:%s", cfg["HTTP_HOST"], cfg["HTTP_PORT"])
        # Os cabeçalhos X-Forwarded-* são filtrados pelo ProxyLocal, em app.py
        serve(app, host=cfg["HTTP_HOST"], port=cfg["HTTP_PORT"], threads=8,
              clear_untrusted_proxy_headers=False)


if __name__ == "__main__":
    main()
