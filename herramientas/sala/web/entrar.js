"use strict";
(function () {
  var tema = new URLSearchParams(location.search).get("tema") || localStorage.getItem("sala-tema");
  if (tema === "claro" || tema === "oscuro") document.documentElement.dataset.tema = tema;
  var form = document.getElementById("formulario");
  var msg = document.getElementById("mensaje");
  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    msg.textContent = "Comprobando…";
    fetch("/api/entrar", {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ clave: document.getElementById("clave").value })
    }).then(function (r) {
      if (r.ok) { location.replace("/"); return; }
      document.getElementById("clave").value = "";
      msg.textContent = r.status === 429 ? "Demasiados intentos. Espera un minuto."
        : r.status === 401 ? "Clave incorrecta." : "No se pudo entrar (error " + r.status + ").";
    }).catch(function () { msg.textContent = "Sin conexión con la sala."; });
  });
})();
