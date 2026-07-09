const fs = require("fs");
const path = require("path");
const ELK = require(path.join(__dirname, "..", "vendor", "elk.bundled.js"));

async function main() {
  const input = fs.readFileSync(0, "utf8");
  const payload = JSON.parse(input || "{}");
  const elk = new ELK();
  const direction = payload.direction === "DOWN" ? "DOWN" : "RIGHT";
  const components = [];
  for (const component of payload.components || []) {
    const graph = {
      id: `component-${component.rank}`,
      layoutOptions: {
        "elk.algorithm": "layered",
        "elk.direction": direction,
        "elk.edgeRouting": "ORTHOGONAL",
        "elk.spacing.nodeNode": "25",
        "elk.layered.spacing.nodeNodeBetweenLayers": "120",
        "elk.layered.crossingMinimization.strategy": "LAYER_SWEEP",
        "elk.layered.nodePlacement.strategy": "BRANDES_KOEPF",
        "elk.layered.considerModelOrder.strategy": "NODES_AND_EDGES",
      },
      children: (component.nodes || []).map((node) => ({
        id: String(node.id),
        width: Number(node.width || 230),
        height: Number(node.height || 96),
      })),
      edges: (component.edges || []).map((edge, index) => ({
        id: `e${index}`,
        sources: [String(edge.source)],
        targets: [String(edge.target)],
      })),
    };

    const result = await elk.layout(graph);
    const positions = {};
    for (const node of result.children || []) {
      positions[node.id] = {
        x: Number(node.x || 0),
        y: Number(node.y || 0),
      };
    }
    components.push({
      rank: component.rank,
      width: Number(result.width || 0),
      height: Number(result.height || 0),
      positions,
    });
  }
  process.stdout.write(JSON.stringify({ components }));
}

main().catch((error) => {
  process.stderr.write(error && error.stack ? error.stack : String(error));
  process.exit(1);
});
