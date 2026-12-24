"use client";

import Link from "next/link";

/** Shown instead of a raw framework error when a page fails while rendering. */
export default function PageError({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return <div>
    <header className="page-head"><h1>This page could not be shown.</h1></header>
    <p className="alert" role="alert">Something failed while preparing it. Nothing you sent was lost on our side.</p>
    <p><button type="button" onClick={reset}>Try again</button> or go back to the <Link href="/">home page</Link>.</p>
  </div>;
}
