// Carregado no <head>, antes do CSS pintar a tela, para não piscar o tema errado
(function () {
  var salvo = null;
  try { salvo = localStorage.getItem("tema"); } catch (e) { /* armazenamento bloqueado */ }
  var escuro = window.matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme =
    salvo === "claro" || salvo === "escuro" ? salvo : (escuro ? "escuro" : "claro");
})();
