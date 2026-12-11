#!/usr/bin/env node
// aas-interop CLI: what AAS tools accept, reject or silently lose when a client's AAS files pass through them, and
// what the client's own tool does to files from others; rendered as a client report through service-report.
//
//   node scripts/interop.mjs [<client file or folder> ...] --client "<name>" [--out <dir>]
//        [--client-tool <key> "<name>" <version> "<adapter command>"] [--annotations <root-causes.json>]
//        [--no-pack] [--tools key1,key2] [--config <service-report config.json> | --rate 110 --currency EUR]
//        [--date YYYY-MM-DD] [--engagement-id ID] [--auditor NAME] [--no-pdf] [--channel chrome] [--hide-effort]
//
// Writes <out>/results.json, matrix.json, findings.json, report.html, report.pdf, summary.html, summary.pdf (plain-language summary), shots/ and runs/ (every tool's
// output). The output folder must be outside the skills repository; default ~/AAS-Audits/<client>/<date>-interop.
// Python engine: $AAS_INTEROP_PYTHON, else aas-audit's .venv (aas-core3.0/3.1, aas-test-engines); BaSyx runs in this
// skill's own venvs (.venv, .venv-basyx1). PDF: service-report/scripts/pdf.mjs, inside $AAS_INTEROP_BROWSER_WRAPPER
// (e.g. "with_slot.sh 3 aas-interop 5") when the machine has a browser slot lock; always headless.
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, writeFileSync, realpathSync } from "node:fs";
import { dirname, join, resolve, sep } from "node:path";
import { homedir } from "node:os";
import { fileURLToPath } from "node:url";

const SKILL = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const SKILLS = resolve(SKILL, "..");
const REPO = resolve(SKILLS, "..");
const SR = join(SKILLS, "service-report", "scripts");
const AUDIT = join(SKILLS, "aas-audit");

const FLAGS = new Set(["no-pdf", "no-pack", "help", "hide-effort"]);
function parse(argv) {
  const out = { _: [] };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (!a.startsWith("--")) { out._.push(a); continue; }
    const k = a.slice(2);
    if (FLAGS.has(k)) out[k] = true;
    else if (k === "client-tool") { out[k] = argv.slice(i + 1, i + 5); i += 4; }
    else out[k] = argv[++i];
  }
  return out;
}
const args = parse(process.argv.slice(2));
if (args.help || !args.client) {
  console.error('usage: node scripts/interop.mjs [<file-or-folder> ...] --client "<name>" [--out <dir>] [--client-tool <key> "<name>" <version> "<cmd>"] [--annotations f.json] [--no-pack] [--config c.json | --rate N --currency EUR] [--no-pdf] [--channel chrome] [--hide-effort]');
  process.exit(2);
}
const today = args.date || new Date().toISOString().slice(0, 10);
const slug = args.client.replace(/[^A-Za-z0-9]+/g, "-").replace(/^-|-$/g, "").toLowerCase() || "client";
const out = resolve(args.out || join(homedir(), "AAS-Audits", slug, `${today}-interop`));
const real = (p) => { try { return realpathSync(p); } catch { return p; } };
if ((real(out) + sep).startsWith(real(REPO) + sep)) {
  console.error(`refusing to write client output inside the skills repository (${REPO}); choose --out outside it`);
  process.exit(2);
}
mkdirSync(out, { recursive: true });
const run = (cmd, argv, opts = {}) => {
  const r = spawnSync(cmd, argv, { stdio: "inherit", ...opts });
  if (r.error) { console.error(`${cmd}: ${r.error.message}`); process.exit(1); }
  return r.status ?? 1;
};
const venv = join(AUDIT, ".venv", "bin", "python");
const py = process.env.AAS_INTEROP_PYTHON || (existsSync(venv) ? venv : "python3");
const env = { ...process.env, PYTHONPATH: [join(SKILL, "scripts"), process.env.PYTHONPATH].filter(Boolean).join(":") };

// 1. engine
const eng = ["-m", "aasinterop.run", "--out-dir", out, ...args._.flatMap((p) => ["--input", resolve(p)])];
if (!args["no-pack"]) eng.push("--pack");
if (args["client-tool"]) eng.push("--client-tool", ...args["client-tool"]);
if (args.tools) eng.push("--tools", args.tools);
console.log(`[1/5] engine (${py})`);
if (run(py, eng, { cwd: join(SKILL, "scripts"), env }) !== 0) process.exit(1);

// 2. findings
console.log("[2/5] findings");
const findings = join(out, "findings.json");
const em = ["-m", "aasinterop.emit", "--results", join(out, "results.json"), "--matrix", join(out, "matrix.json"), "--client", args.client, "--out", findings, "--date", today];
if (args.annotations) em.push("--annotations", resolve(args.annotations));
for (const k of ["engagement-id", "auditor"]) if (args[k]) em.push(`--${k}`, args[k]);
if (run(py, em, { cwd: join(SKILL, "scripts"), env }) !== 0) process.exit(1);

// 3. validate
console.log("[3/5] service-report validate");
if (run(process.execPath, [join(SR, "validate.mjs"), findings]) !== 0) { console.error("findings rejected by service-report; nothing rendered"); process.exit(1); }

// 4. render
const config = args.config ? resolve(args.config) : join(out, "config.json");
if (!args.config) writeFileSync(config, JSON.stringify({ rate_per_hour: Number(args.rate || 110), currency: args.currency || "EUR", locale: "en-GB", brand_name: "", logo_path: "", report_title: "AAS interoperability report", cost_rounding: 10 }, null, 2));
const html = join(out, "report.html");
console.log("[4/5] service-report render");
const rArgs = [join(SR, "render.mjs"), "--findings", findings, "--config", config, "--out", html];
if (existsSync(join(out, "matrix.json"))) rArgs.push("--matrix", join(out, "matrix.json"));
if (args["hide-effort"]) rArgs.push("--hide-effort");
if (run(process.execPath, rArgs) !== 0) process.exit(1);
const summary = join(out, "summary.html");
if (run(process.execPath, [join(SR, "render-summary.mjs"), "--findings", findings, "--config", config, "--out", summary, ...(args["hide-effort"] ? ["--hide-effort"] : [])]) !== 0) process.exit(1);

// 5. pdf
if (args["no-pdf"]) { console.log(`done (no PDF): ${out}`); process.exit(0); }
console.log("[5/5] service-report pdf");
const pdfArgs = [join(SR, "pdf.mjs"), "--html", html, "--out", join(out, "report.pdf"), "--shots", join(out, "shots"), "--widths", "1280,390"];
if (args.channel) pdfArgs.push("--channel", args.channel);
const penv = { ...process.env };
const mcpPw = join(homedir(), ".claude", "mcp", "playwright-mcp", "current", "node_modules", "playwright");
if (!penv.PLAYWRIGHT_PATH && existsSync(mcpPw)) penv.PLAYWRIGHT_PATH = mcpPw;
const wrapper = (process.env.AAS_INTEROP_BROWSER_WRAPPER || "").trim();
const pdf = (a) => (wrapper
  ? run(wrapper.split(/\s+/)[0], [...wrapper.split(/\s+/).slice(1), process.execPath, ...a], { env: penv })
  : run(process.execPath, a, { env: penv }));
let status = pdf(pdfArgs);
if (status !== 0) process.exit(status);
status = pdf([join(SR, "pdf.mjs"), "--html", summary, "--out", join(out, "summary.pdf"), ...(args.channel ? ["--channel", args.channel] : [])]);
if (status !== 0) process.exit(status);
console.log(`done: ${out}`);
