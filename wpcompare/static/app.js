"use strict";

const TOKEN = document.querySelector('meta[name="wpc-token"]').content;
const INPUTS = [
  "staging_theme", "live_theme", "staging_sql", "live_sql", "staging_url", "live_url", "staging_prefix", "live_prefix"
];
const SECTIONS = [["fields", "Fields"], ["meta", "Custom fields"], ["terms", "Terms"]];
const state = {
  tab: "posts",
  compared: false,
  undecided: 0,
  posts: [],
  tables: [],
  files: [],
  noise: {posts: false, tables: false, files: false},
  active: null
};

const $ = (id) => document.getElementById(id);
const inputEl = (name) => $(name.replace(/_/g, "-"));

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) {
    node.className = cls;
  }
  if (text !== undefined) {
    node.textContent = text;
  }
  return node;
}

async function api(path, body) {
  const opts = {headers: {"X-WPC-Token": TOKEN}};
  if (body !== undefined) {
    opts.method = "POST";
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  try {
    const r = await fetch(path, opts);
    const data = await r.json().catch(() => ({}));
    return {ok: r.ok, status: r.status, data: data};
  } catch (e) {
    return {ok: false, status: 0, data: {error: "The app is not running. Start it again."}};
  }
}

function setStatus(text, isError) {
  const s = $("status");
  s.textContent = text || "";
  s.classList.toggle("is-error", Boolean(isError));
}

function setUndecided(n) {
  state.undecided = n;
  $("undecided-count").textContent = state.compared ? n + " undecided" : "";
  $("undecided-count").classList.toggle("is-clear", n === 0);
  $("write-output").disabled = !state.compared || n > 0;
}

function badge(status) {
  return el("span", "badge badge-" + status.replace(/_/g, "-"), status.replace(/_/g, " "));
}

function choiceBadge(item) {
  if (!item.selectable) {
    return null;
  }
  if (item.choice === null) {
    return el("span", "badge badge-undecided", "undecided");
  }
  return el("span", "choice-tag", item.choice === "live" ? "live" : "staging");
}

function choiceLabels(kind, item) {
  const status = kind === "post" ? item.state : item.status;
  if (status === "collision") {
    return ["Keep staging", "Bring to staging (new ID)"];
  }
  if (status === "live_only") {
    return ["Keep staging (skip)", kind === "post" ? "Bring to staging" : "Use live"];
  }
  return ["Keep staging", "Use live"];
}

function choiceButtons(kind, item) {
  const box = el("div", "choice-buttons");
  if (!item.selectable) {
    return box;
  }
  const labels = choiceLabels(kind, item);
  const buttons = ["staging", "live"].map((choice, i) => {
    const b = el("button", "btn btn-choice", labels[i]);
    b.type = "button";
    b.setAttribute("aria-pressed", String(item.choice === choice));
    b.addEventListener("click", async () => {
      const r = await api("/api/select", {key: item.key, choice: choice});
      if (!r.ok) {
        setStatus(r.data.error || "Could not save the choice.", true);
        return;
      }
      if ($("status").classList.contains("is-error")) {
        setStatus("");
      }
      item.choice = choice;
      buttons.forEach((other, j) => other.setAttribute("aria-pressed", String(j === i)));
      setUndecided(r.data.undecided);
      renderList();
    });
    return b;
  });
  buttons.forEach((b) => box.appendChild(b));
  return box;
}

function diffBlock(label, html) {
  const block = el("div", "diff-block");
  if (label) {
    block.appendChild(el("h4", "diff-label", label));
  }
  const body = el("div", "diff-body");
  // html_diff output from the server: difflib escapes every value it renders
  body.innerHTML = html;
  block.appendChild(body);
  return block;
}

function detailHeader(title, sub, badges, buttons) {
  const head = el("div", "detail-head");
  const text = el("div", "detail-title");
  text.appendChild(el("h2", null, title));
  const line = el("div", "detail-sub");
  if (sub) {
    line.appendChild(el("span", null, sub));
  }
  badges.filter(Boolean).forEach((b) => line.appendChild(b));
  text.appendChild(line);
  head.appendChild(text);
  if (buttons) {
    head.appendChild(buttons);
  }
  return head;
}

function clearDetail() {
  const d = $("detail");
  d.replaceChildren();
  d.scrollTop = 0;
  return d;
}

function emptyDetail(text) {
  clearDetail().appendChild(el("p", "empty", text));
}

function postTitle(p) {
  return p.title || "(no title)";
}

async function showPost(p) {
  state.active = p.key;
  renderList();
  const d = clearDetail();
  const badges = [badge(p.state), p.noise ? badge("noise") : null, el("span", "muted", p.status)];
  d.appendChild(detailHeader(postTitle(p), p.post_type + " #" + p.id, badges, choiceButtons("post", p)));
  const r = await api("/api/posts/" + encodeURIComponent(p.id) + "/" + encodeURIComponent(p.post_type));
  if (state.active !== p.key) {
    return;
  }
  if (!r.ok) {
    d.appendChild(el("p", "empty", r.data.error || "Could not load this post."));
    return;
  }
  let any = false;
  SECTIONS.forEach(([name, title]) => {
    if (r.data[name].length) {
      any = true;
      d.appendChild(el("h3", "section-title", title));
      r.data[name].forEach((e) => d.appendChild(diffBlock(e.label, e.html)));
    }
  });
  if (!any) {
    d.appendChild(el("p", "empty", "No content differences. Only the modified date differs."));
  }
}

function rowName(row) {
  return row.id.map((v) => (v === null ? "NULL" : String(v))).join(" / ");
}

async function showTable(t) {
  state.active = "table:" + t.table;
  renderList();
  const d = clearDetail();
  d.appendChild(detailHeader(t.table, rowCountText(t), [], null));
  const r = await api("/api/tables/" + encodeURIComponent(t.table) + "?noise=" + (state.noise.tables ? "1" : "0"));
  if (state.active !== "table:" + t.table) {
    return;
  }
  if (!r.ok) {
    d.appendChild(el("p", "empty", r.data.error || "Could not load this table."));
    return;
  }
  if (!r.data.length) {
    d.appendChild(el("p", "empty", "Only noise rows differ here. Tick Show noise to see them."));
  }
  r.data.forEach((row) => {
    const card = el("article", "row-card");
    const cols = row.changed_cols.length ? "changed: " + row.changed_cols.join(", ") : "";
    const badges = [badge(row.status), row.noise ? badge("noise") : null];
    card.appendChild(detailHeader(rowName(row), cols, badges, choiceButtons("row", row)));
    card.appendChild(diffBlock(null, row.html));
    d.appendChild(card);
  });
}

async function showFile(f) {
  state.active = f.key;
  renderList();
  const d = clearDetail();
  const badges = [badge(f.status), f.whitespace_only ? badge("whitespace_only") : null, f.binary ? badge("binary") : null];
  d.appendChild(detailHeader(f.path, null, badges, choiceButtons("file", f)));
  if (f.binary) {
    d.appendChild(el("p", "empty", "Binary file. No text diff to show."));
    return;
  }
  const r = await api("/api/files/diff?path=" + encodeURIComponent(f.path));
  if (state.active !== f.key) {
    return;
  }
  if (!r.ok) {
    d.appendChild(el("p", "empty", r.data.error || "Could not load this file."));
    return;
  }
  d.appendChild(diffBlock(null, r.data.html));
}

function rowCountText(t) {
  const parts = [];
  [["changed", "changed"], ["live_only", "live only"], ["staging_only", "staging only"], ["noise", "noise"]]
    .forEach(([k, label]) => {
      if (t[k]) {
        parts.push(t[k] + " " + label);
      }
    });
  return parts.join(", ");
}

function listItem(title, sub, badges, active, onClick) {
  const b = el("button", "list-item" + (active ? " is-active" : ""));
  b.type = "button";
  const text = el("span", "list-text");
  text.appendChild(el("span", "list-title", title));
  if (sub) {
    text.appendChild(el("span", "list-sub", sub));
  }
  b.appendChild(text);
  const tags = el("span", "list-badges");
  badges.filter(Boolean).forEach((x) => tags.appendChild(x));
  b.appendChild(tags);
  b.addEventListener("click", onClick);
  return b;
}

function group(list, title, items) {
  const head = el("h3", "group-title");
  head.appendChild(el("span", null, title));
  head.appendChild(el("span", "group-count", String(items.length)));
  list.appendChild(head);
  items.forEach((item) => list.appendChild(item));
}

function groupBy(items, keyFn) {
  const out = new Map();
  items.forEach((item) => {
    const k = keyFn(item);
    if (!out.has(k)) {
      out.set(k, []);
    }
    out.get(k).push(item);
  });
  return out;
}

function renderList() {
  const list = $("list");
  const top = list.scrollTop;
  list.replaceChildren();
  $("show-noise").checked = state.noise[state.tab];
  if (!state.compared) {
    list.appendChild(el("p", "empty", "Nothing compared yet."));
    return;
  }
  const showNoise = state.noise[state.tab];
  if (state.tab === "posts") {
    const posts = state.posts.filter((p) => showNoise || !p.noise);
    groupBy(posts, (p) => p.post_type).forEach((items, type) => {
      group(list, type, items.map((p) => listItem(
        postTitle(p), "#" + p.id, [badge(p.state), p.noise ? badge("noise") : null, choiceBadge(p)],
        state.active === p.key, () => showPost(p))));
    });
  } else if (state.tab === "tables") {
    const tables = state.tables.filter((t) => showNoise || t.changed + t.live_only + t.staging_only > t.noise);
    group(list, "Tables", tables.map((t) => listItem(
      t.table, rowCountText(t), [], state.active === "table:" + t.table, () => showTable(t))));
  } else {
    const files = state.files.filter((f) => showNoise || !f.whitespace_only);
    groupBy(files, (f) => (f.path.includes("/") ? f.path.slice(0, f.path.lastIndexOf("/")) : "(theme root)"))
      .forEach((items, dir) => {
        group(list, dir, items.map((f) => listItem(
          f.path.slice(f.path.lastIndexOf("/") + 1), null, [badge(f.status), choiceBadge(f)],
          state.active === f.key, () => showFile(f))));
      });
  }
  if (!list.children.length) {
    list.appendChild(el("p", "empty", showNoise ? "No differences." : "No differences. Noise is hidden."));
  }
  list.scrollTop = top;
}

async function loadAll() {
  const [posts, tables, files] = await Promise.all([api("/api/posts"), api("/api/tables"), api("/api/files")]);
  state.posts = posts.ok ? posts.data : [];
  state.tables = tables.ok ? tables.data : [];
  state.files = files.ok ? files.data : [];
  state.active = null;
  renderList();
  emptyDetail("Pick an item on the left to see its differences.");
}

function countsText(c) {
  return [
    (c.posts_changed + c.posts_live_only + c.posts_collision) + " posts",
    (c.rows_changed + c.rows_live_only) + " table rows",
    (c.files_changed + c.files_live_only) + " files"
  ].join(", ") + " differ on live.";
}

async function runCompare(path, body) {
  const buttons = [$("compare"), $("reopen")];
  buttons.forEach((b) => { b.disabled = true; });
  setStatus("Comparing...");
  const r = await api(path, body);
  buttons.forEach((b) => { b.disabled = false; });
  if (!r.ok) {
    state.compared = false;
    setUndecided(0);
    setStatus(r.data.error || "Compare failed.", true);
    await loadAll();
    return;
  }
  INPUTS.forEach((k) => { inputEl(k).value = r.data.inputs[k] || ""; });
  state.compared = true;
  setUndecided(r.data.undecided);
  let msg = countsText(r.data.counts);
  if (r.data.skipped && r.data.skipped.length) {
    msg += " " + r.data.skipped.length + " saved choices no longer match an item and were skipped.";
  }
  setStatus(msg);
  await loadAll();
}

function showOutput(r) {
  const d = clearDetail();
  if (r.status === 409) {
    d.appendChild(el("h2", null, "Some items are still undecided"));
    const ul = el("ul", "plain-list");
    r.data.undecided.forEach((k) => ul.appendChild(el("li", null, k)));
    d.appendChild(ul);
    return;
  }
  d.appendChild(el("h2", null, "Output written"));
  const dl = el("dl", "paths");
  [["sql", "Merged SQL"], ["theme", "Merged theme"], ["report", "Report"], ["selections", "Selections"]]
    .forEach(([k, label]) => {
      if (r.data.paths[k]) {
        dl.appendChild(el("dt", null, label));
        dl.appendChild(el("dd", null, r.data.paths[k]));
      }
    });
  d.appendChild(dl);
  d.appendChild(el("p", null, "Report notes: " + r.data.notes + ". Read the report before importing."));
}

$("compare").addEventListener("click", () => {
  const body = {};
  INPUTS.forEach((k) => { body[k] = inputEl(k).value; });
  runCompare("/api/compare", body);
});

$("reopen").addEventListener("click", () => runCompare("/api/reopen", {path: $("reopen-path").value}));

$("write-output").addEventListener("click", async () => {
  $("write-output").disabled = true;
  setStatus("Writing output...");
  const r = await api("/api/output", {out_dir: $("out-dir").value});
  setUndecided(state.undecided);
  if (r.ok || r.status === 409) {
    setStatus(r.ok ? "Output written." : "Some items are still undecided.", !r.ok);
    showOutput(r);
  } else {
    setStatus(r.data.error || "Writing output failed.", true);
  }
});

document.querySelectorAll("[data-browse]").forEach((b) => {
  b.addEventListener("click", async () => {
    const r = await api("/api/browse", {kind: b.dataset.kind});
    if (r.ok && r.data.path) {
      $(b.dataset.browse).value = r.data.path;
    } else if (!r.ok) {
      setStatus(r.data.error || "The file dialog is not available. Type the path instead.", true);
    }
  });
});

document.querySelectorAll("[data-tab]").forEach((t) => {
  t.addEventListener("click", () => {
    state.tab = t.dataset.tab;
    document.querySelectorAll("[data-tab]").forEach((x) => {
      x.classList.toggle("is-active", x === t);
      x.setAttribute("aria-selected", String(x === t));
    });
    renderList();
  });
});

$("show-noise").addEventListener("change", (e) => {
  state.noise[state.tab] = e.target.checked;
  renderList();
  if (state.tab === "tables" && state.active && state.active.startsWith("table:")) {
    const t = state.tables.find((x) => "table:" + x.table === state.active);
    if (t) {
      showTable(t);
    }
  }
});

renderList();
