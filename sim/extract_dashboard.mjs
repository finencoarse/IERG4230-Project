// Pull the <script> block out of both copies of the dashboard so node --check
// can syntax-check them.  The ESP serves its copy from PROGMEM in LadderWeb.cpp;
// the PC bridge keeps an (almost identical) copy in ladder_server.py.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, '..');
const outDir = path.join(here, 'out');
fs.mkdirSync(outDir, { recursive: true });

function grab(file, open, close, out) {
  const src = fs.readFileSync(file, 'utf8');
  const i = src.indexOf(open);
  if (i < 0) throw new Error('open marker not found in ' + file);
  const j = src.indexOf(close, i + open.length);
  if (j < 0) throw new Error('close marker not found in ' + file);
  const html = src.slice(i + open.length, j);
  const s = html.indexOf('<script>');
  const e = html.indexOf('</scr' + 'ipt>', s);
  if (s < 0 || e < 0) throw new Error('no <script> block in ' + file);
  const js = html.slice(s + '<script>'.length, e);
  fs.writeFileSync(path.join(outDir, out), js, 'utf8');
  console.log(out, js.length, 'bytes of JS from', path.basename(file));
}

grab(path.join(root, 'LadderWeb.cpp'), 'R"rawliteral(', ')rawliteral"', 'dashboard_esp.js');
grab(path.join(root, 'tools', 'pc_server', 'ladder_server.py'), 'DASHBOARD_HTML = r"""', '"""', 'dashboard_pc.js');
