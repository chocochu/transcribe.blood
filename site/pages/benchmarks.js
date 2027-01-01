// Enhance the server-rendered tables. No client fetch, second copy of the data, or runtime dependency.
const root = document.querySelector("#compare");
const model = root.querySelector("#filter-model");
const dataset = root.querySelector("#filter-dataset");
const engine = root.querySelector("#filter-engine");
const builds = root.querySelector("#build-switch");
const measures = [...root.querySelectorAll("[data-measure]")];
const current = root.querySelector("#current-results");
const archive = root.querySelector("#archive");
const version = current.querySelector("thead th:nth-child(2) small").textContent;
const legend = {
  all: "Speed × real time ↑ · Word error rate (WER) ↓ · — No comparable run",
  speed: "Audio duration ÷ elapsed time · Higher is faster",
  error: "Errors per 100 reference words · Lower is better",
  memory: "Peak physical memory per process, including Metal · Lower is better",
  wait: "Median time from release to final text · Lower is faster",
};

let metric, active, sorting;

function buttonFor(cell, label) {
  const button = document.createElement("button");
  button.setAttribute("aria-label", label);
  button.append(cell.firstChild);
  cell.prepend(button);
  return button;
}

// Keep each engine's mode fixed when changing metrics. A test has one shared speed scale.
function present(row) {
  const primary = metric === "all" ? row.dataset.overview : metric;
  const cells = [...row.querySelectorAll("td[data-engine]:not([hidden])")];
  for (const cell of cells) {
    const stats = [...cell.querySelectorAll("[data-stat]")];
    const main = stats.find(s => s.dataset.stat === primary);
    const secondary = { speed: ["error", "median"], wait: ["p95", "error"], error: ["errors"] }[primary] ?? [];
    const other = secondary.map(key => stats.find(s => s.dataset.stat === key)).find(Boolean);
    for (const stat of stats) {
      stat.classList.toggle("primary", stat === main);
      stat.hidden = stat !== main && stat !== other && !row.classList.contains("expanded");
    }
    if (main && main !== stats[0]) cell.insertBefore(main, stats[0]);
  }
}

function value(cell, key) {
  const stat = cell.querySelector(`[data-stat="${key}"]`);
  return stat && parseFloat(stat.textContent);
}

function prepare(panel) {
  const table = panel.querySelector("table");
  const caption = table.createCaption();
  const headers = [...table.tHead.rows[0].cells];
  const names = headers.map(th => th.firstChild.textContent);
  const groups = [...table.tBodies].map(body => {
    const rows = [...body.querySelectorAll("[data-model]")];
    const heading = body.querySelector(".test-heading");
    const details = heading.querySelector("details");
    const title = heading.querySelector("strong").textContent;
    const sample = heading.querySelector("span").textContent;
    const clock = heading.querySelector("small").textContent;
    const speeds = [...body.querySelectorAll('[data-stat="speed"]')];
    const max = Math.max(...speeds.map(s => parseFloat(s.textContent)));
    for (const s of speeds) s.style.setProperty("--bar", 100 * parseFloat(s.textContent) / max + "%");
    for (const row of rows) {
      row.dataset.overview = row.querySelector("[data-stat]").dataset.stat;
      const button = buttonFor(row.cells[0], row.dataset.model + " details");
      button.append(row.cells[0].querySelector("small"));
      row.dataset.backend = button.lastChild.textContent;
      button.setAttribute("aria-expanded", "false");
      row.addEventListener("click", event => {
        if (event.target.closest("a")) return;
        if (!event.target.closest("button") && !window.getSelection().isCollapsed) return;
        const expanded = row.classList.toggle("expanded");
        button.setAttribute("aria-expanded", expanded);
        if (table.classList.contains("focused")) details.open = expanded;
        present(row);
      });
    }
    return { body, rows, heading, title, sample, clock, details };
  });
  headers.forEach((th, index) => {
    const button = buttonFor(th, "Sort each test by " + names[index]);
    button.addEventListener("click", () => {
      const direction = sorting?.index === index ? -sorting.direction : 1;
      sorting = { index, direction };
      render();
    });
  });
  const models = [...new Set(groups.flatMap(g => g.rows.map(row => row.dataset.model)))];
  return { table, caption, names, headers, groups, models };
}

const live = prepare(current);
const past = prepare(archive);

function sortRows(body, rows) {
  if (sorting) {
    const { index, direction } = sorting;
    // A test can mix timed and accuracy-only models. Sort those together by error rate.
    const overview = rows[0].dataset.overview;
    const key = metric !== "all" ? metric : rows.every(r => r.dataset.overview === overview) ? overview : "error";
    rows.sort((a, b) => {
      if (!index) return direction * a.dataset.model.localeCompare(b.dataset.model);
      const x = value(a.cells[index], key), y = value(b.cells[index], key);
      if (x == null || y == null) return (x == null) - (y == null);
      return direction * (key === "speed" ? y - x : x - y);
    });
  }
  body.append(...rows);
}

function options(select, title, items) {
  select.replaceChildren(new Option(title, ""));
  for (const [value, label] of items) select.add(new Option(label, value));
}

function choose(panel) {
  active = panel;
  sorting = null;
  const earlier = active === past;
  current.hidden = earlier;
  archive.hidden = !earlier;
  builds.textContent = earlier ? "Back to " + version : "Earlier builds";
  measures.find(b => b.dataset.measure === "memory").hidden = earlier;
  engine.hidden = earlier;
  const models = active.models;
  const families = new Set(models.map(m => m.split(" ")[0]));
  options(model, "All models", []);
  for (const family of families) {
    const group = document.createElement("optgroup");
    group.label = family;
    const items = models.filter(m => m.startsWith(family + " "));
    if (items.length > 1) group.append(new Option("All " + family, family));
    for (const name of items) group.append(new Option(name, name));
    model.append(group);
  }
  if (!earlier) {
    const group = document.createElement("optgroup");
    group.label = "Earlier builds";
    for (const name of past.models) group.append(new Option(name, name));
    model.append(group);
  }
  const tests = active.groups.map(({ body, title, sample }) => [body.dataset.test, title + " · " + sample.split(" · ")[0]]);
  const datasets = [...new Set(active.groups.map(g => g.body.dataset.dataset))];
  options(dataset, "All datasets", []);
  for (const name of datasets) {
    const subset = tests.filter(([key, text]) => text.startsWith(name + " · "));
    if (subset.length === 1) dataset.add(new Option(subset[0][1], subset[0][0]));
    else {
      const group = document.createElement("optgroup");
      group.label = name;
      group.append(new Option("All " + name, name));
      for (const [key, text] of subset) group.append(new Option(text, key));
      dataset.append(group);
    }
  }
  options(engine, "All engines", active.names.slice(2).map(n => [n, n]));
}

// With one model, put the dataset on each line instead of repeating the model name.
function labelRow(row, group, focused) {
  const cell = row.cells[0];
  const button = cell.querySelector("button");
  // Keep the source link outside the button that reveals the full measurements.
  const source = cell.querySelector("strong");
  if (focused && !source) cell.prepend(group.heading.querySelector("strong").cloneNode(true));
  if (!focused) source?.remove();
  const title = focused ? group.title : row.dataset.model;
  button.firstChild.textContent = focused ? "" : title;
  button.lastChild.textContent = focused ? group.sample + " · " + row.dataset.clock : row.dataset.backend;
  button.setAttribute("aria-label", title + " details");
}

function render() {
  const earlier = active === past;
  const selected = engine.value;
  const selectedCol = active.names.indexOf(selected);
  for (const b of measures) b.setAttribute("aria-pressed", b.dataset.measure === metric);
  for (const select of [model, dataset, engine]) select.toggleAttribute("data-active", !!select.value);
  root.querySelector(".bench-filters .reset").hidden = !(selected || model.value || dataset.value || metric !== "all" || sorting);
  const head = active.headers;
  const matched = active.groups.map(({ body, rows }) => {
    const { test, dataset: name } = body.dataset;
    // The three-reader run is a subset, available explicitly under LibriSpeech.
    const include = dataset.value ? [test, name].includes(dataset.value) : test !== "files3";
    return rows.filter(row => {
      const label = row.dataset.model;
      const match = !model.value || model.value === label || model.value === label.split(" ")[0];
      row.hidden = !include || !match || (selected && !row.cells[selectedCol].dataset.engine) ||
        (metric !== "all" && !row.querySelector(`[data-stat="${metric}"]`));
      return !row.hidden;
    });
  });
  const all = matched.flat();
  const count = all.length;
  const visible = new Set(all.map(row => row.dataset.model));
  const focused = visible.size === 1;
  const sortable = matched.some(rows => rows.length > 1);
  active.table.classList.toggle("focused", focused);
  active.caption.hidden = !focused;
  if (focused) active.caption.textContent = all[0].dataset.model + " · " + all[0].dataset.backend;
  head[0].querySelector("button").textContent = focused ? "Dataset" : "Model";
  head[0].querySelector("small").textContent = focused ? "Sample and timing" : "Backend";
  head.forEach((th, i) => {
    const button = th.querySelector("button");
    button.disabled = !sortable;
    if (sortable) button.setAttribute("aria-label", "Sort each test by " + active.names[i]);
    else button.removeAttribute("aria-label");
    th.hidden = i > 1 && (selected ? i !== selectedCol : !all.some(row => row.cells[i].dataset.engine));
    if (i === sorting?.index) {
      const descending = (sorting.direction > 0) === Boolean(i && metric === "speed");
      const mixed = i && metric === "all";
      th.setAttribute("aria-sort", mixed ? "other" : descending ? "descending" : "ascending");
      th.dataset.order = sorting.direction > 0 ? "first" : "last";
    } else th.removeAttribute("aria-sort");
  });
  const columns = head.filter(th => !th.hidden).length;
  active.table.classList.toggle("compact", columns === 3);
  active.groups.forEach((group, i) => {
    const { body, heading, details } = group;
    body.hidden = !matched[i].length;
    if (body.hidden) return;
    heading.cells[0].colSpan = columns;
    const clocks = new Set(matched[i].map(row => row.dataset.clock));
    heading.querySelector("small").textContent = clocks.size === 1 ? matched[i][0].dataset.clock : group.clock;
    for (const row of matched[i]) {
      head.forEach((th, i) => { row.cells[i].hidden = th.hidden; });
      labelRow(row, group, focused);
      present(row);
    }
    sortRows(body, matched[i]);
    if (focused) {
      body.append(heading);
      details.open = matched[i][0].classList.contains("expanded");
    } else body.prepend(heading);
  });
  root.querySelector(".result-count").textContent =
    `${visible.size} model${visible.size === 1 ? "" : "s"} · ${count} row${count === 1 ? "" : "s"}`;
  root.querySelector(".bench-key p").textContent = earlier && ["all", "error"].includes(metric)
    ? "WER = word error · CER = character error · MER = mixed error" : legend[metric];
  root.querySelector(".no-results").hidden = count > 0;
  active.table.hidden = count === 0;
  active.table.classList.add("ready");
}

// Keep filters linkable across reload, back and forward without changing the page's base path.
function update() {
  sorting = null;
  const url = new URL(location.href);
  url.hash = "";
  const params = { build: active === past ? "earlier" : "", metric: metric === "all" ? "" : metric,
    model: model.value, dataset: dataset.value, engine: engine.value };
  for (const [key, value] of Object.entries(params)) {
    if (value) url.searchParams.set(key, value);
    else url.searchParams.delete(key);
  }
  if (url.href !== location.href) history.pushState(null, "", url);
  render();
}

function restore() {
  const { searchParams: params, hash } = new URL(location.href);
  choose(hash === "#archive" || params.get("build") === "earlier" || past.models.includes(params.get("model")) ? past : live);
  const requested = { "#memory": "memory", "#tinyasr-live": "wait" }[hash] ?? params.get("metric");
  metric = measures.find(b => b.dataset.measure === requested && !b.hidden)?.dataset.measure ?? "all";
  for (const select of [model, dataset, engine]) {
    const val = params.get(select.id.slice(7));
    if ([...select.options].some(o => o.value === val)) select.value = val;
  }
  if (hash === "#test-files3") dataset.value = "files3";
  render();
}

model.addEventListener("change", () => {
  if (active === live && past.models.includes(model.value)) {
    const selected = model.value;
    choose(past);
    model.value = selected;
    metric = "all";
  }
  update();
});
for (const select of [dataset, engine]) select.addEventListener("change", update);
for (const button of measures) button.addEventListener("click", () => {
  metric = button.dataset.measure;
  update();
});
builds.addEventListener("click", () => {
  choose(active === past ? live : past);
  metric = "all";
  update();
});
for (const reset of root.querySelectorAll(".reset")) reset.addEventListener("click", () => {
  model.value = dataset.value = engine.value = "";
  metric = "all";
  update();
  model.focus({ preventScroll: true });
});
window.addEventListener("popstate", restore);
restore();
root.querySelector(".bench-toolbar").hidden = false;
