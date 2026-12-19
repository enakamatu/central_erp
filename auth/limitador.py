"""Contador simples em memória para limitar tentativas por IP."""
import threading
import time


class Limitador:
    def __init__(self, maximo, janela_seg):
        self.maximo = maximo
        self.janela = janela_seg
        self._tentativas = {}
        self._trava = threading.Lock()

    def _limpar(self):
        corte = time.monotonic() - self.janela
        for chave, tempos in list(self._tentativas.items()):
            recentes = [t for t in tempos if t > corte]
            if recentes:
                self._tentativas[chave] = recentes
            else:
                del self._tentativas[chave]

    def bloqueado(self, chave):
        with self._trava:
            self._limpar()
            return len(self._tentativas.get(chave, ())) >= self.maximo

    def registrar(self, chave):
        with self._trava:
            self._tentativas.setdefault(chave, []).append(time.monotonic())

    def zerar(self, chave):
        with self._trava:
            self._tentativas.pop(chave, None)
