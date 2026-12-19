"""Carrega e valida os parâmetros do .env."""
import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent


class ErroConfiguracao(Exception):
    """Parâmetro ausente ou inválido."""


def carregar(env=None):
    """Devolve o dicionário de configuração do Flask ou lança ErroConfiguracao."""
    if env is None:
        load_dotenv(BASE_DIR / ".env")
        env = os.environ
    erros = []

    def texto(nome, padrao=""):
        return (env.get(nome) or "").strip() or padrao

    def obrigatorio(nome):
        valor = texto(nome)
        if not valor:
            erros.append(f"{nome} é obrigatório")
        return valor

    def inteiro(nome, padrao, maximo=None):
        valor = texto(nome, str(padrao))
        if not valor.isdecimal() or int(valor) < 1 or (maximo and int(valor) > maximo):
            faixa = f"entre 1 e {maximo}" if maximo else "maior que zero"
            erros.append(f"{nome} deve ser um número inteiro {faixa}")
            return padrao
        return int(valor)

    def booleano(nome, padrao):
        valor = texto(nome, padrao).lower()
        if valor not in ("true", "false"):
            erros.append(f"{nome} deve ser true ou false")
        return valor == "true"

    def opcao(nome, padrao, validos):
        valor = texto(nome, padrao)
        if valor not in validos:
            erros.append(f"{nome} deve ser um destes: {', '.join(validos)}")
        return valor

    def caminho(valor):
        return str(BASE_DIR / valor) if valor else ""

    cfg = {
        "APP_ENV": opcao("APP_ENV", "production", ("development", "production")),
        "SECRET_KEY": obrigatorio("SECRET_KEY"),
        "LOG_LEVEL": opcao("LOG_LEVEL", "INFO", ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")),
        "LOG_DIR": str(BASE_DIR / "logs"),
        "LIBSQL_PATH": caminho(texto("LIBSQL_PATH", "data/app.db")),
        "SERVICES_JSON": str(BASE_DIR / "config" / "services.json"),
        "HTTP_HOST": texto("HTTP_HOST", "0.0.0.0"),
        "HTTP_PORT": inteiro("HTTP_PORT", 8080, 65535),
        "HTTPS_ENABLED": booleano("HTTPS_ENABLED", "false"),
        "HTTPS_PORT": inteiro("HTTPS_PORT", 8443, 65535),
        "SSL_CERT_PATH": caminho(texto("SSL_CERT_PATH")),
        "SSL_KEY_PATH": caminho(texto("SSL_KEY_PATH")),
        "SMTP_HOST": texto("SMTP_HOST"),
        "SMTP_PORT": inteiro("SMTP_PORT", 587, 65535),
        "SMTP_USER": texto("SMTP_USER"),
        "SMTP_PASSWORD": env.get("SMTP_PASSWORD") or "",
        "SMTP_USE_TLS": booleano("SMTP_USE_TLS", "true"),
        "MAIL_FROM": texto("MAIL_FROM"),
        "APP_BASE_URL": obrigatorio("APP_BASE_URL").rstrip("/"),
        "SESSION_TIMEOUT_MIN": inteiro("SESSION_TIMEOUT_MIN", 60),
        "RESET_TOKEN_EXPIRY_MIN": inteiro("RESET_TOKEN_EXPIRY_MIN", 30),
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        # O token CSRF vale enquanto a sessão existir
        "WTF_CSRF_TIME_LIMIT": None,
        "MAX_CONTENT_LENGTH": 1024 * 1024,
    }
    cfg["PERMANENT_SESSION_LIFETIME"] = timedelta(minutes=cfg["SESSION_TIMEOUT_MIN"])

    if cfg["SECRET_KEY"] and len(cfg["SECRET_KEY"]) < 32:
        erros.append("SECRET_KEY deve ter pelo menos 32 caracteres")
    if cfg["APP_BASE_URL"] and not cfg["APP_BASE_URL"].startswith(("http://", "https://")):
        erros.append("APP_BASE_URL deve começar com http:// ou https://")
    if cfg["HTTPS_ENABLED"]:
        for nome in ("SSL_CERT_PATH", "SSL_KEY_PATH"):
            if not cfg[nome] or not Path(cfg[nome]).is_file():
                erros.append(f"{nome} deve apontar para um arquivo existente quando HTTPS_ENABLED=true")
    if erros:
        raise ErroConfiguracao("Configuração inválida no .env:\n  - " + "\n  - ".join(erros))
    return cfg
