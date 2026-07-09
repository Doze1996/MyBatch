const NODE_H = 96;
const POSITION_LIMIT = 500000;
const TOP_DOWN_X_SCALE = 4.6;
const TOP_DOWN_Y_SCALE = 0.45;
const DISPLAY_MARGIN = 80;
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
  project: null,
  graph: { nodes: [], edges: [], issues: [], stats: {} },
  fullGraph: null,
  nodesById: new Map(),
  rawNodesById: new Map(),
  groupByJob: new Map(),
  groupParents: new Map(),
  groupChildren: new Map(),
  parents: new Map(),
  children: new Map(),
  rawBounds: { minX: 0, minY: 0 },
  dirtyPositions: new Map(),
  selectedNodes: new Set(),
  selected: "",
  highlightMode: "all",
  layoutEditEnabled: false,
  showRedundantEdges: false,
  mergeEquivalent: true,
  graphDirection: "lr",
  edgeStyle: "curve",
  view: { x: 0, y: 0, scale: 1 },
  drag: null,
  pan: null,
  boxSelect: null,
  renderVersion: 0,
  suppressNextSvgClick: false,
  lastViewGestureAt: 0,
};

const el = {
  projectButton: document.getElementById("projectButton"),
  projectMenu: document.getElementById("projectMenu"),
  projectList: document.getElementById("projectList"),
  newProjectBtn: document.getElementById("newProjectBtn"),
  newProjectModal: document.getElementById("newProjectModal"),
  newProjectName: document.getElementById("newProjectName"),
  createProjectBtn: document.getElementById("createProjectBtn"),
  cancelNewProjectBtn: document.getElementById("cancelNewProjectBtn"),
  fileInput: document.getElementById("fileInput"),
  downloadTemplateBtn: document.getElementById("downloadTemplateBtn"),
  managerExportExcelBtn: document.getElementById("managerExportExcelBtn"),
  managerExportSvgBtn: document.getElementById("managerExportSvgBtn"),
  renameProjectInput: document.getElementById("renameProjectInput"),
  renameProjectBtn: document.getElementById("renameProjectBtn"),
  deleteProjectBtn: document.getElementById("deleteProjectBtn"),
  typeColorRows: document.getElementById("typeColorRows"),
  saveTypeColorsBtn: document.getElementById("saveTypeColorsBtn"),
  relayoutBtn: document.getElementById("relayoutBtn"),
  fitBtn: document.getElementById("fitBtn"),
  zoomInBtn: document.getElementById("zoomInBtn"),
  zoomOutBtn: document.getElementById("zoomOutBtn"),
  layoutEditToggle: document.getElementById("layoutEditToggle"),
  hideRedundantBtn: document.getElementById("hideRedundantBtn"),
  showRedundantBtn: document.getElementById("showRedundantBtn"),
  unmergeEquivalentBtn: document.getElementById("unmergeEquivalentBtn"),
  mergeEquivalentBtn: document.getElementById("mergeEquivalentBtn"),
  directionLrBtn: document.getElementById("directionLrBtn"),
  directionTbBtn: document.getElementById("directionTbBtn"),
  edgeCurveBtn: document.getElementById("edgeCurveBtn"),
  edgeLineBtn: document.getElementById("edgeLineBtn"),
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
  redundantEdgeCount: document.getElementById("redundantEdgeCount"),
  issueCount: document.getElementById("issueCount"),
  issues: document.getElementById("issues"),
  detail: document.getElementById("detail"),
  parents: document.getElementById("parents"),
  children: document.getElementById("children"),
  svg: document.getElementById("graphSvg"),
  viewport: document.getElementById("viewport"),
  edgeLayer: document.getElementById("edgeLayer"),
  nodeLayer: document.getElementById("nodeLayer"),
  selectionRect: document.getElementById("selectionRect"),
  graphLoading: document.getElementById("graphLoading"),
  graphLoadingText: document.getElementById("graphLoadingText"),
  graphLoadingBar: document.getElementById("graphLoadingBar"),
  appBusyOverlay: document.getElementById("appBusyOverlay"),
  appBusyTitle: document.getElementById("appBusyTitle"),
  appBusyText: document.getElementById("appBusyText"),
};

function svgEl(name, attrs = {}) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  return node;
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
    const err = new Error(data.error || `请求失败: ${res.status}`);
    err.payload = data;
    throw err;
  }
  return data;
}

async function loadProjects(preferredId = null) {
  const data = await api("/api/projects");
  state.projects = data.projects || [];
  if (!state.projects.length) {
    state.project = null;
    resetProjectViewState();
    renderProjectMenu();
    renderLayoutStatus();
    return;
  }
  const currentId = preferredId || state.project?.id;
  const previousId = state.project?.id;
  state.project = state.projects.find((project) => project.id === currentId) || state.projects[0];
  if (previousId !== state.project.id) resetProjectViewState();
  renderProjectMenu();
  await loadGraph();
  await loadTypeColors();
}

function resetProjectViewState() {
  state.selected = "";
  state.highlightMode = "all";
  state.showRedundantEdges = false;
  state.mergeEquivalent = true;
  state.graphDirection = "lr";
  state.edgeStyle = "curve";
  state.selectedNodes.clear();
  state.dirtyPositions.clear();
  state.drag = null;
  state.pan = null;
  state.boxSelect = null;
  el.searchInput.value = "";
  renderSearchOptions("", false);
  updateDisplayControls();
}

function renderProjectMenu() {
  const name = state.project ? state.project.name : "选择项目";
  el.projectButton.textContent = name;
  el.renameProjectInput.value = state.project ? state.project.name : "";
  el.projectList.innerHTML = "";
  for (const project of state.projects) {
    const button = document.createElement("button");
    button.className = `project-menu-item ${state.project?.id === project.id ? "active" : ""}`;
    button.textContent = `${project.name} (${project.job_count})`;
    button.title = project.name;
    button.addEventListener("click", async () => {
      const changed = state.project?.id !== project.id;
      state.project = project;
      if (changed) resetProjectViewState();
      el.projectMenu.classList.remove("open");
      renderProjectMenu();
      await loadGraph();
      await loadTypeColors();
    });
    el.projectList.appendChild(button);
  }
}

async function loadGraph() {
  if (!state.project) return;
  setGraphLoading(true, "正在读取数据", 0);
  try {
    state.fullGraph = await api(`/api/projects/${state.project.id}/graph?include_redundant=1`);
    state.graphDirection = state.fullGraph.layout_direction === "tb" ? "tb" : "lr";
    applyGraphView();
    state.dirtyPositions.clear();
    state.selectedNodes.clear();
    state.selected = "";
    buildIndexes();
    renderAll();
    fitGraph();
  } catch (err) {
    setGraphLoading(false);
    throw err;
  }
}

function buildIndexes() {
  state.nodesById = new Map();
  state.rawNodesById = new Map();
  state.groupByJob = new Map();
  state.groupParents = new Map();
  state.groupChildren = new Map();
  state.parents = new Map();
  state.children = new Map();
  for (const node of (state.fullGraph?.raw_nodes || state.graph.nodes || [])) {
    state.rawNodesById.set(node.id, node);
  }
  for (const node of state.graph.nodes) {
    const jobNames = node.job_names && node.job_names.length ? node.job_names : [node.id];
    node.job_names = jobNames;
    state.nodesById.set(node.id, node);
    state.groupParents.set(node.id, new Set());
    state.groupChildren.set(node.id, new Set());
    for (const jobName of jobNames) {
      state.nodesById.set(jobName, node);
      state.groupByJob.set(jobName, node.id);
      state.parents.set(jobName, new Set());
      state.children.set(jobName, new Set());
    }
  }
  for (const edge of visibleEdges()) {
    if (!state.groupParents.has(edge.target)) state.groupParents.set(edge.target, new Set());
    if (!state.groupChildren.has(edge.source)) state.groupChildren.set(edge.source, new Set());
    state.groupParents.get(edge.target).add(edge.source);
    state.groupChildren.get(edge.source).add(edge.target);
  }
  for (const edge of visibleOriginalEdges()) {
    if (!state.parents.has(edge.target)) state.parents.set(edge.target, new Set());
    if (!state.children.has(edge.source)) state.children.set(edge.source, new Set());
    state.parents.get(edge.target).add(edge.source);
    state.children.get(edge.source).add(edge.target);
  }
  state.rawBounds = rawGraphBounds();
}

function applyGraphView() {
  const payload = state.fullGraph || state.graph;
  if (!payload) return;
  const rawNodes = payload.raw_nodes || payload.nodes || [];
  const rawEdges = payload.raw_edges || payload.original_edges || payload.edges || [];
  const nodes = state.mergeEquivalent ? buildMergedNodes(rawNodes, rawEdges) : rawNodes;
  const edges = state.mergeEquivalent ? buildMergedEdges(nodes, rawEdges) : rawEdges;
  state.graph = {
    ...payload,
    nodes,
    edges,
    original_edges: rawEdges,
    stats: {
      ...(payload.stats || {}),
      node_count: nodes.length,
      edge_count: edges.length,
      merged_node_count: rawNodes.length - nodes.length,
    },
  };
}

function buildMergedNodes(rawNodes, rawEdges) {
  const visibleIds = new Set(rawNodes.map((node) => node.id));
  const parentMap = new Map(rawNodes.map((node) => [node.id, new Set()]));
  const childMap = new Map(rawNodes.map((node) => [node.id, new Set()]));
  for (const edge of rawEdges) {
    if (!visibleIds.has(edge.source) || !visibleIds.has(edge.target)) continue;
    parentMap.get(edge.target).add(edge.source);
    childMap.get(edge.source).add(edge.target);
  }

  const groups = new Map();
  for (const node of rawNodes) {
    const key = `${[...(parentMap.get(node.id) || [])].sort().join("\u0001")}\u0002${[...(childMap.get(node.id) || [])].sort().join("\u0001")}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(node);
  }

  return [...groups.values()].map((groupNodes) => {
    const sorted = [...groupNodes].sort((a, b) => String(a.job_nm).localeCompare(String(b.job_nm)));
    const base = [...groupNodes].sort((a, b) => Number(a.x) - Number(b.x) || Number(a.y) - Number(b.y) || String(a.job_nm).localeCompare(String(b.job_nm)))[0];
    const jobNames = sorted.map((node) => node.job_nm);
    const sameType = new Set(sorted.map((node) => node.job_type)).size === 1;
    const sameColor = new Set(sorted.map((node) => node.color || "#E8E8E8")).size === 1;
    return {
      id: base.job_nm,
      job_nm: base.job_nm,
      job_names: jobNames,
      jobs: sorted.flatMap((node) => node.jobs && node.jobs.length ? node.jobs : [{
        job_nm: node.job_nm,
        job_type: node.job_type,
        comment1: node.comment1,
        comment2: node.comment2,
        comment3: node.comment3,
        type_comment: node.type_comment,
      }]),
      job_type: sameType ? base.job_type : "多个类型",
      comment1: sorted.length === 1 ? base.comment1 : "",
      comment2: sorted.length === 1 ? base.comment2 : "",
      comment3: sorted.length === 1 ? base.comment3 : "",
      type_comment: sameType ? base.type_comment : "",
      x: Number(base.x || 0),
      y: Number(base.y || 0),
      width: Math.max(...sorted.map(nodeWidth)),
      height: Math.max(NODE_H, 30 + jobNames.length * 20),
      pinned: sorted.some((node) => Boolean(node.pinned)),
      color: sameColor ? (base.color || "#E8E8E8") : "#E8E8E8",
    };
  }).sort((a, b) => String(a.id).localeCompare(String(b.id)));
}

function buildMergedEdges(nodes, rawEdges) {
  const groupByJob = new Map();
  for (const node of nodes) {
    const jobNames = node.job_names && node.job_names.length ? node.job_names : [node.id];
    for (const jobName of jobNames) groupByJob.set(jobName, node.id);
  }
  const edgeMap = new Map();
  for (const edge of rawEdges) {
    const source = groupByJob.get(edge.source);
    const target = groupByJob.get(edge.target);
    if (!source || !target || source === target) continue;
    const key = `${source}->${target}`;
    if (!edgeMap.has(key)) {
      edgeMap.set(key, { source, target, is_redundant: Boolean(edge.is_redundant) });
    } else {
      const existing = edgeMap.get(key);
      existing.is_redundant = existing.is_redundant && Boolean(edge.is_redundant);
    }
  }
  return [...edgeMap.values()].sort((a, b) => a.source.localeCompare(b.source) || a.target.localeCompare(b.target));
}

function visibleEdges() {
  return (state.graph.edges || []).filter((edge) => state.showRedundantEdges || !edge.is_redundant);
}

function visibleOriginalEdges() {
  return (state.graph.original_edges || state.graph.edges || []).filter((edge) => state.showRedundantEdges || !edge.is_redundant);
}

function renderAll() {
  el.statusText.textContent = state.project ? "" : "未加载数据";
  const stats = state.graph.stats || {};
  el.nodeCount.textContent = stats.node_count || 0;
  el.edgeCount.textContent = visibleEdges().length;
  el.redundantEdgeCount.textContent = stats.redundant_edge_count || 0;
  el.issueCount.textContent = stats.issue_count || 0;
  updateDisplayControls();
  renderSearchOptions(el.searchInput.value.trim(), false);
  renderIssues();
  renderLayoutStatus();
  renderGraph();
  renderDetail();
}

function renderLayoutStatus() {
  const count = state.dirtyPositions.size;
  el.layoutStatus.textContent = count
    ? `${count} 个节点位置未保存`
    : (state.layoutEditEnabled && state.selectedNodes.size > 1 ? `${state.selectedNodes.size} 个节点已选中` : "没有未保存调整");
  el.layoutEditToggle.checked = state.layoutEditEnabled;
  el.layoutEditToggle.parentElement?.classList.toggle("editing", state.layoutEditEnabled);
  el.svg.classList.toggle("layout-editing", state.layoutEditEnabled);
  el.svg.classList.toggle("layout-locked", !state.layoutEditEnabled);
  el.svg.classList.toggle("hide-redundant", !state.showRedundantEdges);
  el.saveLayoutBtn.disabled = !state.project || !state.layoutEditEnabled || !count;
  el.discardLayoutBtn.disabled = !state.project || !state.layoutEditEnabled || !count;
  el.relayoutBtn.disabled = !state.project || !state.layoutEditEnabled;
}

function refreshGraphState() {
  buildIndexes();
  const stats = state.graph.stats || {};
  el.edgeCount.textContent = visibleEdges().length;
  el.redundantEdgeCount.textContent = stats.redundant_edge_count || 0;
  updateDisplayControls();
  renderLayoutStatus();

  const related = relatedSets();
  const filtering = related.nodes.size > 0;
  for (const path of el.edgeLayer.querySelectorAll(".edge")) {
    const key = `${path.dataset.source}->${path.dataset.target}`;
    path.classList.toggle("dim", filtering && !related.edges.has(key));
    path.classList.toggle("highlight", related.edges.has(key));
  }
  for (const group of el.nodeLayer.querySelectorAll(".node")) {
    const id = group.dataset.id;
    group.classList.toggle("dim", filtering && !related.nodes.has(id));
    const node = state.nodesById.get(id);
    const jobNames = node?.job_names && node.job_names.length ? node.job_names : [id];
    group.classList.toggle("active", jobNames.includes(state.selected) || id === state.selected);
    group.classList.toggle("box-selected", state.selectedNodes.has(id));
  }
  renderDetail();
}

async function redrawGraphDisplay(fit = false) {
  await renderGraph();
  if (fit) fitGraph();
}

function setGraphDirection(direction) {
  if (state.graphDirection === direction) return;
  state.graphDirection = direction;
  updateDisplayControls();
  redrawGraphDisplay(true);
}

function setEdgeStyle(style) {
  if (state.edgeStyle === style) return;
  state.edgeStyle = style;
  updateDisplayControls();
  redrawGraphDisplay(false);
}

function setMergeEquivalent(merge) {
  if (state.mergeEquivalent === merge) return;
  state.mergeEquivalent = merge;
  state.selected = "";
  el.searchInput.value = "";
  state.selectedNodes.clear();
  applyGraphView();
  buildIndexes();
  updateDisplayControls();
  renderAll();
  fitGraph();
}

function renderSearchOptions(query = "", open = true) {
  el.searchOptions.innerHTML = "";
  const lower = query.toLowerCase();
  const matches = state.graph.nodes
    .flatMap((node) => node.job_names && node.job_names.length ? node.job_names : [node.id])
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
  positionSearchOptions(open);
}

function positionSearchOptions(open) {
  el.searchOptions.classList.toggle("open", open);
  if (!open) return;
  const rect = el.searchCombo.getBoundingClientRect();
  const margin = 12;
  el.searchOptions.style.left = `${Math.max(margin, rect.left)}px`;
  el.searchOptions.style.top = `${rect.bottom + 4}px`;
  el.searchOptions.style.minWidth = `${rect.width}px`;
  el.searchOptions.style.maxWidth = `${Math.max(240, window.innerWidth - Math.max(margin, rect.left) - margin)}px`;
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
    div.className = `issue ${issue.severity === "warning" ? "warning" : "error"}`;
    const label = issue.severity === "warning" ? "轻微" : "严重";
    div.textContent = `[${label}] ${issue.message} ${issue.pre_job || ""} ${issue.job_nm || ""}`.trim();
    el.issues.appendChild(div);
  }
}

function relatedSets() {
  if (!state.selected || !state.nodesById.has(state.selected) || state.highlightMode === "none") {
    return { nodes: new Set(), edges: new Set() };
  }
  const selectedGroup = state.groupByJob.get(state.selected) || state.selected;
  const nodes = new Set([selectedGroup]);
  const edges = new Set();
  const walkUp = state.highlightMode === "all" || state.highlightMode === "up";
  const walkDown = state.highlightMode === "all" || state.highlightMode === "down";
  if (walkUp) {
    const stack = [selectedGroup];
    while (stack.length) {
      const current = stack.pop();
      for (const parent of state.groupParents.get(current) || []) {
        edges.add(`${parent}->${current}`);
        if (!nodes.has(parent)) {
          nodes.add(parent);
          stack.push(parent);
        }
      }
    }
  }
  if (walkDown) {
    const stack = [selectedGroup];
    while (stack.length) {
      const current = stack.pop();
      for (const child of state.groupChildren.get(current) || []) {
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

function nextFrame() {
  return new Promise((resolve) => {
    if (typeof requestAnimationFrame === "function") {
      requestAnimationFrame(resolve);
    } else {
      setTimeout(resolve, 0);
    }
  });
}

function setGraphLoading(visible, text = "", percent = 0) {
  if (!el.graphLoading) return;
  el.graphLoading.classList.toggle("hidden", !visible);
  if (el.graphLoadingText) el.graphLoadingText.textContent = text;
  if (el.graphLoadingBar) el.graphLoadingBar.style.width = `${Math.max(0, Math.min(100, percent))}%`;
}

function setAppBusy(visible, title = "", text = "") {
  if (!el.appBusyOverlay) return;
  el.appBusyOverlay.classList.toggle("hidden", !visible);
  if (el.appBusyTitle) el.appBusyTitle.textContent = title || "正在处理";
  if (el.appBusyText) {
    el.appBusyText.textContent = text;
    el.appBusyText.classList.toggle("hidden", !text);
  }
}

function updateGraphLoading(stage, done, total) {
  const safeTotal = Math.max(1, total);
  setGraphLoading(true, `${stage} ${done}/${total}`, (done / safeTotal) * 100);
}

async function renderGraph() {
  const version = ++state.renderVersion;
  const edges = [...state.graph.edges];
  const nodes = [...state.graph.nodes];
  const totalItems = edges.length + nodes.length;
  const showLoader = totalItems > 300;

  if (showLoader) {
    setGraphLoading(true, "准备绘制", 0);
    await nextFrame();
    if (version !== state.renderVersion) return;
  } else {
    setGraphLoading(false);
  }

  el.edgeLayer.innerHTML = "";
  el.nodeLayer.innerHTML = "";
  const related = relatedSets();
  const filtering = related.nodes.size > 0;

  const edgeMeta = buildEdgeMeta(edges);
  const edgeBatchSize = 180;
  for (let index = 0; index < edges.length; index += edgeBatchSize) {
    if (version !== state.renderVersion) return;
    const fragment = document.createDocumentFragment();
    for (let offset = 0; offset < edgeBatchSize && index + offset < edges.length; offset += 1) {
      const edge = edges[index + offset];
      const source = state.nodesById.get(edge.source);
      const target = state.nodesById.get(edge.target);
      if (!source || !target) continue;
      const key = `${edge.source}->${edge.target}`;
      const path = svgEl("path", {
        class: `edge ${edge.is_redundant ? "redundant" : ""} ${filtering && !related.edges.has(key) ? "dim" : ""} ${related.edges.has(key) ? "highlight" : ""}`,
        d: edgePath(source, target, edgeMeta.get(key)),
        stroke: edge.is_redundant ? "#A7AFBA" : EDGE_COLORS[(index + offset) % EDGE_COLORS.length],
        "data-source": edge.source,
        "data-target": edge.target,
        "data-source-offset": edgeMeta.get(key)?.sourceOffset || 0,
        "data-target-offset": edgeMeta.get(key)?.targetOffset || 0,
        "data-route-offset": edgeMeta.get(key)?.routeOffset || 0,
        "data-line-axis": edgeMeta.get(key)?.lineAxis ?? "",
      });
      fragment.appendChild(path);
    }
    el.edgeLayer.appendChild(fragment);
    applyTransform();
    if (showLoader) updateGraphLoading("正在绘制连线", Math.min(index + edgeBatchSize, edges.length), edges.length);
    await nextFrame();
  }

  const nodeBatchSize = 80;
  for (let index = 0; index < nodes.length; index += nodeBatchSize) {
    if (version !== state.renderVersion) return;
    const fragment = document.createDocumentFragment();
    for (let offset = 0; offset < nodeBatchSize && index + offset < nodes.length; offset += 1) {
      const node = nodes[index + offset];
      fragment.appendChild(createNodeGroup(node, filtering, related));
    }
    el.nodeLayer.appendChild(fragment);
    applyTransform();
    if (showLoader) updateGraphLoading("正在绘制任务", Math.min(index + nodeBatchSize, nodes.length), nodes.length);
    await nextFrame();
  }

  applyTransform();
  if (version === state.renderVersion) setGraphLoading(false);
}

function createNodeGroup(node, filtering, related) {
  const visible = !filtering || related.nodes.has(node.id);
  const jobNames = node.job_names && node.job_names.length ? node.job_names : [node.job_nm || node.id];
  const active = jobNames.includes(state.selected) || node.id === state.selected;
  const box = displayBox(node);
  const group = svgEl("g", {
    class: `node ${active ? "active" : ""} ${state.selectedNodes.has(node.id) ? "box-selected" : ""} ${!visible ? "dim" : ""}`,
    transform: `translate(${box.x}, ${box.y})`,
    "data-id": node.id,
  });
  group.appendChild(svgEl("rect", {
    class: "node-card",
    width: nodeWidth(node),
    height: nodeHeight(node),
    fill: node.color || "#E8E8E8",
  }));
  const lines = jobNames.length > 1 ? jobNames : [node.job_nm, node.comment1, node.comment2, node.comment3].filter(Boolean);
  const startY = jobNames.length > 1 ? 30 : (lines.length <= 1 ? 54 : 32);
  const displayLines = jobNames.length > 1 ? lines : lines.slice(0, 4);
  displayLines.forEach((line, index) => {
    const text = svgEl("text", {
      x: nodeWidth(node) / 2,
      y: startY + index * (jobNames.length > 1 ? 20 : 18),
      "text-anchor": "middle",
      class: jobNames.length > 1 || index === 0 ? "node-title" : "node-comment",
    });
    text.textContent = jobNames.length > 1 || index === 0 ? line : truncateByWidth(line, nodeWidth(node) - 28, 12);
    const title = svgEl("title");
    title.textContent = line;
    text.appendChild(title);
    group.appendChild(text);
  });
  group.addEventListener("mousedown", (event) => startNodeDrag(event, node.id));
  group.addEventListener("click", (event) => {
    event.stopPropagation();
  });
  group.addEventListener("dblclick", (event) => {
    event.stopPropagation();
    selectNode(active ? state.selected : jobNames[0], true);
  });
  return group;
}

function truncate(value, max) {
  const text = String(value || "");
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

function truncateByWidth(value, maxWidth, fontSize = 12) {
  const text = String(value || "");
  const maxUnits = Math.max(4, Math.floor(maxWidth / (fontSize * 0.62)));
  let units = 0;
  let result = "";
  for (const char of text) {
    const next = char.charCodeAt(0) > 127 ? 1.65 : 1;
    if (units + next > maxUnits) return `${result}…`;
    result += char;
    units += next;
  }
  return text;
}

function nodeWidth(node) {
  return Number(node.width || 230);
}

function nodeHeight(node) {
  return Number(node.height || NODE_H);
}

function rawGraphBounds() {
  if (!state.graph.nodes.length) return { minX: 0, minY: 0 };
  return {
    minX: Math.min(...state.graph.nodes.map((node) => node.x)),
    minY: Math.min(...state.graph.nodes.map((node) => node.y)),
  };
}

function layoutDirection() {
  return state.graph.layout_direction === "tb" ? "tb" : "lr";
}

function displayBox(node) {
  const sourceDirection = layoutDirection();
  if (sourceDirection === state.graphDirection) {
    return {
      x: node.x,
      y: node.y,
      width: nodeWidth(node),
      height: nodeHeight(node),
    };
  }
  const bounds = state.rawBounds || rawGraphBounds();
  if (sourceDirection === "lr" && state.graphDirection === "tb") {
    return {
      x: DISPLAY_MARGIN + (node.y - bounds.minY) * TOP_DOWN_X_SCALE,
      y: DISPLAY_MARGIN + (node.x - bounds.minX) * TOP_DOWN_Y_SCALE,
      width: nodeWidth(node),
      height: nodeHeight(node),
    };
  }
  return {
    x: DISPLAY_MARGIN + (node.y - bounds.minY) / TOP_DOWN_Y_SCALE,
    y: DISPLAY_MARGIN + (node.x - bounds.minX) / TOP_DOWN_X_SCALE,
    width: nodeWidth(node),
    height: nodeHeight(node),
  };
}

function displayDeltaToRawDelta(dx, dy) {
  const sourceDirection = layoutDirection();
  if (sourceDirection === state.graphDirection) return { x: dx, y: dy };
  if (sourceDirection === "lr" && state.graphDirection === "tb") {
    return { x: dy / TOP_DOWN_Y_SCALE, y: dx / TOP_DOWN_X_SCALE };
  }
  return { x: dy * TOP_DOWN_X_SCALE, y: dx * TOP_DOWN_Y_SCALE };
}

function displayCenter(node) {
  const box = displayBox(node);
  return {
    x: box.x + box.width / 2,
    y: box.y + box.height / 2,
  };
}

function updateDisplayControls() {
  el.directionLrBtn?.classList.toggle("active", state.graphDirection === "lr");
  el.directionTbBtn?.classList.toggle("active", state.graphDirection === "tb");
  el.edgeCurveBtn?.classList.toggle("active", state.edgeStyle === "curve");
  el.edgeLineBtn?.classList.toggle("active", state.edgeStyle === "line");
  el.hideRedundantBtn?.classList.toggle("active", !state.showRedundantEdges);
  el.showRedundantBtn?.classList.toggle("active", state.showRedundantEdges);
  el.unmergeEquivalentBtn?.classList.toggle("active", !state.mergeEquivalent);
  el.mergeEquivalentBtn?.classList.toggle("active", state.mergeEquivalent);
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

  function nodeCenterY(id) {
    const node = state.nodesById.get(id);
    return node ? displayCenter(node).y : 0;
  }

  function nodeCenterX(id) {
    const node = state.nodesById.get(id);
    return node ? displayCenter(node).x : 0;
  }

  const compareByEdgeSide = state.graphDirection === "tb"
    ? ((a, b) => nodeCenterX(a) - nodeCenterX(b) || nodeCenterY(a) - nodeCenterY(b) || a.localeCompare(b))
    : ((a, b) => nodeCenterY(a) - nodeCenterY(b) || nodeCenterX(a) - nodeCenterX(b) || a.localeCompare(b));
  for (const targets of outgoing.values()) {
    targets.sort(compareByEdgeSide);
  }
  for (const sources of incoming.values()) {
    sources.sort(compareByEdgeSide);
  }

  const meta = new Map();
  const sourceLineAxis = new Map();
  for (const [source, targets] of outgoing.entries()) {
    const sourceNode = state.nodesById.get(source);
    if (!sourceNode || targets.length < 2) continue;
    const sourceBox = displayBox(sourceNode);
    if (state.graphDirection === "tb") {
      const y1 = sourceBox.y + sourceBox.height;
      const targetYs = targets
        .map((target) => state.nodesById.get(target))
        .filter(Boolean)
        .map((targetNode) => displayBox(targetNode).y);
      if (targetYs.length) {
        sourceLineAxis.set(source, y1 + (Math.min(...targetYs) - y1) / 2);
      }
    } else {
      const x1 = sourceBox.x + sourceBox.width;
      const targetXs = targets
        .map((target) => state.nodesById.get(target))
        .filter(Boolean)
        .map((targetNode) => displayBox(targetNode).x);
      if (targetXs.length) {
        sourceLineAxis.set(source, x1 + (Math.min(...targetXs) - x1) / 2);
      }
    }
  }

  for (const edge of edges) {
    const outList = outgoing.get(edge.source) || [];
    const inList = incoming.get(edge.target) || [];
    const sourceRank = outList.indexOf(edge.target) - (outList.length - 1) / 2;
    const targetRank = inList.indexOf(edge.source) - (inList.length - 1) / 2;
    const routeOffset = (sourceRank * 14) + (targetRank * 7);
    meta.set(`${edge.source}->${edge.target}`, {
      sourceOffset: 0,
      targetOffset: 0,
      routeOffset: Math.max(-110, Math.min(110, routeOffset)),
      lineAxis: sourceLineAxis.get(edge.source),
    });
  }
  return meta;
}

function edgePath(source, target, meta = { sourceOffset: 0, targetOffset: 0, routeOffset: 0 }) {
  const sourceBox = displayBox(source);
  const targetBox = displayBox(target);
  if (state.graphDirection === "tb") {
    const x1 = sourceBox.x + sourceBox.width / 2;
    const y1 = sourceBox.y + sourceBox.height;
    const x2 = targetBox.x + targetBox.width / 2;
    const y2 = targetBox.y;
    if (state.edgeStyle === "line") {
      const midY = Number.isFinite(meta.lineAxis) ? meta.lineAxis : (y1 + y2) / 2 + (meta.routeOffset || 0);
      return `M${x1},${y1} V${midY} H${x2} V${y2}`;
    }
    const distance = Math.max(60, Math.abs(y2 - y1) * 0.5);
    return `M${x1},${y1} C${x1},${y1 + distance} ${x2},${y2 - distance} ${x2},${y2}`;
  }
  const x1 = sourceBox.x + sourceBox.width;
  const y1 = sourceBox.y + sourceBox.height / 2;
  const x2 = targetBox.x;
  const y2 = targetBox.y + targetBox.height / 2;
  if (state.edgeStyle === "line") {
    const midX = Number.isFinite(meta.lineAxis) ? meta.lineAxis : (x1 + x2) / 2 + (meta.routeOffset || 0);
    return `M${x1},${y1} H${midX} V${y2} H${x2}`;
  }
  const distance = Math.max(60, Math.abs(x2 - x1) * 0.5);
  return `M${x1},${y1} C${x1 + distance},${y1} ${x2 - distance},${y2} ${x2},${y2}`;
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
  const detailJobs = node.jobs && node.jobs.length ? node.jobs : [{
    job_nm: node.job_nm,
    job_type: node.job_type,
    comment1: node.comment1,
    comment2: node.comment2,
    comment3: node.comment3,
    type_comment: node.type_comment,
  }];
  for (const job of detailJobs) {
    el.detail.appendChild(createDetailCard(job, node));
  }
  const relationBase = detailJobs.find((job) => job.job_nm === state.selected)?.job_nm || detailJobs[0].job_nm;
  renderTaskList(el.parents, [...(state.parents.get(relationBase) || [])].sort());
  renderTaskList(el.children, [...(state.children.get(relationBase) || [])].sort());
  return;
  const selectedJob = (node.jobs || []).find((job) => job.job_nm === state.selected) || {
    job_nm: node.job_nm,
    job_type: node.job_type,
    comment1: node.comment1,
    comment2: node.comment2,
    comment3: node.comment3,
    type_comment: node.type_comment,
  };
  const card = document.createElement("div");
  card.className = "detail-card";
  card.innerHTML = `
    <div class="detail-title"></div>
    <div class="detail-line">类型：${node.job_type || "未分类"}</div>
    <div class="detail-line">坐标：${Math.round(node.x)}, ${Math.round(node.y)}</div>
  `;
  card.querySelector(".detail-title").textContent = selectedJob.job_nm;
  const detailLines = card.querySelectorAll(".detail-line");
  if (detailLines[0]) detailLines[0].textContent = `类型：${node.job_type || "未分类"}`;
  if (detailLines[1]) detailLines[1].textContent = `坐标：${Math.round(node.x)}, ${Math.round(node.y)}`;
  if (detailLines[0]) detailLines[0].textContent = `类型：${selectedJob.job_type || "未分类"}`;
  if (detailLines[1]) detailLines[1].textContent = `坐标：${Math.round(node.x)}, ${Math.round(node.y)}`;
  if (selectedJob.type_comment) {
    const typeLine = document.createElement("div");
    typeLine.className = "detail-line";
    typeLine.textContent = `类型备注：${node.type_comment}`;
    typeLine.textContent = `类型备注：${selectedJob.type_comment}`;
    card.appendChild(typeLine);
  }
  for (const comment of [selectedJob.comment1, selectedJob.comment2, selectedJob.comment3].filter(Boolean)) {
    const line = document.createElement("div");
    line.className = "detail-line";
    line.textContent = comment;
    card.appendChild(line);
  }
  el.detail.appendChild(card);
  renderTaskList(el.parents, [...(state.parents.get(state.selected) || [])].sort());
  renderTaskList(el.children, [...(state.children.get(state.selected) || [])].sort());
}

function createDetailCard(job, node) {
  const card = document.createElement("div");
  card.className = "detail-card";
  const title = document.createElement("div");
  title.className = "detail-title";
  title.textContent = job.job_nm;
  card.appendChild(title);

  const typeLine = document.createElement("div");
  typeLine.className = "detail-line";
  typeLine.textContent = `类型：${job.type_comment || job.job_type || "未分类"}`;
  card.appendChild(typeLine);

  for (const comment of [job.comment1, job.comment2, job.comment3].filter(Boolean)) {
    const line = document.createElement("div");
    line.className = "detail-line";
    line.textContent = comment;
    card.appendChild(line);
  }
  return card;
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
      if (window.getSelection()?.toString()) return;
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
  if (!state.layoutEditEnabled) return;
  if (event.ctrlKey) {
    startBoxSelect(event);
    return;
  }
  event.stopPropagation();
  const node = state.nodesById.get(id);
  const point = clientPointToGraph(event);
  if (!state.selectedNodes.has(id)) {
    state.selectedNodes.clear();
    state.selectedNodes.add(id);
    renderSelectionState();
  }
  const ids = state.selectedNodes.has(id) ? [...state.selectedNodes] : [id];
  const positions = new Map();
  const rawPositions = new Map();
  for (const nodeId of ids) {
    const selectedNode = state.nodesById.get(nodeId);
    if (!selectedNode) continue;
    positions.set(nodeId, { x: selectedNode.x, y: selectedNode.y });
    const jobNames = selectedNode.job_names && selectedNode.job_names.length ? selectedNode.job_names : [selectedNode.id];
    for (const jobName of jobNames) {
      const rawNode = state.rawNodesById.get(jobName);
      if (rawNode) rawPositions.set(jobName, { x: rawNode.x, y: rawNode.y });
    }
  }
  state.drag = { ids, startX: point.x, startY: point.y, positions, rawPositions };
  if (ids.length === 1) selectNode(id, false);
}

function moveNode(event) {
  if (!state.drag) return;
  const point = clientPointToGraph(event);
  const dx = point.x - state.drag.startX;
  const dy = point.y - state.drag.startY;
  for (const id of state.drag.ids) {
    const node = state.nodesById.get(id);
    const start = state.drag.positions.get(id);
    if (!node || !start) continue;
    const rawDelta = displayDeltaToRawDelta(dx, dy);
    node.x = clampPosition(start.x + rawDelta.x);
    node.y = clampPosition(start.y + rawDelta.y);
    const rawDx = node.x - start.x;
    const rawDy = node.y - start.y;
    const jobNames = node.job_names && node.job_names.length ? node.job_names : [node.id];
    for (const jobName of jobNames) {
      const rawNode = state.rawNodesById.get(jobName);
      const rawStart = state.drag.rawPositions.get(jobName);
      if (!rawNode || !rawStart) continue;
      rawNode.x = clampPosition(rawStart.x + rawDx);
      rawNode.y = clampPosition(rawStart.y + rawDy);
    }
    updateMovedNode(node.id);
  }
  renderDetail();
}

function clampPosition(value) {
  if (!Number.isFinite(value)) return 0;
  return Math.max(-POSITION_LIMIT, Math.min(POSITION_LIMIT, value));
}

function updateMovedNode(id) {
  for (const group of el.nodeLayer.querySelectorAll(".node")) {
    if (group.dataset.id === id) {
      const node = state.nodesById.get(id);
      const box = displayBox(node);
      group.setAttribute("transform", `translate(${box.x}, ${box.y})`);
      break;
    }
  }
  const affectedSources = new Set([id]);
  for (const path of el.edgeLayer.querySelectorAll(".edge")) {
    if (path.dataset.target === id) affectedSources.add(path.dataset.source);
  }
  const currentMeta = buildEdgeMeta(visibleEdges());
  for (const path of el.edgeLayer.querySelectorAll(".edge")) {
    if (!affectedSources.has(path.dataset.source) && path.dataset.target !== id) continue;
    const source = state.nodesById.get(path.dataset.source);
    const target = state.nodesById.get(path.dataset.target);
    if (!source || !target) continue;
    const key = `${path.dataset.source}->${path.dataset.target}`;
    const meta = currentMeta.get(key) || {
      sourceOffset: Number(path.dataset.sourceOffset || 0),
      targetOffset: Number(path.dataset.targetOffset || 0),
      routeOffset: Number(path.dataset.routeOffset || 0),
    };
    if (Number.isFinite(meta.lineAxis)) {
      path.dataset.lineAxis = String(meta.lineAxis);
    } else {
      path.dataset.lineAxis = "";
    }
    path.setAttribute("d", edgePath(source, target, meta));
  }
}

function endNodeDrag() {
  if (!state.drag) return;
  const ids = state.drag.ids;
  state.drag = null;
  for (const id of ids) {
    const node = state.nodesById.get(id);
    if (!node) continue;
    const jobNames = node.job_names && node.job_names.length ? node.job_names : [node.id];
    for (const jobName of jobNames) {
      const rawNode = state.rawNodesById.get(jobName);
      state.dirtyPositions.set(jobName, {
        x: rawNode ? rawNode.x : node.x,
        y: rawNode ? rawNode.y : node.y,
      });
    }
  }
  renderLayoutStatus();
}

function startBoxSelect(event) {
  if (!state.layoutEditEnabled || event.button !== 0) return;
  event.preventDefault();
  event.stopPropagation();
  endNodeDrag();
  endPan();
  const point = clientPointToGraph(event);
  state.boxSelect = { startX: point.x, startY: point.y, endX: point.x, endY: point.y };
  state.selectedNodes.clear();
  updateSelectionRect();
  renderSelectionState();
  state.suppressNextSvgClick = true;
}

function moveBoxSelect(event) {
  if (!state.boxSelect) return;
  const point = clientPointToGraph(event);
  state.boxSelect.endX = point.x;
  state.boxSelect.endY = point.y;
  updateSelectionRect();
  const rect = normalizedBoxSelect();
  state.selectedNodes = new Set(
    state.graph.nodes
      .filter((node) => nodeIntersectsRect(node, rect))
      .map((node) => node.id),
  );
  renderSelectionState();
}

function endBoxSelect() {
  if (!state.boxSelect) return;
  state.boxSelect = null;
  el.selectionRect.classList.add("hidden");
  renderSelectionState();
  renderLayoutStatus();
  state.suppressNextSvgClick = true;
  state.lastViewGestureAt = performance.now();
}

function normalizedBoxSelect() {
  const selection = state.boxSelect;
  return {
    minX: Math.min(selection.startX, selection.endX),
    minY: Math.min(selection.startY, selection.endY),
    maxX: Math.max(selection.startX, selection.endX),
    maxY: Math.max(selection.startY, selection.endY),
  };
}

function updateSelectionRect() {
  if (!state.boxSelect) return;
  const rect = normalizedBoxSelect();
  el.selectionRect.classList.remove("hidden");
  el.selectionRect.setAttribute("x", rect.minX);
  el.selectionRect.setAttribute("y", rect.minY);
  el.selectionRect.setAttribute("width", Math.max(0, rect.maxX - rect.minX));
  el.selectionRect.setAttribute("height", Math.max(0, rect.maxY - rect.minY));
}

function nodeIntersectsRect(node, rect) {
  const box = displayBox(node);
  const nodeRect = {
    minX: box.x,
    minY: box.y,
    maxX: box.x + box.width,
    maxY: box.y + box.height,
  };
  return nodeRect.minX <= rect.maxX
    && nodeRect.maxX >= rect.minX
    && nodeRect.minY <= rect.maxY
    && nodeRect.maxY >= rect.minY;
}

function renderSelectionState() {
  for (const group of el.nodeLayer.querySelectorAll(".node")) {
    group.classList.toggle("box-selected", state.selectedNodes.has(group.dataset.id));
  }
}

function applyTransform() {
  el.viewport.setAttribute("transform", `translate(${state.view.x}, ${state.view.y}) scale(${state.view.scale})`);
}

function graphBounds() {
  if (!state.graph.nodes.length) return { minX: 0, minY: 0, maxX: 800, maxY: 600 };
  const boxes = state.graph.nodes.map(displayBox);
  return {
    minX: Math.min(...boxes.map((box) => box.x)),
    minY: Math.min(...boxes.map((box) => box.y)),
    maxX: Math.max(...boxes.map((box) => box.x + box.width)),
    maxY: Math.max(...boxes.map((box) => box.y + box.height)),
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
  const box = displayBox(node);
  const rect = el.svg.getBoundingClientRect();
  state.view.x = rect.width / 2 - (box.x + box.width / 2) * state.view.scale;
  state.view.y = rect.height / 2 - (box.y + box.height / 2) * state.view.scale;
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
  if (event.ctrlKey && state.layoutEditEnabled) {
    startBoxSelect(event);
    return;
  }
  if (event.button !== 0 || state.drag || state.boxSelect) return;
  state.pan = {
    x: event.clientX,
    y: event.clientY,
    startX: state.view.x,
    startY: state.view.y,
    moved: false,
  };
  el.svg.classList.add("dragging");
}

function movePan(event) {
  if (!state.pan) return;
  const dx = event.clientX - state.pan.x;
  const dy = event.clientY - state.pan.y;
  if (Math.abs(dx) > 2 || Math.abs(dy) > 2) {
    state.pan.moved = true;
    state.suppressNextSvgClick = true;
    state.lastViewGestureAt = performance.now();
  }
  state.view.x = state.pan.startX + event.clientX - state.pan.x;
  state.view.y = state.pan.startY + event.clientY - state.pan.y;
  applyTransform();
}

function endPan() {
  if (state.pan?.moved) {
    state.suppressNextSvgClick = true;
    state.lastViewGestureAt = performance.now();
  }
  state.pan = null;
  el.svg.classList.remove("dragging");
}

async function importSelectedFile() {
  const file = el.fileInput.files[0];
  if (!file || !state.project) return;
  if (!/\.(xlsx|xlsm)$/i.test(file.name)) {
    alert("请导入 Excel 文件：.xlsx 或 .xlsm");
    el.fileInput.value = "";
    return;
  }
  const ok = confirm(`导入会覆盖当前项目“${state.project.name}”的任务配置和关系。是否继续？`);
  if (!ok) {
    el.fileInput.value = "";
    return;
  }
  const form = new FormData();
  form.append("file", file);
  try {
    const result = await api(`/api/projects/${state.project.id}/import`, { method: "POST", body: form });
    const warningText = (result.warnings || []).map((item) => item.message).join("\n");
    alert(`导入成功：${result.job_count} 个任务，${result.edge_count} 条关系${warningText ? `\n${warningText}` : ""}`);
    await loadProjects(state.project.id);
  } catch (err) {
    showImportError(err);
  } finally {
    el.fileInput.value = "";
  }
}

function showImportError(err) {
  const errors = err.payload?.errors || [];
  if (!errors.length) {
    alert(err.message);
    return;
  }
  alert(`${err.message}\n${errors.slice(0, 12).map((item) => item.message).join("\n")}`);
}

async function relayout() {
  if (!state.project || !state.layoutEditEnabled) return;
  const clear = confirm("是否清空手动调整的位置并重新布局？\n选择“取消”会保留已手动调整的节点。");
  setAppBusy(true, "正在重新计算布局");
  try {
    await api(`/api/projects/${state.project.id}/layout/recompute`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        clear_pinned: clear,
        layout_direction: state.graphDirection,
        merge_equivalent: state.mergeEquivalent,
      }),
    });
    await loadGraph();
  } finally {
    setAppBusy(false);
  }
}

async function saveLayoutChanges() {
  if (!state.project || !state.layoutEditEnabled || !state.dirtyPositions.size) return;
  const positions = [...state.dirtyPositions.entries()].map(([job_nm, pos]) => ({ job_nm, x: pos.x, y: pos.y }));
  await api(`/api/projects/${state.project.id}/layout/save-batch`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ positions }),
  });
  state.dirtyPositions.clear();
  renderLayoutStatus();
}

async function discardLayoutChanges() {
  if (!state.layoutEditEnabled || !state.dirtyPositions.size) return;
  await loadGraph();
}

function exportFullSvg() {
  if (!state.project) return;
  const query = state.showRedundantEdges ? "?include_redundant=1" : "";
  saveWithDialog(
    () => window.pywebview.api.save_project_svg(state.project.id, state.project.name, state.showRedundantEdges),
    `/api/projects/${state.project.id}/export/full.svg${query}`,
  );
}

function exportExcel() {
  if (!state.project) return;
  saveWithDialog(
    () => window.pywebview.api.save_project_excel(state.project.id, state.project.name),
    `/api/projects/${state.project.id}/export/config.xlsx`,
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

async function createProject() {
  const name = el.newProjectName.value.trim();
  if (!name) {
    alert("项目名不能为空");
    return;
  }
  const result = await api("/api/projects", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
  closeNewProjectModal();
  await loadProjects(result.project.id);
}

function openNewProjectModal() {
  el.newProjectName.value = "";
  el.newProjectModal.classList.remove("hidden");
  el.newProjectName.focus();
}

function closeNewProjectModal() {
  el.newProjectModal.classList.add("hidden");
}

async function renameProject() {
  if (!state.project) return;
  const name = el.renameProjectInput.value.trim();
  if (!name) {
    alert("项目名不能为空");
    return;
  }
  await api(`/api/projects/${state.project.id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
  await loadProjects(state.project.id);
}

async function deleteProject() {
  if (!state.project) return;
  const ok = confirm(`确认删除项目“${state.project.name}”？该项目的任务、关系、布局和类型颜色都会删除。`);
  if (!ok) return;
  await api(`/api/projects/${state.project.id}`, { method: "DELETE" });
  await loadProjects();
}

async function loadTypeColors() {
  if (!state.project) return;
  const data = await api(`/api/projects/${state.project.id}/types`);
  renderTypeSettings(data.types || []);
}

function renderTypeColors(types) {
  el.typeColorRows.innerHTML = "";
  if (!types.length) {
    el.typeColorRows.textContent = "暂无类型";
    el.typeColorRows.className = "type-color-list empty";
    return;
  }
  el.typeColorRows.className = "type-color-list";
  for (const item of types) {
    const row = document.createElement("div");
    row.className = "type-row";
    row.dataset.jobType = item.job_type;
    row.innerHTML = `
      <div class="type-name" title="${item.job_type}"></div>
      <input class="type-color-code" value="${item.color}" />
      <div class="type-swatch"></div>
      <div class="type-count">${item.job_count} 个</div>
    `;
    row.querySelector(".type-name").textContent = item.job_type;
    const input = row.querySelector(".type-color-code");
    const swatch = row.querySelector(".type-swatch");
    swatch.style.background = item.color;
    input.addEventListener("input", () => {
      swatch.style.background = input.value;
    });
    el.typeColorRows.appendChild(row);
  }
}

function renderTypeSettings(types) {
  el.typeColorRows.innerHTML = "";
  if (!types.length) {
    el.typeColorRows.textContent = "暂无类型";
    el.typeColorRows.className = "type-color-list empty";
    return;
  }
  el.typeColorRows.className = "type-color-list";
  for (const item of types) {
    const row = document.createElement("div");
    row.className = "type-row";
    row.dataset.jobType = item.job_type;

    const name = document.createElement("div");
    name.className = "type-name";
    name.title = item.job_type;
    name.textContent = item.job_type;

    const comment = document.createElement("input");
    comment.className = "type-comment-input";
    comment.placeholder = "类型备注";
    comment.value = item.type_comment || "";

    const color = document.createElement("input");
    color.className = "type-color-code";
    color.value = item.color;

    const swatch = document.createElement("div");
    swatch.className = "type-swatch";
    swatch.style.background = item.color;
    color.addEventListener("input", () => {
      swatch.style.background = color.value;
    });

    const visible = document.createElement("label");
    visible.className = "type-visible";
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = item.visible !== 0;
    const visibleText = document.createElement("span");
    visibleText.textContent = "显示";
    visible.append(checkbox, visibleText);

    const count = document.createElement("div");
    count.className = "type-count";
    count.textContent = `${item.job_count} 个`;

    row.append(name, comment, color, swatch, visible, count);
    el.typeColorRows.appendChild(row);
  }
}

async function saveTypeColors() {
  if (!state.project) return;
  const colors = [...el.typeColorRows.querySelectorAll(".type-row")].map((row) => ({
    job_type: row.dataset.jobType,
    color: row.querySelector(".type-color-code").value.trim(),
    type_comment: row.querySelector(".type-comment-input").value.trim(),
    visible: row.querySelector(".type-visible input").checked,
  }));
  await api(`/api/projects/${state.project.id}/types`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ colors }),
  });
  await loadGraph();
  await loadTypeColors();
}

document.querySelectorAll(".tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((item) => item.classList.remove("active"));
    document.querySelectorAll(".page").forEach((page) => page.classList.remove("active"));
    tab.classList.add("active");
    document.getElementById(tab.dataset.page).classList.add("active");
    if (tab.dataset.page === "graphPage") setTimeout(fitGraph, 0);
  });
});

el.projectButton.addEventListener("click", () => el.projectMenu.classList.toggle("open"));
el.newProjectBtn.addEventListener("click", () => {
  el.projectMenu.classList.remove("open");
  openNewProjectModal();
});
el.cancelNewProjectBtn.addEventListener("click", closeNewProjectModal);
el.createProjectBtn.addEventListener("click", () => createProject().catch((err) => alert(err.message)));
el.newProjectName.addEventListener("keydown", (event) => {
  if (event.key === "Enter") createProject().catch((err) => alert(err.message));
});
document.addEventListener("mousedown", (event) => {
  if (!event.target.closest(".project-switch")) el.projectMenu.classList.remove("open");
  if (!el.searchCombo.contains(event.target) && !el.searchOptions.contains(event.target)) {
    renderSearchOptions(el.searchInput.value.trim(), false);
  }
});
window.addEventListener("resize", () => {
  if (el.searchOptions.classList.contains("open")) positionSearchOptions(true);
});
document.addEventListener("scroll", () => {
  if (el.searchOptions.classList.contains("open")) positionSearchOptions(true);
}, true);

el.fileInput.addEventListener("change", importSelectedFile);
el.downloadTemplateBtn.addEventListener("click", () => saveWithDialog(() => window.pywebview.api.save_template(), "/api/template/job-config.xlsx"));
el.managerExportExcelBtn.addEventListener("click", exportExcel);
el.managerExportSvgBtn.addEventListener("click", exportFullSvg);
el.renameProjectBtn.addEventListener("click", () => renameProject().catch((err) => alert(err.message)));
el.deleteProjectBtn.addEventListener("click", () => deleteProject().catch((err) => alert(err.message)));
el.saveTypeColorsBtn.addEventListener("click", () => saveTypeColors().catch((err) => alert(err.message)));
el.relayoutBtn.addEventListener("click", () => relayout().catch((err) => showImportError(err)));
el.fitBtn.addEventListener("click", fitGraph);
el.zoomInBtn.addEventListener("click", () => zoomBy(1.18));
el.zoomOutBtn.addEventListener("click", () => zoomBy(0.85));
el.layoutEditToggle.addEventListener("change", () => {
  state.layoutEditEnabled = el.layoutEditToggle.checked;
  if (!state.layoutEditEnabled) {
    endNodeDrag();
    endBoxSelect();
    state.selectedNodes.clear();
    renderSelectionState();
  }
  renderLayoutStatus();
});
el.directionLrBtn?.addEventListener("click", () => setGraphDirection("lr"));
el.directionTbBtn?.addEventListener("click", () => setGraphDirection("tb"));
el.edgeCurveBtn?.addEventListener("click", () => setEdgeStyle("curve"));
el.edgeLineBtn?.addEventListener("click", () => setEdgeStyle("line"));
el.hideRedundantBtn?.addEventListener("click", () => {
  state.showRedundantEdges = false;
  refreshGraphState();
});
el.showRedundantBtn?.addEventListener("click", () => {
  state.showRedundantEdges = true;
  refreshGraphState();
});
el.unmergeEquivalentBtn?.addEventListener("click", () => setMergeEquivalent(false));
el.mergeEquivalentBtn?.addEventListener("click", () => setMergeEquivalent(true));
el.saveLayoutBtn.addEventListener("click", () => saveLayoutChanges().catch((err) => alert(err.message)));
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
el.searchInput.addEventListener("input", () => renderSearchOptions(el.searchInput.value.trim(), true));
el.searchInput.addEventListener("focus", () => renderSearchOptions(el.searchInput.value.trim(), true));
el.searchToggleBtn.addEventListener("click", () => {
  renderSearchOptions(el.searchInput.value.trim(), !el.searchOptions.classList.contains("open"));
  el.searchInput.focus();
});

el.svg.addEventListener("mousedown", startPan);
window.addEventListener("mousemove", (event) => {
  moveNode(event);
  moveBoxSelect(event);
  movePan(event);
});
window.addEventListener("mouseup", () => {
  endNodeDrag();
  endBoxSelect();
  endPan();
});
el.svg.addEventListener("wheel", (event) => {
  event.preventDefault();
  state.suppressNextSvgClick = true;
  state.lastViewGestureAt = performance.now();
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
  const justViewed = performance.now() - state.lastViewGestureAt < 300;
  if (state.suppressNextSvgClick || justViewed) {
    state.suppressNextSvgClick = false;
    return;
  }
  if (state.layoutEditEnabled && state.selectedNodes.size) {
    state.selectedNodes.clear();
    renderSelectionState();
    renderLayoutStatus();
  }
  if (!state.selected) return;
  state.selected = "";
  renderGraph();
  renderDetail();
});

loadProjects().catch((err) => {
  el.statusText.textContent = err.message;
});
