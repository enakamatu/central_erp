"""Comandos de terminal."""
import click
from flask.cli import with_appcontext

from auth import usuarios


@click.command("criar-usuario")
@click.option("--nome", prompt="Nome")
@click.option("--email", prompt="E-mail")
@click.password_option("--senha", prompt="Senha", confirmation_prompt="Repita a senha")
@with_appcontext
def criar_usuario(nome, email, senha):
    """Cadastra um usuário com acesso à aplicação."""
    nome, email = nome.strip(), usuarios.normalizar_email(email)
    if not nome:
        raise click.ClickException("Informe o nome.")
    if not usuarios.email_valido(email):
        raise click.ClickException("E-mail inválido.")
    erro = usuarios.validar_senha(senha, senha)
    if erro:
        raise click.ClickException(erro)
    if usuarios.por_email(email):
        raise click.ClickException("Já existe um usuário com este e-mail.")
    usuarios.criar(nome, email, senha)
    click.echo(f"Usuário {email} criado.")
