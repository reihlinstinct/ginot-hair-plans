# Publication fetch failures (#661)

The active-publication watcher makes one request. HTTP 500 means the remote
server returned an error, not that the tunnel failed or that the error is
known to be transient. The command exits 1 with a short status-only diagnostic.
Transport failures also exit 1. Neither path retries or writes the output.
The workflow therefore never diffs or stages a failed response as a baseline.

Challenge/denial/redirect handling stays a hard stop with exit 75 and no retry.
That code is deliberately distinct from argparse's usage-error exit 2, so a
malformed invocation can never be recorded as a municipal block.
A challenge is recorded as a blocked run rather than a failed one (owner
decision, 2026-12-27): the fetch step is tolerated, a following step proves the
exit code was 75, the challenge stop (403/429/503, an unfollowed redirect, or
a challenge-shaped body), and still fails the job for any other code,
and the coverage summary keeps reporting STALE with the last validated fetch.
Nothing is retried, dispatched, or written to the baseline on a blocked run.
Do not rerun a collector as a diagnostic workaround. Review the recorded run
and preserve the last successful data; live recovery remains unverified until
an already-authorized run succeeds. Tunnel cleanup runs on failure as before.

Known challenge and redirect statuses are classified before reading an error
body (#663). An unreadable body cannot downgrade their hard stop. Other error
statuses still use body-based challenge detection. Malformed or truncated HTTP
responses (#664) exit 1 with a fixed diagnostic, without response reason/body.
