"""Compara o status dos serviços entre verificações e envia os alertas."""
import logging
import threading
import time
from datetime import datetime

import db
import mailer
from auth.usuarios import agora_iso
from core.services_manager import ATIVO, DESCONHECIDO, PARADO

log = logging.getLogger(__name__)

# Uma parada do painel que estourou o timeout ainda pode terminar neste prazo
TOLERANCIA_PARADA_SEG = 600
ROTULOS = {"ativo": "Ativo", "parado": "Parado", "desligado": "Desligado",
           "desconhecido": "Desconhecido"}


class Monitor:
    def __init__(self, gerenciador):
        self.gerenciador = gerenciador
        self._trava = threading.Lock()

    def marcar_parada(self, nome, parada):
        """RN11: registra que a parada foi pedida pelo painel."""
        with self._trava:
            db.executar(
                "INSERT INTO servico_status (nome, parada_painel_em) VALUES (?, ?) "
                "ON CONFLICT(nome) DO UPDATE SET parada_painel_em = excluded.parada_painel_em",
                (nome, int(time.time()) if parada else 0))

    def avaliar(self, servico, emails):
        """Lê e grava o status atual; envia o e-mail de queda ou de normalização, se couber."""
        with self._trava:
            novo = self.gerenciador.status(servico.nome)
            linha = db.consultar_um(
                "SELECT * FROM servico_status WHERE nome = ?", (servico.nome,)) or {}
            anterior = linha.get("status")
            parada_em = linha.get("parada_painel_em", 0)
            alerta = linha.get("alerta", "nenhum")

            if novo == ATIVO:
                if anterior != ATIVO or time.time() - parada_em > TOLERANCIA_PARADA_SEG:
                    parada_em = 0
                if alerta in ("queda_enviada", "volta_pendente"):
                    enviado = self._enviar("servico_normalizado", "Serviço normalizado",
                                           servico, anterior, novo, emails)
                    alerta = "nenhum" if enviado else "volta_pendente"
                else:
                    alerta = "nenhum"
            elif novo in (PARADO, DESCONHECIDO) and not parada_em:
                # O envio que falhou é tentado de novo na verificação seguinte
                if anterior == ATIVO or alerta == "queda_pendente":
                    enviado = self._enviar("servico_caiu", "Serviço fora do ar",
                                           servico, ATIVO, novo, emails)
                    alerta = "queda_enviada" if enviado else "queda_pendente"

            db.executar(
                "INSERT INTO servico_status (nome, status, verificado_em, parada_painel_em, alerta) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT(nome) DO UPDATE SET status = excluded.status, "
                "verificado_em = excluded.verificado_em, "
                "parada_painel_em = excluded.parada_painel_em, alerta = excluded.alerta",
                (servico.nome, novo, agora_iso(), parada_em, alerta))

    @staticmethod
    def _enviar(modelo, titulo, servico, anterior, novo, emails):
        log.warning("%s: %s (%s -> %s)", titulo, servico.nome, anterior, novo)
        return mailer.enviar(
            emails, f"{titulo}: {servico.descricao}", modelo, servico=servico,
            anterior=ROTULOS.get(anterior, "-"), atual=ROTULOS[novo],
            quando=datetime.now().strftime("%d/%m/%Y %H:%M:%S"))
