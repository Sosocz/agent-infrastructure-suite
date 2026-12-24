"use client";

import Link from "next/link";

/** Console pages: keep a way back when one fails. */
export default function ConsoleError({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return <>
    <h1>This view could not be shown.</h1>
    <p className="alert" role="alert">The console could not prepare this page. The API may be unreachable or busy.</p>
    <p><button type="button" onClick={reset}>Try again</button> or open the <Link href="/app">overview</Link>.</p>
  </>;
}
