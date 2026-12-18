# Publishing to the Omarchy plugin marketplace

Written 2026-09-04. Status 2026-12-18: **listed and verified as
`costafot.omarchy-markets`** at
https://plugins.omarchy.org/plugin.html?id=costafot.omarchy-markets
(`omarchyplugins.com` redirects there), from #18889 at `e99ace8`
(v2.0.1). `costafot.markets` is delisted and its ID retired; the old
listing ran from 2026-09-04 (#4546) to the December sweep, last pinned
at `b0b9dfc` = v1.1.0 (#6678). This mirrors what was
done for `costafot.clippy`, `costafot.autoduck` and `costafot.yeet`;
Clippy's `~/Work/omarchy-inappropriate-clippy/PUBLISHING.md` has the long
version.

## The delisting (December 2026)

The marketplace's "QA & Lifecycle Policy" (its README) delisted about
2,000 plugins on 14–16 December 2026. Markets fell under stage 3: a
confirmed Omarchy 4.5 / 4.6+ compatibility error (`needs-fixes`) and no
upstream commit for 90 days (the last push was 2026-09-15). The error was
`qt612-unqualified-color`, a bare `Color.*` in all four QML files. Nobody
filed an issue or sent a notice; the ID went into `registry.json`'s
`retiredPluginIds` and the repo left `sources`.

**Delisted IDs are retired for good.** A fixed plugin comes back only as
a fresh "Submit a plugin" issue under a new ID. The same repository URL is
fine: the intake rejects a repository that is *listed*, and this one no
longer is. 2.0.0 is that fix: `Commons.Color.*`, the new ID everywhere,
and a state-dir copy so existing users keep their data (see the
CHANGELOG).

Two things follow for the future. Stage 3 needs *both* the compat error
and 90 quiet days, so a release that leaves the catalog's compat check
red can sit at most three months. And the compat check runs on every new
HEAD of `main`, so `catalog.json`'s entry for the plugin is where a new
red check would show first.

## The flow (https://plugins.omarchy.org/publish.html)

Marketplace repo: https://github.com/omacom/omarchy-plugin-marketplace
(docs there: `SUBMISSION.md`, `SECURITY.md`, `VERIFICATION.md`).

1. Repo prep: root `manifest.json`, README with install **and remove**
   commands, `LICENSE`, root `preview.png` (16:9; the marketplace makes the
   card and detail images from it). Public repo, pushed, a GitHub release
   per version (the listing links `releases/latest`).
2. `omarchy plugin validate ~/Work/omarchy-markets` on the real checkout,
   not the symlink in `~/.config/omarchy/plugins`.
3. First submission: the "Submit a plugin" issue form, title
   `[Plugin]: <name>`. Later releases: the "Verify plugin" form
   (`issues/new?template=verify-plugin.yml`, action "Verify and publish a
   newer upstream commit") with the full 40-character target SHA.
4. Two bots comment on the issue: "Marketplace validation" (structure and
   Quattro compatibility at the exact commit) and "Automated security
   baseline" (`passed`, `review-required` or `needs-fixes`). Editing the
   issue body re-runs them; a comment or a push triggers nothing.
5. A maintainer reviews by hand and labels `approved-and-verified`. The
   publication bot runs separately, in batches: it labels `listed`,
   comments the URL and closes the issue.

## The branch rule

**`main` is the marketplace.** The listing pins a commit, but the badge
follows HEAD of the default branch: the catalog re-validates every new HEAD
on its own, and any HEAD newer than the verified commit shows as
"Update unverified" until the next Verify issue is approved, docs-only
commits included. While a Verify issue is open, a push breaks the approval
outright (`update-upstream-changed`: HEAD must still be the target commit).

So `main` sits on the last release tag and moves only at release time.
Everything between releases is committed on `next`, which can be pushed
freely. A release is one sitting: merge `next` into `main`, bump
`manifest.json` and the CHANGELOG, tag, push `main`, `gh release create`,
then file the Verify issue at that HEAD and record its number below. If a
fix lands while the Verify issue is still unreviewed, edit its Target
commit rather than pushing after approval.

## What the maintainer reads

The 1.0.1 review (HANCORE-linux, 2026-09-04) checked, the 1.1.0 one (the
same maintainer, 2026-09-13) checked again, and the next one will too:
the helper is started as `/bin/sh` + `/usr/bin/python3` with positional
arguments, never a PATH-resolved interpreter or shell interpolation;
`http.py` refuses redirects, caps bodies, bounds sockets, total time and
retries, honours `Retry-After` and redacts key parameters from debug
output; provider URLs are fixed HTTPS with encoded components; keys
travel in headers, never argv or URLs; every QML `Text` is
`Text.PlainText`. The one remark, on 1.0.1, was the missing whole-process
deadline around the helper (a hardening concern, not a blocker); v1.1.0
ships it (the helper's alarm plus the store's SIGTERM/SIGKILL) and the
1.1.0 review came back with nothing at all. Disclose network use in the
maintainer notes rather than let the baseline find it: Yahoo
(unofficial), CoinGecko, Frankfurter, all keyless, and the Settings
page's writes to the plugin's own shell.json entry.

## Submission log

- 2026-09-03: #4546 filed at v1.0.0 (`2cd78ca`), category Widgets, tags
  bar + quickshell, suggested "finance". Validation ✅, baseline ✅. The
  same night the maintainer blocked #4216 (another finance widget) on
  `/usr/bin/env python3`, so v1.0.1 (`5f0a69a`) switched the helper launch
  and shebang to `/usr/bin/python3`; the issue body was edited to the new
  SHA, both bots green again at that commit.
- 2026-09-04 18:48 UTC: `approved-and-verified` at `5f0a69a`, clean
  review, the deadline remark above. 20:22 UTC: published by the bot,
  `listed`, closed. The catalog entry carries
  `verificationCoverage: snapshot-verified` at that commit.
- 2026-09-13 12:57 UTC: #6678 filed at v1.1.0 (`b0b9dfc`), the "Verify and
  publish a newer upstream commit" action on an existing listing. Both bots
  green within a minute, the baseline at version 3. 21:43 UTC:
  `approved-and-verified` by HANCORE-linux, no remarks. 21:54 UTC:
  published and closed by the bot. The update flow adds no `listed` label,
  unlike the first submission: the labels are `plugin-update`, `validated`
  and `approved-and-verified`.
- 2026-09-15: the catalog entry reads `version 1.1.0`,
  `verificationCommit b0b9dfc…`, `verificationCoverage snapshot-verified`,
  and `upstreamObservedCommit` is the same commit, so the listing carries
  no "Update unverified" badge. `addedAt` and `listedAt` stay on the
  original 2026-09-04 listing. Reading that without the page:

  ```sh
  curl -s https://plugins.omarchy.org/catalog.json \
    | jq '[.. | objects | select(.id? == "costafot.markets")] | .[0]'
  ```
- 2026-12-14 to 16: delisted in the QA sweep, ID retired (above).
- 2026-12-18: 2.0.0 on `next`: `Commons.Color.*`, ID
  `costafot.omarchy-markets`, state copied from the old dir on first run.
  The marketplace's compat regex, reimplemented in
  `tests/test_manifest.py`, flagged all four QML files before and none
  after; `omarchy plugin validate` passes. The catalog had no other
  `costafot.omarchy-markets`; `io.github.tcballard.omarchy-markets` is
  someone else's plugin, namespaced apart. Released: `main`
  fast-forwarded to `0d0c775b79fe92f643501453edd2dfdac74d89b4`, tag
  `v2.0.0`, GitHub release with the CHANGELOG section.
- 2026-12-18 19:24 UTC: **#18889 filed**, "[Plugin]: Markets" through
  `gh issue create` with the Submit form's rendered markdown (a fresh
  submission, not Verify: the new ID has no listing to update). Widgets;
  tags Bar, Finance, Quickshell (Finance is a choice now, it was a
  suggestion in #4546). The maintainer notes are #4546's, updated for the
  new ID, the deadline and the state-dir copy. The `[Plugin]:` title alone
  triggers intake, which added `submission`. Within a minute: validation
  ✅ (one manifest, `costafot.omarchy-markets` 2.0.0, Quattro
  compatibility passed at `0d0c775`), labelled `validated`; security
  baseline ✅ `passed`, baseline version 3, no findings, no capabilities.
- 2026-12-18 19:38 UTC: **`needs-fixes`** from HANCORE-linux on
  `0d0c775`, one Medium: the portfolio read-modify-write (`cli.py`
  dispatch, `repo.persist_learned`, `store.py` saves) could lose a holding
  another process saved in between, including from a background refresh
  storing learned provider ids. Asked: serialize across processes, merge
  into a fresh snapshot, keep provider metadata apart from holdings.
  v2.0.1 does all three (CHANGELOG, AGENTS "Every state write…"). With a
  finding open, `main` has to move: the fix is a new release and the
  issue body's commit is edited to it, which reruns both bots.
- 2026-12-18 20:01 UTC: v2.0.1 released, tag `v2.0.1`, `main`
  fast-forwarded to `e99ace84a597bbb41f5dc552189548a543d7bb8f`. The
  issue body was edited to name it and the reply posted under the
  review. Both bots reran; `needs-fixes` came off at 20:02.
- 2026-12-18 20:09 UTC: HANCORE-linux labelled #18889
  `approved-and-verified`. At 20:12 the publication bot posted *Published
  and verified Markets* at
  https://omarchyplugins.com/plugin.html?id=costafot.omarchy-markets,
  verification method `automated` (it covers that snapshot and is not a
  security audit), labelled it `listed` and closed it. The catalog of
  21:27 UTC: 2.0.1, Available, compat `ready`, `snapshot-verified`. `main`
  stays on `e99ace8`; this entry and the README's link ride `next` into
  the next release (COS-380).
