// Estado visual da aplicação. Os dados sempre vêm do servidor pelo HTMX.
document.addEventListener("alpine:init", function () {
  Alpine.store("tema", {
    atual: document.documentElement.dataset.theme,
    alternar() {
      this.atual = this.atual === "escuro" ? "claro" : "escuro";
      document.documentElement.dataset.theme = this.atual;
      try { localStorage.setItem("tema", this.atual); } catch (e) { /* segue sem salvar */ }
    },
  });
  // Guarda o resultado já fechado, para ele não voltar na próxima atualização da tabela
  Alpine.store("painel", { dispensado: null });
  Alpine.store("rede", { falha: false });
});

["htmx:sendError", "htmx:responseError", "htmx:timeout"].forEach(function (evento) {
  document.addEventListener(evento, function () { Alpine.store("rede").falha = true; });
});
document.addEventListener("htmx:afterOnLoad", function (e) {
  if (e.detail.successful) Alpine.store("rede").falha = false;
});
