"""Estado do painel: configuração, ações em segundo plano e agendamento."""
import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler

from core import services_config
from core.monitor import Monitor, ROTULOS
from core.services_manager import (
    ATIVO, DESCONHECIDO, DESLIGADO, PARADO, ErroServico, criar_gerenciador)

log = logging.getLogger(__name__)
log_acoes = logging.getLogger("acoes")

DISPONIVEIS = {
    ATIVO: {"parar", "desabilitar"},
    PARADO: {"ativar", "desabilitar"},
    DESLIGADO: {"ativar"},
    DESCONHECIDO: set(),
}
ACOES = {"ativar": "Ativar", "parar": "Parar", "desabilitar": "Desabilitar"}
STATUS_FINAL = {"ativar": ATIVO, "parar": PARADO, "desabilitar": DESLIGADO}


class Ocupado(Exception):
    """Já existe uma ação em andamento que impede a nova."""


@dataclass
class Resultado:
    id: int
    ok: bool
    titulo: str
    detalhes: list


class Painel:
    INTERVALO_ESPERA = 1.0  # segundos entre leituras enquanto aguarda o serviço

    def __init__(self, app, gerenciador=None):
        self.app = app
        self.caminho = app.config["SERVICES_JSON"]
        self.config = services_config.carregar(self.caminho)
        self.gerenciador = gerenciador or criar_gerenciador()
        self.monitor = Monitor(self.gerenciador)
        self.agendador = None
        self.resultado = None
        self._ocupados = set()  # nomes com ação em andamento
        self._lote = None       # ação em lote em andamento
        self._trava = threading.Lock()

    # --- Consulta -----------------------------------------------------------

    def situacao(self):
        """Dados da tela: status lido na hora e o que está bloqueado."""
        with self._trava:
            ocupados, lote, resultado, config = (
                set(self._ocupados), self._lote, self.resultado, self.config)
        linhas = []
        for servico in config.servicos:
            status = self.gerenciador.status(servico.nome)
            carregando = servico.nome in ocupados
            linhas.append({"servico": servico, "status": status, "rotulo": ROTULOS[status],
                           "carregando": carregando,
                           "acoes": set() if lote or carregando else DISPONIVEIS[status]})
        return {"linhas": linhas, "lote": lote, "ocupado": bool(lote or ocupados),
                "resultado": resultado, "verificado_em": datetime.now().strftime("%H:%M:%S")}

    def recarregar(self):
        """Relê o services.json. Se for inválido, a configuração atual continua valendo."""
        with self._trava:
            if self._lote or self._ocupados:
                raise Ocupado("Aguarde o fim da ação em andamento para recarregar.")
            self.config = services_config.carregar(self.caminho)
            intervalo = self.config.intervalo_min
        if self.agendador:
            self.agendador.reschedule_job("monitor", trigger="interval", minutes=intervalo)

    # --- Ações --------------------------------------------------------------

    def executar(self, servico, acao, usuario):
        with self._trava:
            if self._lote or servico.nome in self._ocupados:
                raise Ocupado("Já existe uma ação em andamento para este serviço.")
            self._ocupados.add(servico.nome)
            self.resultado = None
            config = self.config

        def liberar():
            self._ocupados.discard(servico.nome)
        self._em_segundo_plano(
            lambda: self._tarefa_individual(config, servico, acao, usuario), liberar)

    def executar_lote(self, acao, usuario):
        with self._trava:
            if self._lote or self._ocupados:
                raise Ocupado("Aguarde o fim da ação em andamento.")
            self._lote = acao
            self.resultado = None
            config = self.config

        def liberar():
            self._lote = None
            self._ocupados.clear()
        self._em_segundo_plano(lambda: self._tarefa_lote(config, acao, usuario), liberar)

    def _em_segundo_plano(self, tarefa, liberar):
        def executar():
            resultado = (False, "Erro inesperado na ação. Consulte o log da aplicação.", [])
            try:
                with self.app.app_context():
                    resultado = tarefa()
            except Exception:
                log.exception("Erro inesperado na ação")
            finally:
                with self._trava:
                    liberar()
                    self.resultado = Resultado(time.time_ns(), *resultado)
        threading.Thread(target=executar, daemon=True).start()

    def _tarefa_individual(self, config, servico, acao, usuario):
        try:
            self._aplicar(config, servico, acao, usuario)
        except ErroServico as erro:
            return False, f"{ACOES[acao]} {servico.descricao} falhou: {erro}", []
        return True, f"{servico.descricao}: {ROTULOS[STATUS_FINAL[acao]]}.", []

    def _tarefa_lote(self, config, acao, usuario):
        """RN02 a RN04: em ordem, esperando cada serviço; a primeira falha interrompe."""
        ativar = acao == "ativar"
        servicos = config.servicos if ativar else config.servicos[::-1]
        final = STATUS_FINAL[acao]
        detalhes = []
        for servico in servicos:
            status = self.gerenciador.status(servico.nome)
            if status == DESLIGADO:
                detalhes.append(f"{servico.descricao}: ignorado (Desligado)")
                self._registrar(usuario, servico, acao, "ignorado (Desligado)")
                continue
            if status == final:
                detalhes.append(f"{servico.descricao}: já estava {ROTULOS[final]}")
                self._registrar(usuario, servico, acao, f"já estava {ROTULOS[final]}")
                continue
            with self._trava:
                self._ocupados.add(servico.nome)
            try:
                self._aplicar(config, servico, acao, usuario)
            except ErroServico as erro:
                detalhes.append(f"{servico.descricao}: {erro}")
                return (False, f"{ACOES[acao]} todos interrompido: falha em {servico.descricao}.",
                        detalhes)
            finally:
                with self._trava:
                    self._ocupados.discard(servico.nome)
            detalhes.append(f"{servico.descricao}: {ROTULOS[final]}")
        return True, f"{ACOES[acao]} todos concluído.", detalhes

    def _aplicar(self, config, servico, acao, usuario):
        """Executa a ação, espera o resultado, registra o log e atualiza o monitor."""
        nome, ger = servico.nome, self.gerenciador
        resultado = "falha: erro inesperado"
        try:
            status = ger.status(nome)
            if acao not in DISPONIVEIS[status]:
                raise ErroServico(f"ação indisponível para o status {ROTULOS[status]}")
            if acao == "ativar":
                self.monitor.marcar_parada(nome, False)
                if status == DESLIGADO:
                    ger.habilitar(nome)
                ger.iniciar(nome)
                self._aguardar(config, nome, {ATIVO})
            else:
                if status == ATIVO:
                    self._parar(config, nome)
                if acao == "desabilitar":
                    ger.desabilitar(nome)
            resultado = "sucesso"
        except ErroServico as erro:
            resultado = f"falha: {erro}"
            raise
        finally:
            self._registrar(usuario, servico, acao, resultado)
            self.monitor.avaliar(servico, config.emails)

    def _parar(self, config, nome):
        self.monitor.marcar_parada(nome, True)
        try:
            self.gerenciador.parar(nome)
        except ErroServico:
            self.monitor.marcar_parada(nome, False)
            raise
        self._aguardar(config, nome, {PARADO, DESLIGADO})

    def _aguardar(self, config, nome, esperados):
        limite = time.monotonic() + config.timeout_seg
        while self.gerenciador.status(nome) not in esperados:
            if time.monotonic() >= limite:
                raise ErroServico(f"tempo esgotado após {config.timeout_seg}s")
            time.sleep(self.INTERVALO_ESPERA)

    @staticmethod
    def _registrar(usuario, servico, acao, resultado):
        """RN06: a data/hora é incluída pelo formato do log."""
        log_acoes.info("usuario=%s servico=%s acao=%s resultado=%s",
                       usuario, servico.nome, acao, " ".join(resultado.split()))

    # --- Monitoramento ------------------------------------------------------

    def verificar(self):
        """RN08: verifica todos os serviços, menos os que estão com ação em andamento."""
        with self.app.app_context():
            config = self.config
            for servico in config.servicos:
                with self._trava:
                    if self._lote or servico.nome in self._ocupados:
                        continue
                try:
                    self.monitor.avaliar(servico, config.emails)
                except Exception:
                    log.exception("Falha ao verificar o serviço %s", servico.nome)

    def iniciar_monitor(self):
        self.agendador = BackgroundScheduler()
        self.agendador.add_job(self.verificar, "interval", id="monitor",
                               minutes=self.config.intervalo_min, max_instances=1,
                               coalesce=True, misfire_grace_time=None,
                               next_run_time=datetime.now().astimezone())
        self.agendador.start()
