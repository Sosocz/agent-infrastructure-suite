import Link from "next/link";

export default function NotFound() {
  return <div>
    <header className="page-head"><h1>Page not found.</h1></header>
    <p>No page lives at this address. Try the <Link href="/">home page</Link>, the <Link href="/docs">documentation</Link> or the <Link href="/lab">laboratory</Link>.</p>
  </div>;
}
