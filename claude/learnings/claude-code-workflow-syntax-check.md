# Syntax-checking a Workflow script without running it

Check an edited Workflow script's syntax before the next real run, because a parse error only shows up when a
review or other workflow is launched, and then the run is lost. `node --check` cannot do it: a workflow script
opens with `export const meta = {...}` and ends with a top-level `return`, which the runner allows and Node rejects
(`SyntaxError: Illegal return statement`, measured on Node 24 in December 2026).

Strip the `export` keywords and compile the body as an async function, the shape the runner gives it, without
calling it:

```bash
node - path/to/workflow.js <<'EOF'
const fs = require('fs'); const vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8').replace(/^export\s+/gm, '');
try { new vm.Script('(async function(){\n' + src + '\n})'); console.log('SYNTAX OK'); }
catch (e) { console.log('SYNTAX ERROR', e.message); process.exit(1); }
EOF
```

This proves the script parses, and nothing more. The runner's globals (`agent`, `parallel`, `args` and the rest)
are never resolved, so a misspelt helper or a wrong field name passes.
