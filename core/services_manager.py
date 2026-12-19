"""Controle dos serviços do sistema operacional (Windows e Linux)."""
import subprocess
import sys
from contextlib import contextmanager

ATIVO, PARADO, DESLIGADO, DESCONHECIDO = "ativo", "parado", "desligado", "desconhecido"


class ErroServico(Exception):
    """Falha ao consultar ou controlar um serviço."""


class GerenciadorWindows:
    """Usa a API de serviços do Windows via pywin32."""

    def __init__(self):
        import pywintypes
        import win32service
        self._ws = win32service
        self._erro_api = pywintypes.error

    @contextmanager
    def _abrir(self, nome, acesso):
        ws = self._ws
        try:
            scm = ws.OpenSCManager(None, None, ws.SC_MANAGER_CONNECT)
            try:
                servico = ws.OpenService(scm, nome, acesso)
                try:
                    yield servico
                finally:
                    ws.CloseServiceHandle(servico)
            finally:
                ws.CloseServiceHandle(scm)
        except self._erro_api as erro:
            if erro.winerror == 5:
                raise ErroServico("acesso negado; execute a aplicação com uma conta "
                                  "que possa controlar serviços") from erro
            raise ErroServico(erro.strerror) from erro

    def status(self, nome):
        ws = self._ws
        try:
            with self._abrir(nome, ws.SERVICE_QUERY_STATUS | ws.SERVICE_QUERY_CONFIG) as servico:
                estado = ws.QueryServiceStatus(servico)[1]
                inicio = ws.QueryServiceConfig(servico)[1]
        except ErroServico:
            return DESCONHECIDO
        # Enquanto está parando, o serviço ainda não é considerado Parado
        if estado in (ws.SERVICE_RUNNING, ws.SERVICE_STOP_PENDING):
            return ATIVO
        return DESLIGADO if inicio == ws.SERVICE_DISABLED else PARADO

    def iniciar(self, nome):
        with self._abrir(nome, self._ws.SERVICE_START) as servico:
            try:
                self._ws.StartService(servico, None)
            except self._erro_api as erro:
                if erro.winerror != 1056:  # já está em execução
                    raise

    def parar(self, nome):
        with self._abrir(nome, self._ws.SERVICE_STOP) as servico:
            try:
                self._ws.ControlService(servico, self._ws.SERVICE_CONTROL_STOP)
            except self._erro_api as erro:
                if erro.winerror != 1062:  # já está parado
                    raise

    def _tipo_inicio(self, nome, tipo):
        ws = self._ws
        with self._abrir(nome, ws.SERVICE_CHANGE_CONFIG) as servico:
            ws.ChangeServiceConfig(servico, ws.SERVICE_NO_CHANGE, tipo, ws.SERVICE_NO_CHANGE,
                                   None, None, False, None, None, None, None)

    def habilitar(self, nome):
        self._tipo_inicio(nome, self._ws.SERVICE_AUTO_START)

    def desabilitar(self, nome):
        self._tipo_inicio(nome, self._ws.SERVICE_DISABLED)


class GerenciadorLinux:
    """Usa o systemctl, sempre com lista de argumentos e sem shell."""

    def _executar(self, *args):
        try:
            return subprocess.run(["systemctl", "--no-ask-password", *args],
                                  capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired) as erro:
            raise ErroServico(f"systemctl não respondeu: {erro}") from erro

    def _comando(self, *args):
        resultado = self._executar(*args)
        if resultado.returncode:
            raise ErroServico(resultado.stderr.strip() or f"systemctl saiu com {resultado.returncode}")

    def status(self, nome):
        try:
            saida = self._executar(
                "show", "--property=LoadState,ActiveState,UnitFileState", "--", nome)
        except ErroServico:
            return DESCONHECIDO
        dados = dict(linha.split("=", 1) for linha in saida.stdout.splitlines() if "=" in linha)
        if saida.returncode or dados.get("LoadState") not in ("loaded", "masked"):
            return DESCONHECIDO
        if dados.get("ActiveState") in ("active", "reloading", "deactivating"):
            return ATIVO
        return DESLIGADO if dados.get("UnitFileState") in ("disabled", "masked") else PARADO

    def iniciar(self, nome):
        self._comando("start", "--no-block", "--", nome)

    def parar(self, nome):
        self._comando("stop", "--no-block", "--", nome)

    def habilitar(self, nome):
        self._comando("enable", "--", nome)

    def desabilitar(self, nome):
        self._comando("disable", "--", nome)


def criar_gerenciador():
    return GerenciadorWindows() if sys.platform == "win32" else GerenciadorLinux()
