async function getJSON(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url} -> ${res.status}`);
  return res.json();
}

function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k === "html") node.innerHTML = v;
    else node.setAttribute(k, v);
  }
  for (const child of [].concat(children)) {
    node.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
  }
  return node;
}

function euros(n) {
  return new Intl.NumberFormat("es-ES", { style: "currency", currency: "EUR", maximumFractionDigits: 0 }).format(n);
}

function badge(text, kind) {
  return el("span", { class: `badge ${kind}` }, text);
}

async function renderAumCards() {
  const container = document.getElementById("aum-cards");
  const rows = await getJSON("/api/aum-by-tier");
  const labels = { conservador: "Conservador", moderado: "Moderado", arriesgado: "Arriesgado" };
  container.replaceChildren(
    ...rows.map((r) =>
      el("div", { class: "stat-card" }, [
        el("div", { class: "tier" }, labels[r.risk_tier] || r.risk_tier),
        el("div", { class: "value" }, euros(r.total_aum)),
        el("div", { class: "sub" }, `${r.n_clients} clientes · media ${euros(r.avg_aum)}`),
      ])
    )
  );
}

async function renderPersistentDrift() {
  const container = document.getElementById("persistent-drift");
  const rows = await getJSON("/api/persistent-drift");
  if (rows.length === 0) {
    container.replaceChildren(el("p", { class: "empty" }, "Ningun cliente lleva una racha activa fuera de objetivo."));
    return;
  }
  const table = el("table", {}, [
    el("thead", {}, el("tr", {}, ["Cliente", "Clase de activo", "Periodos seguidos fuera de objetivo"].map((h) => el("th", {}, h)))),
    el(
      "tbody",
      {},
      rows.map((r) =>
        el("tr", {}, [
          el("td", {}, r.name),
          el("td", {}, r.asset_class),
          el("td", {}, badge(`${r.streak_length} periodos`, r.streak_length >= 6 ? "danger" : "warn")),
        ])
      )
    ),
  ]);
  container.replaceChildren(table);
}

async function renderConcentration() {
  const container = document.getElementById("concentration");
  const rows = await getJSON("/api/concentration");
  if (rows.length === 0) {
    container.replaceChildren(el("p", { class: "empty" }, "Ninguna posicion supera el umbral de concentracion."));
    return;
  }
  const table = el("table", {}, [
    el("thead", {}, el("tr", {}, ["Cliente", "Instrumento", "% de la cuenta"].map((h) => el("th", {}, h)))),
    el(
      "tbody",
      {},
      rows.map((r) =>
        el("tr", {}, [
          el("td", {}, r.name),
          el("td", {}, r.ticker),
          el("td", {}, badge(`${r.weight_pct.toFixed(1)}%`, r.weight_pct >= 50 ? "danger" : "warn")),
        ])
      )
    ),
  ]);
  container.replaceChildren(table);
}

async function renderDrift() {
  const container = document.getElementById("drift");
  const rows = await getJSON("/api/drift");
  const table = el("table", {}, [
    el(
      "thead",
      {},
      el("tr", {}, ["Cliente", "Perfil", "Clase", "Objetivo", "Real", "Estado"].map((h) => el("th", {}, h)))
    ),
    el(
      "tbody",
      {},
      rows.map((r) =>
        el("tr", {}, [
          el("td", {}, r.name),
          el("td", {}, r.risk_tier),
          el("td", {}, r.asset_class),
          el("td", {}, `${r.target_pct.toFixed(1)}%`),
          el("td", {}, `${r.actual_pct.toFixed(1)}%`),
          el("td", {}, r.is_drifted ? badge("desviado", "warn") : badge("en linea", "ok")),
        ])
      )
    ),
  ]);
  container.replaceChildren(table);
}

Promise.all([renderAumCards(), renderPersistentDrift(), renderConcentration(), renderDrift()]).catch((err) => {
  document.body.appendChild(el("p", { class: "empty" }, `Error cargando datos: ${err.message}`));
  console.error(err);
});
