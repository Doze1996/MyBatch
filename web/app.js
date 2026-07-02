const NODE_W = 230;
const NODE_H = 96;
const EDGE_COLORS = [
  "#6F8FBF",
  "#7FA58A",
  "#B39A57",
  "#9A86B8",
  "#BE7F82",
  "#6FA6A3",
  "#A9896F",
  "#8793A8",
];

const state = {
  projects: [],
  project: "",
  graph: { nodes: [], edges: [], issues: [], stats: {} },
  nodesById: new Map(),
  parents: new Map(),
  children: new Map(),
  dirtyPositions: new Map(),
  selected: "",
  highlightMode: "all",
  view: { x: 0, y: 0, scale: 1 },
  drag: null,
  pan: null,
};

const el = {
  fileInput: document.getElementById("fileInput"),
  downloadTemplateBtn: document.getElementById("downloadTemplateBtn"),
  projectInput: document.getElementById("projectInput"),
  projectSelect: document.getElementById("projectSelect"),
  reloadBtn: document.getElementById("reloadBtn"),
  relayoutBtn: document.getElementById("relayoutBtn"),
  dataRelayoutBtn: document.getElementById("dataRelayoutBtn"),
  fitBtn: document.getElementById("fitBtn"),
  zoomInBtn: document.getElementById("zoomInBtn"),
  zoomOutBtn: document.getElementById("zoomOutBtn"),
  exportBtn: document.getElementById("exportBtn"),
  exportExcelBtn: document.getElementById("exportExcelBtn"),
  saveLayoutBtn: document.getElementById("saveLayoutBtn"),
  discardLayoutBtn: document.getElementById("discardLayoutBtn"),
  layoutStatus: document.getElementById("layoutStatus"),
  searchInput: document.getElementById("searchInput"),
  searchCombo: document.getElementById("searchCombo"),
  searchToggleBtn: document.getElementById("searchToggleBtn"),
  searchOptions: document.getElementById("searchOptions"),
  highlightAllBtn: document.getElementById("highlightAllBtn"),
  upstreamBtn: document.getElementById("upstreamBtn"),
  downstreamBtn: document.getElementById("downstreamBtn"),
  showAllBtn: document.getElementById("showAllBtn"),
  statusText: document.getElementById("statusText"),
  nodeCount: document.getElementById("nodeCount"),
  edgeCount: document.getElementById("edgeCount"),
  issueCount: document.getElementById("issueCount"),
  issues: document.getElementById("issues"),
  detail: document.getElementById("detail"),
  parents: document.getElementById("parents"),
  children: document.getElementById("children"),
  svg: document.getElementById("graphSvg"),
  viewport: document.getElementById("viewport"),
  edgeLayer: document.getElementById("edgeLayer"),
  nodeLayer: document.getElementById("nodeLayer"),
};

function svgEl(name, attrs = {}) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const [key, value] of Object.entries(attrs)) {
    node.setAttribute(key, value);
  }
  return node;
}

function escapeText(value) {
  return String(value || "");
}

async function api(path, options = {}) {
  const res = await fetch(path, options);
  const text = await res.text();
  let data = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = {};
  }
  if (!res.ok) {
    throw new Error(data.error || `请求失败: ${res.status}`);
  }
  return data;
}

async function loadProjects() {
  const data = await api("/api/projects");
  state.projects = data.projects || [];
  el.projectSelect.innerHTML = "";
  for (const project of state.projects) {
    const option = document.createElement("option");
    option.value = project.project;
    option.textContent = `${project.project} (${project.job_count})`;
    el.projectSelect.appendChild(option);
  }
  if (!state.project && state.projects.length) {
    state.project = state.projects[0].project;
  }
  if (state.project) {
    el.projectSelect.value = state.project;
    el.projectInput.value = state.project;
    await loadGraph();
  }
}

async function loadGraph() {
  if (!state.project) {
    return;
  }
  state.graph = await api(`/api/projects/${encodeURIComponent(state.project)}/graph`);
  state.dirtyPositions.clear();
  buildIndexes();
  renderAll();
  fitGraph();
}

function buildIndexes() {
  state.nodesById = new Map();
  state.parents = new Map();
  state.children = new Map();
  for (const node of state.graph.nodes) {
    state.nodesById.set(node.id, node);
    state.parents.set(node.id, new Set());
    state.children.set(node.id, new Set());
  }
  for (const edge of state.graph.edges) {
    if (!state.parents.has(edge.target)) state.parents.set(edge.target, new Set());
    if (!state.children.has(edge.source)) state.children.set(edge.source, new Set());
    state.parents.get(edge.target).add(edge.source);
    state.children.get(edge.source).add(edge.target);
  }
}

function renderAll() {
  el.statusText.textContent = state.project ? `当前项目：${state.project}` : "未加载数据";
  const stats = state.graph.stats || {};
  el.nodeCount.textContent = stats.node_count || 0;
  el.edgeCount.textContent = stats.edge_count || 0;
  el.issueCount.textContent = stats.issue_count || 0;
  renderDatalist();
  renderIssues();
  renderLayoutStatus();
  renderGraph();
  renderDetail();
}

function renderLayoutStatus() {
  const count = state.dirtyPositions.size;
  el.layoutStatus.textContent = count ? `${count} 个节点位置未保存` : "没有未保存调整";
}

function renderDatalist() {
  renderSearchOptions(el.searchInput.value.trim(), false);
}

function renderSearchOptions(query = "", open = true) {
  el.searchOptions.innerHTML = "";
  const lower = query.toLowerCase();
  const matches = state.graph.nodes
    .map((node) => node.id)
    .filter((id) => !lower || id.toLowerCase().includes(lower))
    .sort()
    .slice(0, 80);

  if (!matches.length) {
    const empty = document.createElement("div");
    empty.className = "combo-empty";
    empty.textContent = "无匹配任务";
    el.searchOptions.appendChild(empty);
  } else {
    for (const id of matches) {
      const option = document.createElement("div");
      option.className = `combo-option ${id === state.selected ? "active" : ""}`;
      option.textContent = id;
      option.title = id;
      option.addEventListener("mousedown", (event) => {
        event.preventDefault();
        chooseSearchOption(id);
      });
      el.searchOptions.appendChild(option);
    }
  }

  el.searchOptions.classList.toggle("open", open);
}

function chooseSearchOption(id) {
  if (!state.nodesById.has(id)) return;
  state.highlightMode = "all";
  selectNode(id);
  centerNode(id);
  renderSearchOptions(id, false);
}

function renderIssues() {
  el.issues.innerHTML = "";
  const issues = state.graph.issues || [];
  if (!issues.length) {
    el.issues.textContent = "无";
    el.issues.className = "issues empty";
    return;
  }
  el.issues.className = "issues";
  for (const issue of issues.slice(0, 80)) {
    const div = document.createElement("div");
    div.className = "issue";
    div.textContent = `${issue.message} ${issue.pre_job || ""} ${issue.job_nm || ""}`.trim();
    el.issues.appendChild(div);
  }
}

function relatedSets() {
  if (!state.selected || !state.nodesById.has(state.selected) || state.highlightMode === "none") {
    return { nodes: new Set(), edges: new Set() };
  }
  const nodes = new Set([state.selected]);
  const edges = new Set();

  const walkUp = state.highlightMode === "all" || state.highlightMode === "up";
  const walkDown = state.highlightMode === "all" || state.highlightMode === "down";

  if (walkUp) {
    const stack = [state.selected];
    while (stack.length) {
      const current = stack.pop();
      for (const parent of state.parents.get(current) || []) {
        edges.add(`${parent}->${current}`);
        if (!nodes.has(parent)) {
          nodes.add(parent);
          stack.push(parent);
        }
      }
    }
  }

  if (walkDown) {
    const stack = [state.selected];
    while (stack.length) {
      const current = stack.pop();
      for (const child of state.children.get(current) || []) {
        edges.add(`${current}->${child}`);
        if (!nodes.has(child)) {
          nodes.add(child);
          stack.push(child);
        }
      }
    }
  }

  return { nodes, edges };
}

function renderGraph() {
  el.edgeLayer.innerHTML = "";
  el.nodeLayer.innerHTML = "";
  const related = relatedSets();
  const filtering = related.nodes.size > 0;
  const edgeMeta = buildEdgeMeta(state.graph.edges);

  state.graph.edges.forEach((edge, index) => {
    const source = state.nodesById.get(edge.source);
    const target = state.nodesById.get(edge.target);
    if (!source || !target) return;
    const key = `${edge.source}->${edge.target}`;
    const path = svgEl("path", {
      class: `edge ${filtering && !related.edges.has(key) ? "dim" : ""} ${related.edges.has(key) ? "highlight" : ""}`,
      d: edgePath(source, target, edgeMeta.get(key)),
      stroke: EDGE_COLORS[index % EDGE_COLORS.length],
    });
    el.edgeLayer.appendChild(path);
  });

  for (const node of state.graph.nodes) {
    const visible = !filtering || related.nodes.has(node.id);
    const group = svgEl("g", {
      class: `node ${node.id === state.selected ? "active" : ""} ${!visible ? "dim" : ""}`,
      transform: `translate(${node.x}, ${node.y})`,
      "data-id": node.id,
    });
    const rect = svgEl("rect", {
      class: "node-card",
      width: NODE_W,
      height: NODE_H,
      fill: node.color || "#E8E8E8",
    });
    group.appendChild(rect);

    const lines = [node.job_nm, node.comment1, node.comment2, node.comment3].filter(Boolean);
    const startY = lines.length <= 1 ? 54 : 32;
    lines.slice(0, 4).forEach((line, index) => {
      const text = svgEl("text", {
        x: NODE_W / 2,
        y: startY + index * 18,
        "text-anchor": "middle",
        class: index === 0 ? "node-title" : "node-comment",
      });
      text.textContent = truncate(line, index === 0 ? 24 : 30);
      const title = svgEl("title");
      title.textContent = line;
      text.appendChild(title);
      group.appendChild(text);
    });

    group.addEventListener("mousedown", (event) => startNodeDrag(event, node.id));
    group.addEventListener("click", (event) => {
      event.stopPropagation();
      selectNode(node.id, true);
    });
    el.nodeLayer.appendChild(group);
  }
  applyTransform();
}

function truncate(value, max) {
  const text = String(value || "");
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

function buildEdgeMeta(edges) {
  const outgoing = new Map();
  const incoming = new Map();
  for (const edge of edges) {
    if (!outgoing.has(edge.source)) outgoing.set(edge.source, []);
    if (!incoming.has(edge.target)) incoming.set(edge.target, []);
    outgoing.get(edge.source).push(edge.target);
    incoming.get(edge.target).push(edge.source);
  }
  for (const targets of outgoing.values()) targets.sort();
  for (const sources of incoming.values()) sources.sort();

  const meta = new Map();
  for (const edge of edges) {
    const outList = outgoing.get(edge.source) || [];
    const inList = incoming.get(edge.target) || [];
    const sourceOffset = (outList.indexOf(edge.target) - (outList.length - 1) / 2) * 8;
    const targetOffset = (inList.indexOf(edge.source) - (inList.length - 1) / 2) * 8;
    meta.set(`${edge.source}->${edge.target}`, {
      sourceOffset: Math.max(-30, Math.min(30, sourceOffset)),
      targetOffset: Math.max(-30, Math.min(30, targetOffset)),
    });
  }
  return meta;
}

function edgePath(source, target, meta = { sourceOffset: 0, targetOffset: 0 }) {
  const x1 = source.x + NODE_W;
  const y1 = source.y + NODE_H / 2 + meta.sourceOffset;
  const x2 = target.x;
  const y2 = target.y + NODE_H / 2 + meta.targetOffset;
  const distance = Math.max(60, Math.abs(x2 - x1) * 0.5);
  const c1 = x1 + distance;
  const c2 = x2 - distance;
  return `M${x1},${y1} C${c1},${y1} ${c2},${y2} ${x2},${y2}`;
}

function selectNode(id, render = true) {
  state.selected = id;
  el.searchInput.value = id;
  if (render) {
    renderGraph();
    renderDetail();
  }
}

function renderDetail() {
  const node = state.nodesById.get(state.selected);
  if (!node) {
    el.detail.textContent = "请选择任务";
    el.detail.className = "detail empty";
    el.parents.textContent = "无";
    el.parents.className = "task-list empty";
    el.children.textContent = "无";
    el.children.className = "task-list empty";
    return;
  }
  el.detail.className = "detail";
  el.detail.innerHTML = "";
  const card = document.createElement("div");
  card.className = "detail-card";
  card.innerHTML = `
    <div class="detail-title"></div>
    <div class="detail-line">类型：${node.job_type}</div>
    <div class="detail-line">坐标：${Math.round(node.x)}, ${Math.round(node.y)}</div>
  `;
  card.querySelector(".detail-title").textContent = node.job_nm;
  for (const comment of [node.comment1, node.comment2, node.comment3].filter(Boolean)) {
    const line = document.createElement("div");
    line.className = "detail-line";
    line.textContent = comment;
    card.appendChild(line);
  }
  el.detail.appendChild(card);
  renderTaskList(el.parents, [...(state.parents.get(node.id) || [])].sort());
  renderTaskList(el.children, [...(state.children.get(node.id) || [])].sort());
}

function renderTaskList(container, ids) {
  container.innerHTML = "";
  if (!ids.length) {
    container.textContent = "无";
    container.className = "task-list empty";
    return;
  }
  container.className = "task-list";
  for (const id of ids) {
    const chip = document.createElement("div");
    chip.className = "task-chip";
    chip.textContent = id;
    chip.addEventListener("click", () => {
      selectNode(id);
      centerNode(id);
    });
    container.appendChild(chip);
  }
}

function clientPointToGraph(event) {
  const rect = el.svg.getBoundingClientRect();
  return {
    x: (event.clientX - rect.left - state.view.x) / state.view.scale,
    y: (event.clientY - rect.top - state.view.y) / state.view.scale,
  };
}

function startNodeDrag(event, id) {
  event.stopPropagation();
  const node = state.nodesById.get(id);
  const point = clientPointToGraph(event);
  state.drag = {
    id,
    offsetX: point.x - node.x,
    offsetY: point.y - node.y,
  };
  selectNode(id, false);
}

function moveNode(event) {
  if (!state.drag) return;
  const node = state.nodesById.get(state.drag.id);
  const point = clientPointToGraph(event);
  node.x = point.x - state.drag.offsetX;
  node.y = point.y - state.drag.offsetY;
  renderGraph();
  renderDetail();
}

async function endNodeDrag() {
  if (!state.drag) return;
  const node = state.nodesById.get(state.drag.id);
  state.drag = null;
  state.dirtyPositions.set(node.id, { x: node.x, y: node.y });
  renderLayoutStatus();
}

function applyTransform() {
  el.viewport.setAttribute(
    "transform",
    `translate(${state.view.x}, ${state.view.y}) scale(${state.view.scale})`,
  );
}

function graphBounds() {
  if (!state.graph.nodes.length) {
    return { minX: 0, minY: 0, maxX: 800, maxY: 600 };
  }
  return {
    minX: Math.min(...state.graph.nodes.map((n) => n.x)),
    minY: Math.min(...state.graph.nodes.map((n) => n.y)),
    maxX: Math.max(...state.graph.nodes.map((n) => n.x + NODE_W)),
    maxY: Math.max(...state.graph.nodes.map((n) => n.y + NODE_H)),
  };
}

function fitGraph() {
  const bounds = graphBounds();
  const rect = el.svg.getBoundingClientRect();
  const padding = 48;
  const scale = Math.min(
    (rect.width - padding * 2) / Math.max(1, bounds.maxX - bounds.minX),
    (rect.height - padding * 2) / Math.max(1, bounds.maxY - bounds.minY),
    1,
  );
  state.view.scale = Math.max(0.08, scale);
  state.view.x = padding - bounds.minX * state.view.scale;
  state.view.y = padding - bounds.minY * state.view.scale;
  applyTransform();
}

function centerNode(id) {
  const node = state.nodesById.get(id);
  if (!node) return;
  const rect = el.svg.getBoundingClientRect();
  state.view.x = rect.width / 2 - (node.x + NODE_W / 2) * state.view.scale;
  state.view.y = rect.height / 2 - (node.y + NODE_H / 2) * state.view.scale;
  applyTransform();
}

function zoomBy(factor) {
  const rect = el.svg.getBoundingClientRect();
  const centerX = rect.width / 2;
  const centerY = rect.height / 2;
  const before = {
    x: (centerX - state.view.x) / state.view.scale,
    y: (centerY - state.view.y) / state.view.scale,
  };
  state.view.scale = Math.min(3, Math.max(0.05, state.view.scale * factor));
  state.view.x = centerX - before.x * state.view.scale;
  state.view.y = centerY - before.y * state.view.scale;
  applyTransform();
}

function startPan(event) {
  if (event.button !== 0 || state.drag) return;
  state.pan = {
    x: event.clientX,
    y: event.clientY,
    startX: state.view.x,
    startY: state.view.y,
  };
  el.svg.classList.add("dragging");
}

function movePan(event) {
  if (!state.pan) return;
  state.view.x = state.pan.startX + event.clientX - state.pan.x;
  state.view.y = state.pan.startY + event.clientY - state.pan.y;
  applyTransform();
}

function endPan() {
  state.pan = null;
  el.svg.classList.remove("dragging");
}

async function importSelectedFile() {
  const file = el.fileInput.files[0];
  if (!file) return;
  if (!/\.(xlsx|xlsm)$/i.test(file.name)) {
    alert("请导入 Excel 文件：.xlsx 或 .xlsm");
    el.fileInput.value = "";
    return;
  }
  const ok = confirm("如果 Excel 中包含已有同名项目，将覆盖该项目的任务配置和任务关系。已保存的同名任务布局会尽量保留。是否继续导入？");
  if (!ok) {
    el.fileInput.value = "";
    return;
  }
  const form = new FormData();
  form.append("file", file);
  form.append("project", el.projectInput.value.trim() || "test");
  try {
    const result = await api("/api/import", { method: "POST", body: form });
    state.project = result.project;
    await loadProjects();
  } catch (err) {
    alert(err.message);
  } finally {
    el.fileInput.value = "";
  }
}

async function relayout() {
  if (!state.project) return;
  const clear = confirm("是否清空手动调整的位置并重新布局？\n选择“取消”会保留已手动调整的节点。");
  await api("/api/layout/recompute", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ project: state.project, clear_pinned: clear }),
  });
  await loadGraph();
}

async function saveLayoutChanges() {
  if (!state.project || !state.dirtyPositions.size) return;
  try {
    const positions = [...state.dirtyPositions.entries()].map(([job_nm, pos]) => ({
      job_nm,
      x: pos.x,
      y: pos.y,
    }));
    await api("/api/layout/save-batch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project: state.project, positions }),
    });
    state.dirtyPositions.clear();
    renderLayoutStatus();
  } catch (err) {
    alert(err.message);
  }
}

async function discardLayoutChanges() {
  if (!state.dirtyPositions.size) return;
  await loadGraph();
}

function exportFullSvg() {
  if (!state.project) return;
  saveWithDialog(
    () => window.pywebview.api.save_project_svg(state.project),
    `/api/export/${encodeURIComponent(state.project)}/full.svg`,
  );
}

function exportExcel() {
  if (!state.project) return;
  saveWithDialog(
    () => window.pywebview.api.save_project_excel(state.project),
    `/api/export/${encodeURIComponent(state.project)}/config.xlsx`,
  );
}

async function saveWithDialog(desktopAction, fallbackUrl) {
  if (window.pywebview && window.pywebview.api) {
    try {
      const result = await desktopAction();
      if (result && result.ok) {
        el.statusText.textContent = `已保存：${result.path}`;
      } else if (result && !result.cancelled) {
        alert(result.message || "保存失败");
      }
      return;
    } catch (err) {
      alert(err.message || "保存失败");
      return;
    }
  }
  window.location.href = fallbackUrl;
}

el.fileInput.addEventListener("change", importSelectedFile);
el.downloadTemplateBtn.addEventListener("click", () => {
  saveWithDialog(
    () => window.pywebview.api.save_template(),
    "/api/template/job-config.xlsx",
  );
});
document.querySelectorAll(".tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((item) => item.classList.remove("active"));
    document.querySelectorAll(".page").forEach((page) => page.classList.remove("active"));
    tab.classList.add("active");
    document.getElementById(tab.dataset.page).classList.add("active");
    if (tab.dataset.page === "graphPage") {
      setTimeout(fitGraph, 0);
    }
  });
});
el.projectSelect.addEventListener("change", async () => {
  state.project = el.projectSelect.value;
  el.projectInput.value = state.project;
  await loadGraph();
});
el.reloadBtn.addEventListener("click", loadGraph);
el.relayoutBtn.addEventListener("click", relayout);
el.dataRelayoutBtn.addEventListener("click", relayout);
el.fitBtn.addEventListener("click", fitGraph);
el.zoomInBtn.addEventListener("click", () => zoomBy(1.18));
el.zoomOutBtn.addEventListener("click", () => zoomBy(0.85));
el.exportBtn.addEventListener("click", exportFullSvg);
el.exportExcelBtn.addEventListener("click", exportExcel);
el.saveLayoutBtn.addEventListener("click", saveLayoutChanges);
el.discardLayoutBtn.addEventListener("click", discardLayoutChanges);
el.highlightAllBtn.addEventListener("click", () => {
  state.highlightMode = "all";
  if (state.selected) selectNode(state.selected);
  centerNode(state.selected);
});
el.upstreamBtn.addEventListener("click", () => {
  state.highlightMode = "up";
  if (state.selected) selectNode(state.selected);
  centerNode(state.selected);
});
el.downstreamBtn.addEventListener("click", () => {
  state.highlightMode = "down";
  if (state.selected) selectNode(state.selected);
  centerNode(state.selected);
});
el.showAllBtn.addEventListener("click", () => {
  state.highlightMode = "none";
  renderGraph();
});
el.searchInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    const first = el.searchOptions.querySelector(".combo-option");
    if (first) chooseSearchOption(first.textContent);
  } else if (event.key === "Escape") {
    renderSearchOptions(el.searchInput.value.trim(), false);
  }
});
el.searchInput.addEventListener("input", () => {
  renderSearchOptions(el.searchInput.value.trim(), true);
});
el.searchInput.addEventListener("focus", () => {
  renderSearchOptions(el.searchInput.value.trim(), true);
});
el.searchToggleBtn.addEventListener("click", () => {
  renderSearchOptions(el.searchInput.value.trim(), !el.searchOptions.classList.contains("open"));
  el.searchInput.focus();
});
document.addEventListener("mousedown", (event) => {
  if (!el.searchCombo.contains(event.target)) {
    renderSearchOptions(el.searchInput.value.trim(), false);
  }
});

el.svg.addEventListener("mousedown", startPan);
window.addEventListener("mousemove", (event) => {
  moveNode(event);
  movePan(event);
});
window.addEventListener("mouseup", () => {
  endNodeDrag();
  endPan();
});
el.svg.addEventListener("wheel", (event) => {
  event.preventDefault();
  const rect = el.svg.getBoundingClientRect();
  const mouseX = event.clientX - rect.left;
  const mouseY = event.clientY - rect.top;
  const before = {
    x: (mouseX - state.view.x) / state.view.scale,
    y: (mouseY - state.view.y) / state.view.scale,
  };
  const factor = event.deltaY < 0 ? 1.1 : 0.9;
  state.view.scale = Math.min(3, Math.max(0.05, state.view.scale * factor));
  state.view.x = mouseX - before.x * state.view.scale;
  state.view.y = mouseY - before.y * state.view.scale;
  applyTransform();
});
el.svg.addEventListener("click", () => {
  state.selected = "";
  renderGraph();
  renderDetail();
});

loadProjects().catch((err) => {
  el.statusText.textContent = err.message;
});
