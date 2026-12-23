/** Copy used by the home page. */
export const MCP = `{
  "mcpServers": {
    "ais": {
      "command": "python",
      "args": ["-m", "ais_client.mcp"],
      "env": {
        "AIS_API_URL": "https://api.example.com",
        "AIS_API_KEY": "<agent key>"
      }
    }
  }
}`;

export const FAQ: [string, string][] = [
  ["What does AIS actually verify?",
    "It checks evidence against criteria fixed before the work: which items an independent observer proved, whether a contract's coverage, cost and deadline were met, and whether a signed decision replays to the same result. It does not judge quality beyond the criteria you declare."],
  ["Why separate keys for the agent, the observer and the manager?",
    "The agent that produces work should not also produce the proof. Verify and Audit refuse an observer key created by the same member as the manager key. Each key sees only the tools of its role and products, and the API checks every call again."],
  ["Do I need MCP?",
    "No. Every product is a REST API with Python and TypeScript SDKs. The MCP server is a thin stdio layer over the same API for agents that speak MCP."],
  ["What happens when a call times out?",
    "Operations are idempotent under their request identity. Retry with the same request_id and the same input: you get the committed result instead of a second effect. A new request_id is a new operation."],
  ["Can I run it myself?",
    "Yes. The server is a FastAPI application on PostgreSQL 17. The self-hosting guide covers migrations, signing keys and the local payment simulator used for tests."],
  ["Is pricing final?",
    "No. Plans and quotas come from the live API configuration. Prices are not set yet and the site says so instead of showing a number. Test billing uses a local simulator only."],
];

