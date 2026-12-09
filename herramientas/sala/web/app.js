"use strict";
/* Sala de control: sin framework, sin CDN. Todo texto de datos va con textContent. */
(function () {
  var params = new URLSearchParams(location.search);
  var DEMO = params.get("demo") === "1";
  var VISTAS = ["ahora", "actividad", "tarea", "hoja", "historial"];
  var COLORES = { blue: 1, cyan: 1, green: 1, orange: 1, pink: 1, purple: 1, red: 1, yellow: 1 };
  var ESTADOS = {
    reposo: "En reposo", pensando: "Pensando", herramienta: "Usando herramienta", esperando: "Esperando",
    permiso: "Pide permiso", sin_respuesta: "Sin respuesta", no_disponible: "No disponible"
  };
  var RESULTADOS = {
    ok: "Hecho", inicio: "En curso", error: "ERROR", permiso: "PERMISO PENDIENTE", aviso: "Aviso",
    cierre: "Cierre de tarea", fin: "Fin", sin_respuesta: "SIN RESPUESTA", bloqueo: "BLOQUEO",
    bloqueado: "BLOQUEO", denegado: "BLOQUEO"
  };
  var MALOS = { error: 1, permiso: 1, sin_respuesta: 1, bloqueo: 1, bloqueado: 1, denegado: 1 };
  var MAX_TEXTO = 500;
  var OPCIONES = ["recomendada", "A", "B", "C", "D", "E", "F"];
  var ESTADOS_ORDEN = { pendiente: "Pendiente", entregada: "Entregada", aplicada: "Aplicada", rechazada: "Rechazada" };
  var ESTADOS_SUPERVISOR = {
    trabajando: "Trabajando", esperando_limite: "Esperando el límite de uso", pausado: "En pausa",
    integrando: "Integrando", parado: "Parado", puerta: "Parado en una puerta", ci_rojo: "CI en rojo"
  };

  var foto = null;
  var vista = "ahora";
  var filtros = { agente: "", herr: "", tarea: "" };
  var tareaSel = "";
  var abiertos = {};
  var cache = {};
  var vistos = null; // {puertas, permisos, eventos}; null hasta la primera foto
  var espera = 2000;
  var fuente = null;

  /* ---------- utilidades ---------- */
  function $(id) { return document.getElementById(id); }
  function h(tag, props, hijos) {
    var el = document.createElement(tag);
    Object.keys(props || {}).forEach(function (k) {
      var v = props[k];
      if (v === null || v === undefined || v === false) return;
      if (/^on/i.test(k) || k === "style") return; // nunca atributos de código ni de estilo
      if (k === "texto") el.textContent = v;
      else el.setAttribute(k, v === true ? "" : String(v));
    });
    [].concat(hijos || []).forEach(function (c) {
      if (c === null || c === undefined || c === false) return;
      el.appendChild(typeof c === "string" || typeof c === "number" ? document.createTextNode(String(c)) : c);
    });
    return el;
  }
  function vaciar(el, hijos) { el.replaceChildren.apply(el, hijos); }
  function segundos(ts) {
    var t = Date.parse(ts);
    return isNaN(t) ? null : Math.max(0, (Date.now() - t) / 1000);
  }
  function relativo(ts) {
    var s = segundos(ts);
    if (s === null) return "—";
    if (s < 10) return "ahora mismo";
    if (s < 60) return "hace " + Math.round(s) + " s";
    if (s < 3600) return "hace " + Math.round(s / 60) + " min";
    if (s < 86400) return "hace " + Math.round(s / 3600) + " h";
    var d = Math.round(s / 86400);
    return "hace " + d + (d === 1 ? " día" : " días");
  }
  function cuando(ts) { return h("time", { "data-ts": ts || "", texto: ts ? relativo(ts) : "—" }); }
  function fechaCorta(f) {
    if (!f) return "sin fecha";
    var d = new Date(String(f).length === 10 ? f + "T00:00:00" : f);
    return isNaN(d) ? "sin fecha" : d.toLocaleDateString("es-ES", { day: "numeric", month: "short", year: "numeric" });
  }
  function plural(n, uno, varios) { return n + " " + (n === 1 ? uno : varios); }
  function claseColor(c) { return COLORES[c] ? "c-" + c : "c-gris"; }
  function avatar(a) {
    return h("span", { class: "avatar " + claseColor(a.color), "aria-hidden": "true",
      texto: (a.nombre || "?").charAt(0).toUpperCase() });
  }
  function anuncia(msg) { var v = $("vivo"); v.textContent = ""; setTimeout(function () { v.textContent = msg; }, 50); }
  function conCache(clave, valor, fn) {
    var s = JSON.stringify(valor);
    if (cache[clave] === s) return;
    cache[clave] = s;
    fn();
  }
  function detalles(clave, titulo, hijos, abiertoPorDefecto) {
    var ab = abiertos[clave] === undefined ? !!abiertoPorDefecto : abiertos[clave];
    var d = h("details", { "data-clave": clave, open: ab }, [h("summary", { texto: titulo })].concat(hijos));
    d.addEventListener("toggle", function () { abiertos[clave] = d.open; });
    return d;
  }

  /* ---------- tema ---------- */
  function aplicaTema(t) {
    document.documentElement.dataset.tema = t;
    var m = document.querySelector('meta[name="theme-color"]');
    if (m) m.setAttribute("content", t === "claro" ? "#f4f6f9" : "#0f1419");
    $("b-tema").textContent = t === "claro" ? "Tema oscuro" : "Tema claro";
  }
  function iniciaTema() {
    var t = params.get("tema");
    if (t !== "claro" && t !== "oscuro") { try { t = localStorage.getItem("sala-tema"); } catch (e) { t = null; } }
    aplicaTema(t === "claro" ? "claro" : "oscuro");
    $("b-tema").addEventListener("click", function () {
      var nuevo = document.documentElement.dataset.tema === "claro" ? "oscuro" : "claro";
      aplicaTema(nuevo);
      try { localStorage.setItem("sala-tema", nuevo); } catch (e) { /* sin almacenamiento */ }
    });
  }

  /* ---------- diálogo propio ---------- */
  var temporizador = null;
  function dialogo(titulo, cuerpo, botones) {
    var d = $("dialogo");
    $("d-titulo").textContent = titulo;
    vaciar($("d-cuerpo"), [].concat(cuerpo));
    vaciar($("d-botones"), (botones || [{ texto: "Cerrar" }]).map(function (b) {
      var el = h("button", { type: "button", class: "boton " + (b.clase || ""), texto: b.texto });
      el.addEventListener("click", function () { if (b.accion) b.accion(); else d.close(); });
      return el;
    }));
    if (!d.open) d.showModal();
  }
  function cierraDialogo() { var d = $("dialogo"); if (d.open) d.close(); }

  /* ---------- API ---------- */
  function api(ruta, cuerpo) {
    var op = { credentials: "same-origin", headers: { "Content-Type": "application/json" } };
    if (cuerpo) { op.method = "POST"; op.body = JSON.stringify(cuerpo); }
    return fetch(ruta, op).then(function (r) {
      if (r.status === 401 && ruta !== "/api/entrar") { location.href = "/entrar"; throw new Error("sesión"); }
      return r.json().catch(function () { return {}; }).then(function (j) { return { estado: r.status, datos: j }; });
    });
  }
  function errorOrden(r) {
    var propio = r.datos && typeof r.datos.error === "string" ? r.datos.error : "";
    var msg = propio || (r.estado === 409 ? "La orden caducó o ya se usó. Vuelve a pedirla."
      : r.estado === 429 ? "Demasiadas órdenes seguidas. Espera un poco."
      : r.estado === 503 ? "La sala no tiene clave configurada."
      : "No se pudo: error " + r.estado + ".");
    dialogo("Orden no realizada", h("p", { texto: msg }));
  }
  function pideEstado() {
    if (DEMO) return dialogo("Estado", h("p", { texto: "Modo demo: no se llama a la API." }));
    api("/api/orden", { orden: "estado" }).then(function (r) {
      if (r.estado !== 200) return errorOrden(r);
      dialogo("Estado del equipo", h("pre", { class: "informe", texto: (r.datos.informe || []).join("\n") }));
    });
  }
  function pideOrden(orden, args, titulo) {
    if (DEMO) return dialogo(titulo, h("p", { texto: "Modo demo: no se envían órdenes." }));
    var cuerpo = { orden: orden };
    if (args) cuerpo.args = args;
    api("/api/orden", cuerpo).then(function (r) {
      if (r.estado !== 200) return errorOrden(r);
      if (!r.datos.confirmar) return dialogo(titulo, h("p", { texto: r.datos.texto || "Hecho." }));
      var resto = r.datos.caduca_s || 60;
      var cuenta = h("p", { id: "d-cuenta", class: "tenue", texto: "Caduca en " + resto + " s." });
      dialogo("Confirma la orden", [h("p", { id: "d-texto", texto: r.datos.texto }), cuenta], [
        { texto: "Cancelar", accion: cierraDialogo },
        { texto: "Confirmar", clase: "primario", accion: function () {
          api("/api/orden", { orden: orden, token: r.datos.token }).then(function (r2) {
            if (r2.estado !== 200) return errorOrden(r2);
            dialogo("Hecho", h("p", { texto: r2.datos.texto || "Orden hecha." }));
            cargaFoto();
          });
        } }
      ]);
      var primero = document.querySelector("#d-botones button");
      if (primero) primero.focus();
      clearInterval(temporizador);
      temporizador = setInterval(function () {
        resto -= 1;
        if (resto <= 0) { clearInterval(temporizador); cuenta.textContent = "La orden caducó. Vuelve a pedirla."; }
        else cuenta.textContent = "Caduca en " + resto + " s.";
      }, 1000);
    });
  }
  function pidePausa() { pideOrden(foto && foto.pausa ? "anular_pausa" : "pausar", null, "Pausa"); }

  /* Formularios de las órdenes con argumentos: etiquetas, ayuda enlazada y contador */
  function campoTexto(id, etiqueta, ayuda, obligatorio) {
    var inp = h("input", { id: id, type: "text", maxlength: MAX_TEXTO, autocomplete: "off",
      "aria-describedby": id + "-ayuda " + id + "-cuenta", required: obligatorio });
    var cuenta = h("span", { id: id + "-cuenta", class: "tenue", texto: "0/" + MAX_TEXTO });
    inp.addEventListener("input", function () { cuenta.textContent = inp.value.length + "/" + MAX_TEXTO; });
    return { input: inp, nodo: h("p", {}, [h("label", { for: id, texto: etiqueta }), h("br"), inp, h("br"),
      h("span", { id: id + "-ayuda", class: "nota", texto: ayuda + " " }), cuenta]) };
  }
  function formulario(titulo, campos, boton, alEnviar) {
    var aviso = h("p", { id: "d-error", class: "tenue", role: "alert" });
    dialogo(titulo, campos.map(function (c) { return c.nodo; }).concat([aviso]), [
      { texto: "Cancelar", accion: cierraDialogo },
      { texto: boton, clase: "primario", accion: function () {
        var msg = alEnviar(aviso);
        if (msg) { aviso.textContent = msg; return; }
      } }
    ]);
    var p = campos[0] && campos[0].input;
    if (p) p.focus();
  }
  function una(v) { return !/[\r\n]/.test(v); }
  function pideReanudar() { pideOrden("reanudar", {}, "Reanudar"); }
  function pideSiguiente() {
    var c = campoTexto("c-tarea", "Tarea concreta (opcional)", "Formato 1.0. Vacío: la siguiente según la hoja.", false);
    c.input.setAttribute("maxlength", "10");
    formulario("Siguiente tarea", [c], "Pedir", function () {
      var v = c.input.value.trim();
      if (v && !/^\d+\.\d+$/.test(v)) return "La tarea debe tener el formato 1.0.";
      cierraDialogo();
      pideOrden("siguiente_tarea", v ? { tarea: v } : {}, "Siguiente tarea");
    });
    $("c-tarea-cuenta").textContent = "";
  }
  function pideLibre() {
    var c = campoTexto("c-libre", "Texto de la orden", "Una sola línea, hasta " + MAX_TEXTO + " caracteres.", true);
    formulario("Orden libre", [c], "Enviar", function () {
      var v = c.input.value.trim();
      if (!v) return "Escribe el texto de la orden.";
      if (v.length > MAX_TEXTO || !una(v)) return "Una sola línea de " + MAX_TEXTO + " caracteres como mucho.";
      cierraDialogo();
      pideOrden("orden_libre", { texto: v }, "Orden libre");
    });
  }
  function pideResponder(p) {
    var delTarea = (foto && foto.puertas || []).filter(function (x) { return x.tarea === p.tarea; });
    var indice = delTarea.indexOf(p);
    if (indice < 0) indice = 0;
    var sel = h("select", { id: "c-opcion", "aria-describedby": "c-opcion-ayuda" },
      OPCIONES.map(function (o) { return h("option", { value: o, texto: o === "recomendada" ? "La recomendada" : "Opción " + o }); }));
    var nota = campoTexto("c-nota", "Nota (opcional)", "Una sola línea.", false);
    var selNodo = h("p", {}, [h("label", { for: "c-opcion", texto: "Opción" }), h("br"), sel, h("br"),
      h("span", { id: "c-opcion-ayuda", class: "nota", texto: "Puerta de la tarea " + p.tarea + ": " + p.texto })]);
    formulario("Responder a la puerta", [{ nodo: selNodo, input: sel }, nota], "Responder", function () {
      var v = nota.input.value.trim();
      if (v.length > MAX_TEXTO || !una(v)) return "La nota es una sola línea de " + MAX_TEXTO + " caracteres como mucho.";
      var args = { tarea: p.tarea, puerta: indice, opcion: sel.value };
      if (v) args.nota = v;
      cierraDialogo();
      pideOrden("responder_puerta", args, "Responder a la puerta");
    });
  }
  function pideResponderElegida() {
    var ps = (foto && foto.puertas) || [];
    if (ps.length === 1) return pideResponder(ps[0]);
    var sel = h("select", { id: "c-puerta" }, ps.map(function (p, i) {
      return h("option", { value: i, texto: "Tarea " + p.tarea + ": " + p.texto.slice(0, 60) });
    }));
    formulario("¿A qué puerta?", [{ input: sel, nodo: h("p", {}, [h("label", { for: "c-puerta", texto: "Puerta" }), h("br"), sel]) }],
      "Seguir", function () { cierraDialogo(); pideResponder(ps[Number(sel.value)]); });
  }

  /* ---------- paneles ---------- */
  function etiquetaEstado(a) {
    var t = ESTADOS[a.estado] || a.estado;
    if (a.estado === "herramienta" && a.herramienta) t = "Usando " + a.herramienta;
    return t;
  }
  function panelAgente(a) {
    var acciones = (a.acciones || []).slice().sort(function (x, y) { return Date.parse(y.ts) - Date.parse(x.ts); }).slice(0, 20);
    var cuerpo = [
      h("p", { class: "tenue", texto: [a.modelo, a.esfuerzo].filter(Boolean).join(" · ") || "Sin modelo propio" }),
      h("p", { texto: a.descripcion || "" }),
      h("p", {}, [h("strong", { texto: "Ahora: " }), etiquetaEstado(a), a.detalle ? " (" + a.detalle + ")" : "",
        a.desde ? [" · desde ", cuando(a.desde)] : ""]),
      h("h3", { texto: "Últimas " + acciones.length + " acciones" })
    ];
    cuerpo.push(acciones.length ? h("ol", { class: "linea" }, acciones.map(itemEvento)) :
      h("p", { class: "tenue", texto: "Sin acciones registradas." }));
    dialogo(a.nombre, cuerpo);
  }
  function itemEvento(e) {
    var res = RESULTADOS[e.resultado] || e.resultado || "";
    var mal = !!MALOS[e.resultado];
    return h("li", { class: mal ? "mal" : "" }, [
      h("span", { class: "cuando" }, [cuando(e.ts)]),
      h("span", {}, [
        h("strong", { texto: (e.agente ? e.agente + " · " : "") + (e.herramienta || e.evento || "") }), " ",
        res ? h("span", { class: "res", texto: (mal ? "⚠ " : "") + res }) : "",
        e.tarea ? h("span", { class: "tenue", texto: " · tarea " + e.tarea }) : "",
        e.resumen ? h("div", { class: "resumen", texto: e.resumen }) : ""
      ])
    ]);
  }

  /* ---------- vistas ---------- */
  function botonResponder(p) {
    var b = h("button", { type: "button", class: "boton", texto: "Responder a la puerta de la tarea " + p.tarea });
    b.addEventListener("click", function () { pideResponder(p); });
    return b;
  }
  function pintaDestacadas(f) {
    var t = [];
    if (f.huellas === false) t.push(h("div", { class: "tarjeta destacada" }, [
      h("h4", { texto: "Textos privados ocultos" }),
      h("p", { texto: "Faltan las huellas de la lista privada. Arranca la sala con arrancar.sh para ver los textos." })]));
    (f.puertas || []).forEach(function (p) {
      t.push(h("div", { class: "tarjeta destacada" }, [
        h("h4", { texto: "Puerta abierta · tarea " + p.tarea }), h("p", { class: "texto-largo", texto: p.texto }),
        botonResponder(p)]));
    });
    (f.permisos || []).forEach(function (p) {
      t.push(h("div", { class: "tarjeta destacada" }, [
        h("h4", { texto: "Permiso pendiente · " + p.agente }), h("p", { class: "texto-largo", texto: p.texto })]));
    });
    if (f.pausa) t.push(h("div", { class: "tarjeta destacada" }, [
      h("h4", { texto: "Pausa pedida" }), h("p", { texto: "El equipo parará al terminar el paso en curso." })]));
    vaciar($("destacadas"), t);
  }
  function pintaTareas(f) {
    var t = (f.tareas || []).map(function (x) {
      var p = x.progreso;
      var hijos = [h("div", { class: "tarea-id", texto: "Tarea " + x.tarea }), h("div", { class: "rama", texto: x.rama || "" })];
      if (p) {
        hijos.push(h("p", { texto: (p.paso_actual || "Sin paso actual") }));
        hijos.push(h("p", {}, [h("span", { class: "cifra", texto: p.hechos + "/" + p.pasos }), " pasos hechos",
          p.agente ? " · agente " + p.agente : ""]));
        hijos.push(h("progress", { max: p.pasos || 1, value: p.hechos || 0,
          "aria-label": "Progreso de la tarea " + x.tarea + ": " + p.hechos + " de " + p.pasos + " pasos" }));
      } else hijos.push(h("p", { class: "tenue", texto: "Sin progreso registrado." }));
      var b = h("button", { type: "button", class: "boton", texto: "Ver tarea " + x.tarea });
      b.addEventListener("click", function () { tareaSel = x.tarea; cambiaVista("tarea"); });
      hijos.push(b);
      return h("div", { class: "tarjeta" }, hijos);
    });
    vaciar($("tareas-activas"), t.length ? t : [h("p", { class: "tenue", texto: "Ninguna tarea activa." })]);
  }
  function pintaRecursos(f) {
    var r = f.recursos || {}, m = r.memoria || {}, s = r.spark || {};
    var bajo = m.disponible_gb < m.umbral_gb;
    var spark = s.en_curso ? "Spark en curso · fase " + (s.fase || "?") + " · " + Math.round(s.minutos || 0) + " min"
      : "Spark parado";
    vaciar($("recursos"), [h("div", { class: "tarjeta" }, [
      h("p", {}, [h("span", { class: "cifra", texto: m.disponible_gb + " GB" }), " de RAM disponible (umbral " + m.umbral_gb + " GB) "]),
      h("progress", { max: m.total_gb, value: m.disponible_gb, "aria-label": "Memoria disponible: " + m.disponible_gb + " de " + m.total_gb + " GB" }),
      h("p", {}, [h("span", { class: "insignia " + (bajo ? "mal" : "bien"),
        texto: bajo ? "⚠ Por debajo del umbral: no lanzar Spark" : "Memoria suficiente" })]),
      h("p", { texto: "CPU: " + (r.cpu_pct === null || r.cpu_pct === undefined ? "sin dato" : Math.round(r.cpu_pct) + " %") }),
      h("p", {}, [h("span", { class: "insignia " + (s.en_curso ? "aviso" : ""), texto: spark })])
    ])]);
  }
  function pintaOrdenes(f) {
    var bs = [];
    var e = h("button", { type: "button", class: "boton", texto: "Estado" }); e.addEventListener("click", pideEstado);
    var p = h("button", { type: "button", class: "boton " + (f.pausa ? "" : "peligro"),
      texto: f.pausa ? "Anular pausa" : "Pausar tras el paso" });
    p.addEventListener("click", pidePausa);
    bs.push(e, p);
    function boton(texto, fn, off) {
      var x = h("button", { type: "button", class: "boton", disabled: off, texto: texto });
      x.addEventListener("click", fn);
      return x;
    }
    var hayPuertas = ((f.puertas || []).length > 0);
    bs.push(boton("Responder a la puerta", pideResponderElegida, !hayPuertas), boton("Reanudar", pideReanudar),
      boton("Siguiente tarea", pideSiguiente), boton("Orden libre", pideLibre));
    var a = f.autonomo || {};
    var sup = a.estado ? "Supervisor: " + (ESTADOS_SUPERVISOR[a.estado] || a.estado) +
      (a.tarea ? " · tarea " + a.tarea : "") + (a.motivo ? " · " + a.motivo : "") : "Supervisor: sin datos";
    var ord = (f.ordenes || []).map(function (o) {
      return h("li", {}, [h("strong", { texto: ESTADOS_ORDEN[o.estado] || o.estado }), " · ", String(o.orden), " · ", cuando(o.ts),
        o.detalle ? h("span", { class: "tenue", texto: " · " + o.detalle }) : ""]);
    });
    vaciar($("ordenes"), [h("div", { class: "fila-botones" }, bs),
      h("p", { class: "nota", texto: sup }),
      h("h4", { texto: "Órdenes enviadas" }),
      ord.length ? h("ul", { class: "lista-ordenes" }, ord) : h("p", { class: "tenue", texto: "Ninguna orden enviada." })]);
  }
  function pintaDelegaciones(f) {
    var ds = (f.delegaciones || []).map(function (d) {
      return h("div", { class: "deleg" }, [h("strong", { texto: d.de }), h("span", { class: "flecha", "aria-label": "delega en", texto: "→" }),
        h("strong", { texto: d.a }), d.tarea ? h("span", { class: "tenue", texto: " tarea " + d.tarea }) : "", " ", cuando(d.desde)]);
    });
    vaciar($("delegaciones"), ds.length ? ds : [h("p", { class: "tenue", texto: "Nadie ha delegado en nadie ahora mismo." })]);
  }
  function pintaMapa(f) {
    var ids = (f.delegaciones || []).reduce(function (o, d) { o[d.a] = d.de; return o; }, {});
    var lis = (f.agentes || []).map(function (a) {
      var b = h("button", { type: "button", class: "agente " + claseColor(a.color) + " e-" + a.estado, "data-foco": "ag-" + a.nombre }, [
        h("span", { class: "nombre" }, [avatar(a), a.nombre]),
        h("span", { class: "meta", texto: [a.modelo, a.esfuerzo].filter(Boolean).join(" · ") || "sin modelo propio" }),
        h("div", { class: "estado" }, [h("span", { class: "punto", "aria-hidden": "true" }), etiquetaEstado(a),
          a.estado === "sin_respuesta" ? " ⚠" : "", a.estado === "no_disponible" && a.detalle ? ": " + a.detalle : "",
          ids[a.nombre] ? " (por " + ids[a.nombre] + ")" : ""])
      ]);
      b.setAttribute("aria-label", a.nombre + ", " + etiquetaEstado(a) + ". Abrir panel.");
      b.addEventListener("click", function () { panelAgente(a); });
      return h("li", {}, [b]);
    });
    vaciar($("mapa"), lis);
  }
  function tareasVisibles(f) { return (f.tareas || []).concat([]); }
  function pintaTarea(f) {
    var ts = tareasVisibles(f);
    var cont = $("detalle-tarea");
    if (!ts.length) return vaciar(cont, [h("p", { class: "tenue", texto: "Sin tareas activas." })]);
    var t = ts.filter(function (x) { return x.tarea === tareaSel; })[0] || ts.filter(function (x) { return x.progreso; })[0] || ts[0];
    tareaSel = t.tarea;
    var hijos = [];
    if (ts.length > 1) {
      var sel = h("select", { id: "sel-tarea", "data-foco": "sel-tarea" }, ts.map(function (x) {
        return h("option", { value: x.tarea, selected: x.tarea === t.tarea, texto: "Tarea " + x.tarea + " · " + x.rama });
      }));
      sel.addEventListener("change", function () { tareaSel = sel.value; cache.tarea = null; pintaTarea(foto); });
      hijos.push(h("label", {}, ["Tarea ", sel]));
    }
    var p = t.progreso, b = t.bitacora || {};
    hijos.push(h("div", { class: "tarjeta" }, [h("div", { class: "tarea-id", texto: "Tarea " + t.tarea }),
      h("div", { class: "rama", texto: t.rama || "" }),
      p ? h("progress", { max: p.pasos || 1, value: p.hechos || 0, "aria-label": p.hechos + " de " + p.pasos + " pasos" }) : "",
      p ? h("p", { texto: p.hechos + "/" + p.pasos + " pasos · " + (p.paso_actual || "") }) : h("p", { class: "tenue", texto: "Sin progreso registrado." })]));
    var hechos = p ? p.hechos : 0;
    if ((b.pasos || []).length) {
      hijos.push(h("h3", { texto: "Plan" }));
      hijos.push(h("ol", { class: "pasos" }, b.pasos.map(function (txt, i) {
        var est = i < hechos ? "hecho" : i === hechos && p ? "actual" : "pendiente";
        var marca = est === "hecho" ? "✓" : est === "actual" ? "▶" : "○";
        return h("li", { class: est, "data-marca": marca }, [
          h("span", { class: "solo-lectores", texto: est === "hecho" ? "Hecho: " : est === "actual" ? "En curso: " : "Pendiente: " }), txt]);
      })));
    }
    if (b.plan) hijos.push(detalles("plan-" + t.tarea, "Plan completo", [h("p", { class: "texto-largo", texto: b.plan })], false));
    hijos.push(h("h3", { texto: "Commits de la rama" }));
    hijos.push((t.commits || []).length ? h("ul", { class: "commits" }, t.commits.map(function (c) {
      return h("li", {}, [h("code", { texto: c.hash }), " " + c.asunto + " · ", cuando(c.fecha)]);
    })) : h("p", { class: "tenue", texto: "Sin commits en la rama." }));
    hijos.push(detalles("retomar-" + t.tarea, "Estado para retomar",
      [h("p", { class: "texto-largo", texto: b.retomar || "Sin nota para retomar." })], true));
    if ((b.puertas || []).length) hijos.push(detalles("puertas-" + t.tarea, "Puertas de la bitácora",
      b.puertas.map(function (x) { return h("p", { class: "texto-largo", texto: x }); }), false));
    vaciar(cont, hijos);
  }
  function pintaHoja(f) {
    var fases = (f.hoja || []).map(function (fase) {
      var r = fase.retraso_dias;
      return h("div", { class: "fase" }, [
        h("h3", { texto: "Fase " + fase.fase + " · " + (fase.titulo || "") }),
        h("p", {}, ["Fin previsto: " + fechaCorta(fase.fin) + " ",
          r === null || r === undefined ? "" : h("span", { class: "insignia " + (r > 0 ? "mal" : "bien"),
            texto: r > 0 ? "⚠ " + plural(r, "día", "días") + " de retraso" : "Sin retraso" })]),
        h("ul", {}, (fase.tareas || []).map(function (t) {
          return h("li", {}, [h("span", { class: "est " + String(t.estado).replace(" ", "-"), texto: t.estado }),
            h("strong", { texto: t.id }), " " + t.titulo]);
        }))
      ]);
    });
    vaciar($("tablero"), fases.length ? fases : [h("p", { class: "tenue", texto: "Sin hoja de ruta." })]);
  }
  function pintaHistorial(f) {
    var hs = (f.historial || []).map(function (x) {
      return h("div", { class: "tarjeta" }, [h("h4", { texto: "Tarea " + x.tarea + " · " + fechaCorta(x.fecha) }),
        h("p", { texto: plural(x.commits, "commit", "commits") + " · " + plural(x.dias, "día", "días") + " · " + plural(x.cierres, "cierre", "cierres") }),
        h("p", { class: "tenue", texto: "Agentes: " + ((x.agentes || []).join(", ") || "ninguno") }),
        h("p", { class: "tenue", texto: x.ci === null || x.ci === undefined ? "CI: sin red, no se consulta." : "CI: " + x.ci })]);
    });
    vaciar($("cerradas"), hs.length ? hs : [h("p", { class: "tenue", texto: "Sin tareas cerradas." })]);
  }
  function opciones(sel, etiqueta, valores, actual) {
    var firma = JSON.stringify(valores);
    if (sel.dataset.firma !== firma) {
      sel.dataset.firma = firma;
      vaciar(sel, [h("option", { value: "", texto: etiqueta })].concat(valores.map(function (v) { return h("option", { value: v, texto: v }); })));
    }
    sel.value = valores.indexOf(actual) >= 0 ? actual : "";
  }
  function pintaActividad(f) {
    var ev = f.eventos || [];
    function unicos(k) { var o = {}; ev.forEach(function (e) { if (e[k]) o[e[k]] = 1; }); return Object.keys(o).sort(); }
    opciones($("f-agente"), "Todos", unicos("agente"), filtros.agente);
    opciones($("f-herr"), "Todas", unicos("herramienta"), filtros.herr);
    opciones($("f-tarea"), "Todas", unicos("tarea"), filtros.tarea);
    var lista = ev.filter(function (e) {
      return (!filtros.agente || e.agente === filtros.agente) && (!filtros.herr || e.herramienta === filtros.herr) &&
        (!filtros.tarea || e.tarea === filtros.tarea);
    }).slice().reverse();
    vaciar($("linea"), lista.length ? lista.map(itemEvento) : [h("li", { class: "tenue", texto: "Sin eventos con este filtro." })]);
  }

  function pintaTodo() {
    var f = foto;
    if (!f) return;
    var foco = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.foco : null;
    conCache("dest", [f.huellas, f.puertas, f.permisos, f.pausa], function () { pintaDestacadas(f); });
    conCache("tareas", f.tareas, function () { pintaTareas(f); });
    conCache("rec", f.recursos, function () { pintaRecursos(f); });
    conCache("ord", [f.pausa, f.puertas, f.ordenes, f.autonomo], function () { pintaOrdenes(f); });
    conCache("del", f.delegaciones, function () { pintaDelegaciones(f); });
    conCache("mapa", [f.agentes, f.delegaciones], function () { pintaMapa(f); });
    conCache("tarea", [f.tareas, tareaSel], function () { pintaTarea(f); });
    conCache("hoja", f.hoja, function () { pintaHoja(f); });
    conCache("hist", f.historial, function () { pintaHistorial(f); });
    conCache("act", [f.eventos, filtros], function () { pintaActividad(f); });
    if (foco) { var n = document.querySelector('[data-foco="' + CSS.escape(foco) + '"]'); if (n && n !== document.activeElement) n.focus(); }
  }

  function cambiaVista(v) {
    if (VISTAS.indexOf(v) < 0) v = "ahora";
    vista = v;
    VISTAS.forEach(function (x) { $("v-" + x).hidden = x !== v; });
    [].forEach.call(document.querySelectorAll(".pestana"), function (b) {
      if (b.dataset.vista === v) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
    });
    cache.tarea = null; pintaTodo();
    window.scrollTo(0, 0);
  }

  /* ---------- cambios: avisos de voz y notificaciones ---------- */
  function clavesPuertas(f) { return (f.puertas || []).map(function (p) { return "p|" + p.tarea + "|" + p.texto; }); }
  function clavesPermisos(f) { return (f.permisos || []).map(function (p) { return "m|" + p.agente + "|" + p.texto; }); }
  function notifica(titulo, cuerpo) {
    if (!("Notification" in window) || Notification.permission !== "granted") return;
    var op = { body: cuerpo, icon: "iconos/icono-192.png", tag: "sala-" + titulo };
    if (navigator.serviceWorker && navigator.serviceWorker.ready) {
      navigator.serviceWorker.ready.then(function (reg) { reg.showNotification(titulo, op); })
        .catch(function () { new Notification(titulo, op); });
    } else new Notification(titulo, op);
  }
  function revisaCambios(previa, f) {
    var dichos = [];
    var nuevasP = clavesPuertas(f), nuevasM = clavesPermisos(f);
    var evs = (f.eventos || []).filter(function (e) { return e.evento === "Stop" && e.resultado === "cierre"; });
    if (vistos === null) {
      vistos = { ci: !!(f.autonomo && (f.autonomo.ci_rojo || f.autonomo.estado === "ci_rojo")), puertas: nuevasP.concat(nuevasM), eventos: evs.map(function (e) { return e.id; }) };
      return;
    }
    nuevasP.forEach(function (k) {
      if (vistos.puertas.indexOf(k) < 0) { notifica("Puerta abierta", "Hay una puerta que espera a Santos."); dichos.push("Nueva puerta abierta"); }
    });
    nuevasM.forEach(function (k) {
      if (vistos.puertas.indexOf(k) < 0) { notifica("Permiso pendiente", "Un agente espera un permiso."); dichos.push("Nuevo permiso pendiente"); }
    });
    vistos.puertas = nuevasP.concat(nuevasM);
    var rojo = !!(f.autonomo && (f.autonomo.ci_rojo || f.autonomo.estado === "ci_rojo"));
    if (rojo && !vistos.ci) { notifica("CI en rojo", "La integración continua ha fallado."); dichos.push("CI en rojo"); }
    vistos.ci = rojo;
    evs.forEach(function (e) {
      if (vistos.eventos.indexOf(e.id) < 0) { vistos.eventos.push(e.id); notifica("Tarea cerrada", "El equipo ha cerrado una tarea."); dichos.push("Tarea cerrada"); }
    });
    if (previa) {
      var antes = {};
      (previa.agentes || []).forEach(function (a) { antes[a.nombre] = a.estado + "|" + a.herramienta; });
      (f.agentes || []).forEach(function (a) {
        if (antes[a.nombre] !== undefined && antes[a.nombre] !== a.estado + "|" + a.herramienta && a.estado !== "reposo")
          dichos.push(a.nombre + ": " + etiquetaEstado(a));
        if (antes[a.nombre] !== undefined && a.estado === "sin_respuesta" && antes[a.nombre].indexOf("sin_respuesta") !== 0)
          dichos.push("Atención: " + a.nombre + " sin respuesta");
      });
      if (!!previa.pausa !== !!f.pausa) dichos.push(f.pausa ? "Pausa pedida" : "Pausa anulada");
    }
    if (dichos.length) anuncia(dichos.slice(0, 4).join(". "));
  }
  function iniciaAvisos() {
    var b = $("b-notif");
    function estado() {
      if (!("Notification" in window)) { b.textContent = "Avisos no disponibles"; b.disabled = true; return; }
      var p = Notification.permission;
      b.textContent = p === "granted" ? "Avisos activados" : p === "denied" ? "Avisos bloqueados" : "Activar avisos";
      b.disabled = p !== "default";
    }
    estado();
    b.addEventListener("click", function () {
      Promise.resolve(Notification.requestPermission()).then(estado);
    });
  }

  /* ---------- datos ---------- */
  function desplazar(f) { // la demo mueve sus fechas para que «hace 2 min» sea creíble
    var delta = Date.now() - Date.parse(f.generado);
    function m(ts) { return ts ? new Date(Date.parse(ts) + delta).toISOString() : ts; }
    f.generado = m(f.generado);
    (f.eventos || []).forEach(function (e) { e.ts = m(e.ts); });
    (f.ordenes || []).forEach(function (o) { o.ts = m(o.ts); });
    if (f.autonomo && f.autonomo.desde) f.autonomo.desde = m(f.autonomo.desde);
    (f.delegaciones || []).forEach(function (d) { d.desde = m(d.desde); });
    (f.tareas || []).forEach(function (t) { (t.commits || []).forEach(function (c) { c.fecha = m(c.fecha); }); });
    (f.agentes || []).forEach(function (a) {
      a.desde = m(a.desde);
      (a.acciones || []).forEach(function (x) { x.ts = m(x.ts); });
    });
    return f;
  }
  function aplicaFoto(f) {
    var previa = foto;
    revisaCambios(previa, f);
    foto = f;
    pintaTodo();
  }
  function cargaFoto() {
    if (DEMO) {
      return fetch("demo.json", { credentials: "same-origin" }).then(function (r) { return r.json(); })
        .then(function (f) { conexion("Demo: datos ficticios", "aviso"); aplicaFoto(desplazar(f)); abrePanelUrl(); })
        .catch(function () { conexion("Sin demo", "mal"); });
    }
    return api("/api/estado").then(function (r) { if (r.estado === 200) aplicaFoto(r.datos); }).catch(function () { /* se reintenta */ });
  }
  function conexion(texto, clase) {
    var c = $("conexion");
    c.textContent = texto;
    c.className = "insignia " + (clase || "");
  }
  function conecta() {
    if (DEMO || !window.EventSource) { if (!DEMO) setInterval(cargaFoto, 5000); return; }
    fuente = new EventSource("/api/eventos");
    fuente.addEventListener("open", function () { espera = 2000; conexion("En directo", "bien"); });
    fuente.addEventListener("foto", function (ev) { try { aplicaFoto(JSON.parse(ev.data)); } catch (e) { /* trama rota */ } });
    fuente.addEventListener("evento", function (ev) {
      try {
        var e = JSON.parse(ev.data);
        if (!foto) return;
        if (e.id === undefined && ev.lastEventId) e.id = Number(ev.lastEventId);
        if ((foto.eventos || []).some(function (x) { return x.id === e.id; })) return;
        var nueva = JSON.parse(JSON.stringify(foto));
        nueva.eventos = (nueva.eventos || []).concat([e]).slice(-200);
        aplicaFoto(nueva);
      } catch (x) { /* trama rota */ }
    });
    fuente.addEventListener("error", function () {
      fuente.close();
      conexion("Reconectando…", "aviso");
      api("/api/estado").then(function (r) {
        if (r.estado === 200) aplicaFoto(r.datos);
      }).catch(function () { /* sin red */ });
      setTimeout(conecta, espera);
      espera = Math.min(espera * 2, 30000);
    });
  }
  function abrePanelUrl() {
    var n = params.get("agente");
    if (!n || !foto) return;
    var a = (foto.agentes || []).filter(function (x) { return x.nombre === n; })[0];
    if (a) panelAgente(a);
  }

  /* ---------- arranque ---------- */
  function arranca() {
    iniciaTema();
    iniciaAvisos();
    [].forEach.call(document.querySelectorAll(".pestana"), function (b) {
      b.addEventListener("click", function () { cambiaVista(b.dataset.vista); });
    });
    [["f-agente", "agente"], ["f-herr", "herr"], ["f-tarea", "tarea"]].forEach(function (p) {
      $(p[0]).addEventListener("change", function (ev) { filtros[p[1]] = ev.target.value; pintaTodo(); });
    });
    $("dialogo").addEventListener("close", function () { clearInterval(temporizador); });
    setInterval(function () {
      [].forEach.call(document.querySelectorAll("time[data-ts]"), function (t) {
        if (t.dataset.ts) t.textContent = relativo(t.dataset.ts);
      });
    }, 15000);
    cambiaVista(params.get("vista") || "ahora");
    cargaFoto().then(function () { if (!DEMO) conecta(); });
    if (!DEMO && "serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(function () { /* sin SW */ });
  }
  arranca();
})();
