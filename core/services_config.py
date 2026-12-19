"""Leitura e validação do config/services.json."""
import json
import re
from dataclasses import dataclass

from auth.usuarios import email_valido


class ErroServicos(Exception):
    """services.json ausente ou inválido."""


@dataclass(frozen=True)
class Servico:
    ordem: int
    nome: str
    descricao: str


@dataclass(frozen=True)
class ConfigServicos:
    emails: tuple
    intervalo_min: int
    timeout_seg: int
    servicos: tuple  # em ordem crescente de "order"

    def buscar(self, nome):
        """Só serviços do JSON podem ser controlados (evita injeção de comando)."""
        return next((s for s in self.servicos if s.nome == nome), None)


def _positivo(valor):
    return _inteiro(valor) and valor > 0


def _inteiro(valor):
    return isinstance(valor, int) and not isinstance(valor, bool)


def carregar(caminho):
    try:
        with open(caminho, encoding="utf-8-sig") as arquivo:
            dados = json.load(arquivo)
    except FileNotFoundError:
        raise ErroServicos(f"services.json não encontrado em {caminho}") from None
    except json.JSONDecodeError as erro:
        raise ErroServicos(
            f"services.json não é um JSON válido (linha {erro.lineno}, coluna {erro.colno})") from None
    except (OSError, UnicodeDecodeError) as erro:
        raise ErroServicos(f"Não foi possível ler o services.json: {erro}") from None
    if not isinstance(dados, dict):
        raise ErroServicos("services.json inválido: o conteúdo deve ser um objeto")

    erros = []
    emails = dados.get("mailalert", [])
    if not isinstance(emails, list) or not all(isinstance(e, str) and email_valido(e) for e in emails):
        erros.append('"mailalert" deve ser uma lista de e-mails válidos')
        emails = []
    intervalo = dados.get("check_interval_min", 15)
    if not _positivo(intervalo):
        erros.append('"check_interval_min" deve ser um inteiro maior que zero')
    timeout = dados.get("action_timeout_sec", 60)
    if not _positivo(timeout):
        erros.append('"action_timeout_sec" deve ser um inteiro maior que zero')

    itens = dados.get("services")
    if not isinstance(itens, list) or not itens:
        erros.append('"services" deve ser uma lista com pelo menos um serviço')
        itens = []
    servicos, ordens, nomes = [], set(), set()
    for posicao, item in enumerate(itens, 1):
        if not isinstance(item, dict):
            erros.append(f"serviço {posicao}: deve ser um objeto")
            continue
        ordem, nome, descricao = item.get("order"), item.get("name"), item.get("description")
        if not _inteiro(ordem):
            erros.append(f'serviço {posicao}: "order" deve ser um número inteiro')
        elif ordem in ordens:
            erros.append(f'serviço {posicao}: "order" {ordem} duplicado')
        else:
            ordens.add(ordem)
        nome = nome.strip() if isinstance(nome, str) else ""
        if not nome:
            erros.append(f'serviço {posicao}: "name" vazio')
        elif not re.fullmatch(r"[^-/\\\x00-\x1f][^/\\\x00-\x1f]*", nome):
            erros.append(f'serviço {posicao}: "name" contém caracteres não permitidos')
        elif nome.lower() in nomes:
            erros.append(f'serviço {posicao}: "name" {nome} duplicado')
        nomes.add(nome.lower())
        descricao = " ".join(descricao.split()) if isinstance(descricao, str) else ""
        servicos.append(Servico(ordem, nome, descricao or nome))
    if erros:
        raise ErroServicos("services.json inválido: " + "; ".join(erros))
    servicos.sort(key=lambda s: s.ordem)
    return ConfigServicos(tuple(emails), intervalo, timeout, tuple(servicos))
