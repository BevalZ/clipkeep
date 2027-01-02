// Run after npm --prefix ui ci. No application, database or network access.
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import ts from "../ui/node_modules/typescript/lib/typescript.js";

process.chdir(fileURLToPath(new URL("../", import.meta.url)));
const read = path => readFileSync(path, "utf8");
const android = "android/app/src/main/java/com/clipkeep/android/";
const sources = {
  api: read("ui/src/api.ts"), native: read("native/src/lib.rs"), db: read("native/src/db.rs"),
  store: read(android + "ClipStore.java"), activity: read(android + "MainActivity.java"),
  mcp: read("native/src/mcp.rs"), history: read("native/src/mcp_history.rs"),
  session: read("native/src/mcp_session.rs"),
};
const words = s => s.split(/\s+/).filter(Boolean);
const sorted = values => [...new Set(values)].sort();
function requireThat(condition, message) {
  if (!condition) throw new Error(message);
}
function block(src, pattern) {
  const match = src.match(pattern);
  requireThat(match, "Source changed, review extractor for " + pattern);
  return match[1];
}

function scan({api, native, db, store, activity, mcp, history, session}) {
  const signatures = {}, records = {};
  const source = ts.createSourceFile("api.ts", api, ts.ScriptTarget.Latest, true);
  requireThat(!source.parseDiagnostics.length, "Cannot parse api.ts");
  const compact = node => node.getText(source).replace(/\s+/g, " ");
  function visit(node, owner) {
    if (ts.isFunctionDeclaration(node) || ts.isPropertyAssignment(node)) owner = node.name?.text;
    if (ts.isCallExpression(node) && node.expression.getText(source) === "invoke") {
      const [command, args] = node.arguments;
      requireThat(owner && ts.isStringLiteral(command) && (!args || ts.isObjectLiteralExpression(args)),
        "Classify dynamic invoke: " + compact(node));
      const params = args?.properties.map(p => {
        requireThat(p.name?.text, "Review spread/computed argument in " + owner);
        return p.name.text;
      }) ?? [];
      const key = "api." + owner;
      requireThat(!signatures[key], "Multiple calls in " + owner);
      signatures[key] = command.text + "(" + params.join(",") + ") -> " + compact(node.typeArguments[0]);
    }
    if ((ts.isInterfaceDeclaration(node) || ts.isTypeAliasDeclaration(node)) &&
        node.modifiers?.some(m => m.kind === ts.SyntaxKind.ExportKeyword)) {
      const fields = [];
      function descend(child, prefix) {
        if (ts.isPropertySignature(child)) {
          prefix += child.name.getText(source);
          fields.push(prefix);
          prefix += ".";
        }
        ts.forEachChild(child, next => descend(next, prefix));
      }
      descend(node, "");
      if (fields.length) records[node.name.text] = sorted(fields).join(" ");
      if (ts.isTypeAliasDeclaration(node)) signatures["type." + node.name.text] = compact(node.type);
    }
    ts.forEachChild(node, next => visit(next, owner));
  }
  visit(source);
  const apiObject = source.statements.filter(ts.isVariableStatement)
    .flatMap(s => [...s.declarationList.declarations]).find(d => d.name.getText(source) === "api").initializer;
  for (const prop of apiObject.properties) {
    requireThat(signatures["api." + prop.name?.text], "Unclassified API member: " + compact(prop));
  }
  const commands = block(native, /tauri::generate_handler!\[([\s\S]*?)\n\s*\]\)/)
    .replace(/\/\/[^\n]*|#\[.*?\]/g, "").split(",").map(v => v.trim().split("::").pop()).filter(Boolean);
  for (const command of commands) {
    const file = command === "arm_paste_combo" ? read("native/src/paste_combo.rs") : native;
    const params = block(file, new RegExp("\\bfn\\s+" + command + "\\s*\\(([^)]*)\\)"));
    signatures["native." + command] = [...params.matchAll(/\b(\w+)\s*:\s*(?!:)/g)]
      .map(m => m[1]).join(" ");
  }
  for (const name of ["RawClip", "ClipMeta"]) {
    records[name] = [...block(db, new RegExp("pub struct " + name + " \\{([^}]+)"))
      .matchAll(/pub (\w+):/g)].map(m => m[1]).join(" ");
  }
  for (const [scope, java] of Object.entries({store, activity})) {
    // Include private UI actions and helper methods. Review each new helper explicitly.
    for (const m of java.matchAll(/^    (?:@Override\s+)?(?:(?:public|protected|private|final|synchronized|static|<T>)\s+)*([\w.<>\[\]]+)\s+(\w+)\s*\(([^)]*)\)\s*(?:throws [^{]+)?\{/gm)) {
      const key = scope + "." + m[2];
      const args = m[3].replace(/\s+/g, " ").trim();
      signatures[key] = (signatures[key] ? signatures[key] + " | " : "") + "(" + args + ") -> " + m[1];
    }
    for (const m of java.matchAll(/static final class (\w+)[^{]*\{([\s\S]*?)\n    \}/g)) {
      const fields = [...m[2].matchAll(/^        final [\w.<>]+ ([\w, ]+);/gm)].flatMap(f => f[1].split(/,\s*/));
      if (fields.length) records["Android." + m[1]] = fields.join(" ");
    }
  }
  records["Android.preferences"] = sorted([...activity.matchAll(/preferences\(\)(?:\.edit\(\))?\.(?:getBoolean|getString|putString|remove)\("([a-z_]+)"/g)]
    .map(m => m[1])).join(" ");
  records["Android.state"] = sorted([...activity.matchAll(/state\.put\w+\("([a-z_]+)"/g)].map(m => m[1])).join(" ");
  records["Android.clips"] = block(store, /CREATE TABLE clips \(([^)]+)\)/).split(", ")
    .map(column => words(column)[0]).concat([...store.matchAll(/ALTER TABLE clips ADD COLUMN (\w+)/g)]
      .map(m => m[1]).filter(name => name !== "kind")).join(" ");
  signatures["store.filters"] = [...store.matchAll(/case "(\/\w+)"/g)].map(m => m[1]).join(" ");
  const tools = block(mcp, /pub fn advertised_tools\(\)[^{]+\{\s*serde_json::json!\(([\s\S]*?)\)\s*\}/);
  const registry = JSON.parse(tools.replace(/\bMAX_PAGE\b/g, block(mcp, /const MAX_PAGE: usize = (\d+);/)));
  for (const tool of registry.tools) {
    const key = "tool." + tool.name;
    requireThat(!signatures[key], "Duplicate MCP tool " + key);
    signatures[key] = Object.keys(tool.inputSchema.properties).sort().join(" ");
  }
  const init = block(session, /serde_json::json!\(\{\s*("protocolVersion":[\s\S]*?)\n\s*\}\),/);
  records.Protocol = [...init.matchAll(/^\s*"(\w+)":/gm)].map(m => m[1]).concat(Object.keys(registry)).join(" ");
  records.DesktopPrompt = [...block(mcp, /pub struct Prompt \{([^}]+)/).matchAll(/pub (\w+):/g)]
    .map(m => m[1].replace(/_(\w)/g, (_, c) => c.toUpperCase())).join(" ");
  records.SelectedText = [...block(history, /items\.push\(serde_json::json!\(\{([^}]+)\}/)
    .matchAll(/"(\w+)"\s*:/g)].map(m => m[1]).join(" ");
  const output = block(mcp, /tool\["outputSchema"\] = serde_json::json!\(([\s\S]*?)\);/);
  const schema = JSON.parse(output.replace(/\bMAX_PAGE\b/g, block(mcp, /const MAX_PAGE: usize = (\d+);/)));
  const item = schema.properties.items.items;
  signatures["tool.history_read_selected.output"] = sorted(Object.keys(item.properties)).join(" ");
  requireThat(sorted(item.required).join(" ") === signatures["tool.history_read_selected.output"] &&
    item.additionalProperties === false && schema.additionalProperties === false, "Review MCP output schema");
  signatures["mcp.methods"] = [...block(mcp, /pub enum RpcMethod \{([^}]+)/)
    .matchAll(/^\s*(\w+)/gm)].map(m => m[1]).join(" ");
  return {signatures, records};
}

function compare(expected, actual, errors) {
  for (const category of ["signatures", "records"]) {
    for (const key of sorted([...Object.keys(expected[category]), ...Object.keys(actual[category])])) {
      const old = expected[category][key], now = actual[category][key];
      if (old !== now) errors.push(`${key}: ${old ?? "unclassified"} => ${now ?? "removed"}`);
    }
  }
}

const observed = scan(sources);
if (process.argv.includes("--self-test")) {
  // Mutate only in memory. The checker must report the exact new entry or field.
  for (const [file, before, after, needle] of [
    ["api", "interface Clip {", "interface Clip { unexpected?: number;", "unexpected"],
    ["api", "const api = {", 'const api = { probe: () => invoke<void>("probe"),', "api.probe"],
    ["native", "generate_handler![", "generate_handler![ probe,", "native.probe"],
    ["store", "final long id, updated", "final long unexpected, id, updated", "unexpected"],
    ["store", "synchronized long save(", "synchronized void probe() {}\n    synchronized long save(", "store.probe"],
    ["activity", "private void reload()", "private void probe() {}\n    private void reload()", "activity.probe"],
    ["mcp", '"tools": [', '"tools": [{"name":"probe","inputSchema":{"properties":{}}},', "tool.probe"],
    ["history", '"itemRef":', '"unexpected": 0, "itemRef":', "unexpected"],
    ["session", '"serverInfo":', '"unexpected": 0,\n"serverInfo":', "unexpected"],
  ]) {
    const changed = sources[file].replace(before, after) + (file === "native" ? "\nfn probe() {}" : "");
    const drift = [];
    compare(observed, scan({...sources, [file]: changed}), drift);
    requireThat(drift.some(d => d.includes(needle)), "Missed change: " + file + " " + needle);
  }
}
if (process.argv.includes("--observed")) {
  console.log(JSON.stringify(observed, null, 2));
  process.exit(0);
}

const catalog = JSON.parse(read("ai-coverage.json"));
const errors = [];
if (observed.signatures["tool.history_read_selected.output"] !== sorted(words(observed.records.SelectedText)).join(" ")) {
  errors.push("SelectedText differs from the advertised MCP output");
}
compare(catalog, observed, errors);
const {signatures, records, protectedFields, tests, platforms, status} = catalog;
const operations = [], fields = new Map(), classified = new Set();
for (const [operation, spec] of Object.entries(catalog.operations)) {
  const policy = {
    status: spec.status, platforms: platforms[spec.platforms], permission: spec.permission,
    limits: spec.limits, failureCodes: spec.failureCodes, tests: spec.tests.map(id => tests[id]),
  };
  requireThat(status[spec.status] && policy.platforms?.length && spec.permission && spec.limits &&
    Array.isArray(spec.failureCodes) && spec.tests.length && policy.tests.every(t => t && existsSync(t)) &&
    spec.fields.length, "Incomplete classification: " + operation);
  if (!["forbidden", "missing"].includes(spec.status)) {
    requireThat(spec.entries.length, "Missing source: " + operation);
  }
  const entries = {};
  for (const name of spec.entries) {
    requireThat(Object.hasOwn(signatures, name), "Unknown source: " + name);
    entries[name] = signatures[name];
    if (name.startsWith("api.") && !entries[name].startsWith("plugin:")) {
      const native = "native." + entries[name].split("(")[0];
      requireThat(Object.hasOwn(signatures, native), "Unregistered invoke: " + native);
      entries[native] = signatures[native];
    }
  }
  for (const name of Object.keys(entries)) classified.add(name);
  const paths = spec.fields.flatMap(name => Object.hasOwn(records, name)
    ? words(records[name]).map(f => name + "." + f) : [name]);
  operations.push({operation, ...policy, entries, fields: paths});
  // Count each declared data path once. Unregistered proposals only describe proposed parameters.
  if (!spec.entries.length) continue;
  for (const path of paths) {
    if (!fields.has(path)) {
      fields.set(path, {path, status: protectedFields.includes(path) ? "forbidden" : spec.status,
        platforms: [], operations: []});
    }
    const field = fields.get(path);
    requireThat(field.status === spec.status || (field.status === "forbidden" && spec.status === "ui"),
      "Inconsistent access: " + path);
    field.operations.push(operation);
    field.platforms = sorted([...field.platforms, ...policy.platforms]);
  }
}
for (const key of Object.keys(signatures)) {
  if (!classified.has(key)) errors.push("Unclassified entry: " + key);
}
const declared = new Set(Object.entries(records).flatMap(([name, props]) =>
  words(props).map(prop => name + "." + prop)));
for (const field of declared) if (!fields.has(field)) errors.push("Unclassified field: " + field);
for (const [path, scope] of Object.entries(catalog.fieldPlatforms)) {
  requireThat(fields.has(path) && platforms[scope]?.every(p => fields.get(path).platforms.includes(p)),
    "Invalid platform override: " + path);
  fields.get(path).platforms = platforms[scope];
}
for (const path of [...fields.keys(), ...protectedFields]) {
  if (!declared.has(path)) errors.push("Unknown field: " + path);
}
if (errors.length) {
  console.error("AI coverage drift. Review ai-coverage.json before adding or changing capabilities.");
  for (const error of errors) console.error(" - " + error);
  process.exit(1);
}

function counts(rows) {
  const totals = Object.fromEntries(Object.keys(status).map(key => [key, 0]));
  for (const row of rows) totals[row.status]++;
  return {total: rows.length, ...totals};
}
const summary = {operations: counts(operations), fields: counts([...fields.values()])};
if (process.argv.includes("--json")) {
  console.log(JSON.stringify({summary, operations, fields: [...fields.values()]}, null, 2));
} else {
  console.log("AI coverage", summary);
}
