import type { Metadata } from "next";
import Link from "next/link";

import { CodeTabs } from "../../code.tsx";

export const metadata: Metadata = { title: "MCP server" };

const CONFIG = `{
  "mcpServers": {
    "ais-checker": {
      "command": "python",
      "args": ["-m", "ais_client.mcp"],
      "env": {"AIS_API_URL": "https://api.example.com", "AIS_API_KEY": "<observer key>"}
    }
  }
}`;
const UV = `uv sync --locked --only-group client
$env:PYTHONPATH = (Resolve-Path sdk/python).Path
$env:AIS_API_URL = "http://127.0.0.1:8000"
$env:AIS_API_KEY = Read-Host "Scoped API key" -MaskInput
uv run --no-sync python -m ais_client.mcp`;

export default function MCP() {
  return <article className="doc">
    <p className="eyebrow">Interfaces</p><h1>Connect AIS to your agent</h1>
    <p className="lead">The Python SDK ships an MCP server over stdio (JSON-RPC 2.0; protocol versions 2025-11-25, 2025-06-18, 2025-03-26, 2024-11-05). It needs the API address and one key per process.</p>
    <CodeTabs snippets={[{ label: "mcp.json", code: CONFIG }, { label: "From source (uv)", code: UV }]} />
    <p>Install the SDK first with <code>pip install ./sdk/python</code>; it also provides the <code>ais-mcp</code> command. The file location depends on the client; the command and the two variables do not. Pass the key through the client's secret configuration.</p>
    <h2>Tools follow the key</h2>
    <p><code>tools/list</code> returns only what the key may call: an observer key for Verify sees one tool, <code>ais_verify_observe</code>. The API checks every call again, so a hidden tool called anyway is refused. Read-only tools are annotated as such.</p>
    <h2>One identity per process</h2>
    <ul className="plain">
      <li><b>Producer</b> — an agent key for the work it records.</li>
      <li><b>Observer</b> — an observer key held by the independent checking process, created by another member.</li>
      <li><b>Manager</b> — a manager key for preparing criteria and finalizing decisions.</li>
    </ul>
    <div className="callout">The server exits with code 2 if <code>AIS_API_URL</code> or <code>AIS_API_KEY</code> is missing. Remote MCP and OAuth have separate deployment requirements.</div>
    <h2>Check the connection</h2>
    <ol className="steps"><li>Start the server with <code>python -m ais_client.mcp</code>.</li>
      <li>Let the client initialize and call <code>tools/list</code>.</li>
      <li>Run a permitted tool and keep its request identifier for recovery.</li></ol>
    <p><Link href="/app/keys">Create scoped keys</Link> · <Link href="/docs/reference">API operations</Link></p>
  </article>;
}
