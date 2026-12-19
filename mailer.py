"""Envio de e-mails por SMTP, sempre com versões texto e HTML."""
import logging
import smtplib
import ssl
from email.message import EmailMessage

from flask import current_app, render_template

log = logging.getLogger(__name__)


def configurado():
    return bool(current_app.config["SMTP_HOST"] and current_app.config["MAIL_FROM"])


def enviar(destinatarios, assunto, modelo, **contexto):
    """Renderiza templates/email/<modelo>.txt e .html e envia. Devolve True se enviou."""
    cfg = current_app.config
    if not destinatarios:
        log.warning("E-mail '%s' não enviado: nenhum destinatário", assunto)
        return False
    if not configurado():
        log.error("E-mail '%s' não enviado: SMTP_HOST ou MAIL_FROM não configurado", assunto)
        return False
    msg = EmailMessage()
    msg["Subject"] = assunto
    msg["From"] = cfg["MAIL_FROM"]
    msg["To"] = ", ".join(destinatarios)
    msg.set_content(render_template(f"email/{modelo}.txt", **contexto))
    msg.add_alternative(render_template(f"email/{modelo}.html", **contexto), subtype="html")
    try:
        tls = ssl.create_default_context()
        # A porta 465 usa TLS desde o início; as demais, STARTTLS
        direto = cfg["SMTP_USE_TLS"] and cfg["SMTP_PORT"] == 465
        if direto:
            smtp = smtplib.SMTP_SSL(cfg["SMTP_HOST"], cfg["SMTP_PORT"], timeout=15, context=tls)
        else:
            smtp = smtplib.SMTP(cfg["SMTP_HOST"], cfg["SMTP_PORT"], timeout=15)
        with smtp:
            if cfg["SMTP_USE_TLS"] and not direto:
                smtp.starttls(context=tls)
            if cfg["SMTP_USER"]:
                smtp.login(cfg["SMTP_USER"], cfg["SMTP_PASSWORD"])
            smtp.send_message(msg)
    except (OSError, smtplib.SMTPException):
        log.exception("Falha ao enviar o e-mail '%s'", assunto)
        return False
    log.info("E-mail '%s' enviado para %d destinatário(s)", assunto, len(destinatarios))
    return True
