import { DocsNav } from "./nav.tsx";

const SECTIONS: [string, [string, string][]][] = [
  ["Get started", [["/docs", "Overview"], ["/docs/quickstart", "Quickstart"], ["/docs/accounts", "Accounts, keys & roles"]]],
  ["Interfaces", [["/docs/reference", "API reference"], ["/docs/sdks", "Python & TypeScript SDKs"], ["/docs/mcp", "MCP server"], ["/playground", "Playground"]]],
  ["Guarantees", [["/docs/certification", "Certification modes"], ["/docs/errors", "Errors & recovery"], ["/research", "Research matrix"]]],
  ["Operate", [["/docs/self-hosting", "Self-hosting"], ["/pricing", "Plans & quotas"], ["/status", "API status"], ["/security", "Security"]]],
];

export default function DocsLayout({ children }: { children: React.ReactNode }) {
  return <div className="docs">
    <DocsNav sections={SECTIONS} />
    <div className="docs-body">{children}</div>
  </div>;
}
