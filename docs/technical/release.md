# Release and hotfix

A release reviews and exports a plan, merges it into the integration branch and closes it, and a hotfix starts in the integration worktree, skips the sync and merges nothing.

A release runs after the plan's phases, its closing survey and its user-test phase, when the plan has one.

## Starting a release

`/release <name>` started in the workspace root opens a separate release session in the plan's worktree. `/release` in the integration worktree is always a hotfix, whatever the argument. That session has no plan branch, no `docs-pass.md` list and no plan to close, and it serves work that belongs to no plan, such as a documentation pass over the whole product.

Releases run one at a time. Each plan is closed only by its own release, and no plan branch is ever merged into another plan branch.

![A release starts in the plan's worktree, syncs the integration branch into the plan branch, and exports, audits and fixes the work, which reaches the public checkout uncommitted. After review, the user makes the public commit, and the release merges the plan branch into the integration branch in the integration worktree, runs the gates after the merge and closes the plan into the archive. A hotfix starts in the integration worktree with no plan to close.](/docs/assets/diagrams/release-merge.svg)

## Sync and export

Before it exports, a release merges the integration branch into the plan's branch in the plan's worktree, resolves each conflict by the shared designs whose pair names this plan and by the plans' done contracts, and runs the fast gate. The export and every audit then describe the tree the merge produces, not the tree the plan branched from. Because releases run one at a time, the integration branch does not move again before this release merges. A hotfix skips the sync because it already runs in the integration worktree.

Three cases stop the merge: a conflict the shared designs and done contracts do not cover, a resolution that needs code, and a gate failure that needs a code fix.

When the merge stops, the release session inserts the conditional `MR` row `active` directly before `REL` in the plan status table. It does so on the user's word, or autonomously at the sync step within the threshold the release workflow states. Then:

1. A fresh advancer details the merge-resolution spec.
2. An implementer applies it through `phase_subagent` with the normal review loop.
3. The release session consumes the implementer's verification receipt and the advancer's review verdict, marks `MR` done, and continues the merge.

A coordinator hold on `MR` stops the implementer start like any phase.

### Export

The release exports the work into the public checkout named in `LOCAL/publish.md` and lists every uncommitted file there, staged or unstaged: pages, diagrams, screenshots, the documentation index where the workspace has one, the interface wording, and every source, configuration and test file whose comments fall under the style guide. The exporter refuses a root that is not a project checkout, so a run from the workspace root fails instead of cleaning the target.

The release also compares the public CI workflow with the one in this repository step by step: every step present in only one file is either a deployment or tooling difference the user accepts, or a missing step to add before the push.

The release reads three inputs: the uncommitted public changes after a fresh export, the plan's `docs-pass.md` list of documentation items the plan deferred, when a plan is open, and the user's messages in the session. When a plan is open, it deletes each `docs-pass.md` item once it is resolved and reports every item left open with its reason.

A plan with user tests runs them after the closing survey. The release starts only after the user approves the merged report and its approved non-interactive problems are fixed in their remediation phases.

## Review and fixes

Read-only scouts audit every changed file of the public checkout, on disjoint file sets. They check claims against the source, style drift, pages that changed code made stale, missing coverage for a behavior the change introduces or alters, links and anchors, diagrams, screenshots, interface wording and translations, product naming, material that reached the export and does not belong there, and the export's completeness. A change that needs a diagram or a screenshot is reported, and so is an image that no page uses.

### Findings and fixes

The release reports the findings, grouped, with a recommendation for everything the user owns. Documentation, presentation, export and security findings are fixed at their source in this repository, through the documentation writers and the comment writer, and the export runs again.

The release loads the `documentation-style` skill before it writes or judges governed prose, and the writers it starts carry their own rules.

The release makes small edits itself and fixes the exporter's file selection. A product defect is reported and fixed only on the user's word, through a fresh phase implementer. Nothing is fixed in the public checkout except the public-only files that [Public fixes and deployment](#public-fixes-and-deployment) describes.

### Audit rounds

The first round audits the whole uncommitted set. While a round finds a major problem, the round after it audits the whole set again. Once the findings are small, each round audits only what changed since the round before it, until the remaining changes are small enough for the release to make itself. Every finding is checked against the exported source before it is reported. The security checks run on every round, full or delta.

## The readability pass

When the export, scout and fix loop completes, a readability pass polishes the documentation, and one more export follows it. The pass starts only on a clean checkout, so every change during its run is its own.

The `document-humanizer` reads the documentation, rewrites the paragraphs not recorded as humanized, and splits, merges and moves pages that mix readers. It rewrites dense prose, adds examples and transitions, removes repeated text and gathers scattered information, within every structural rule of the documentation. It updates the documentation index, the navigation and every incoming link, and it never adds, removes or changes a fact. It edits no source, no code comment, no interface string, no diagram and no screenshot, and it returns a report of the structural changes.

Editing a file marks its whole text as humanized, so the humanizer leaves the wording it recorded alone. Before the release reports ready, `AGENT-INSTRUCTIONS/TOOLS/humanized --check` over the documentation root with the `docs_private` part excluded must pass. A page that is not fully humanized sends the release back to the humanizer.

## Verify and the visual pass

After the final export, the release brings the workspace's capture setup up to the reviewed commit, where the workspace has one, and refreshes the deployment, where it has one. It then verifies in the public checkout: the checker over every changed page, the exporter's secret and link checks, the documentation build, the page and navigation checks where the workspace has them, and every image.

It runs the public checkout's own whitespace check on the export itself, `git add -N .` then `git diff --check HEAD`, before the user commits. A fix made after the final export reaches the public checkout only through another export.

Where the workspace publishes rendered documentation, a change to its renderer also gets the web checks and a look at the affected pages in the rebuilt documentation at desktop and narrow widths. A change to the interface wording gets the web checks and a look at the changed strings in the capture setup in every language the workspace translates, where a string is long or its layout is tight.

The release runs one visual pass over every visual it changed or found stale: the root README's screenshots and architecture diagram, the documentation's screenshots and diagrams, the rendered pages and the interface. It opens each one at the size a reader sees it and fixes it at its source. A release that changes the root README writes it by the README guide, with its logo, badges, contents list and sections in the guide's order.

## The merge

The release pushes the plan branch. When the user approves, it merges the plan branch into the integration branch in the integration worktree with `git merge --no-ff <plan>`. The integration branch is named in `AGENT-INSTRUCTIONS/LOCAL/workspace.json`, for example `main` or `dev`.

Other plans may have merged since this plan began, so the merge can conflict. The sync step merges the integration head into the plan branch, and releases run one at a time, so a same-release final-merge conflict does not arise in the normal path.

If a conflict somehow occurs, it is textual only and resolves from the shared designs whose pair names this plan and by the plans' done contracts. A conflict neither source covers, or a resolution needing code, stops the merge and goes to the user. The final merge is never autonomous and always takes the user's approval.

After the merge, the release runs `AGENT-INSTRUCTIONS/TOOLS/humanized --prune`, the fast gate, every conditional gate the merged files touch, and `humanized --check` over the documentation root with the `docs_private` part excluded, in the integration worktree. It fixes a gate failure there only on the user's word, sends a page the humanized check reports back to the humanizer, and pushes the integration branch only on green.

The push of the integration branch runs the CI and its deploy job where the workspace has them. Where the workspace deploys its instance by hand, the release deploys it after the push as `LOCAL/deploy.md` describes, taking the resource lock it names first. That guide is the only place that names where the deployment runs.

## Closing the plan

After the merge, the release moves the plan's `user-stories/` folder with `git mv` in the workspace root to `AGENT-INSTRUCTIONS/USER-STORIES/archive/<plan>/`, closes the plan and moves its folder to `PLANS/archive/<plan>/`. The archived plan records stay as they were written. The coordinator drops the plan at its worktree's next round end, or when the plugin loads there and finds the plan gone.

## Public fixes and deployment

The release owns the fixes in the public checkout that the export cannot make: the public instance's ignored runtime configuration and local deployment files, the public-only files the exporter protects, and the public instance's move to a different layout when a plan assigns it to the release. It never commits or pushes there.

It deploys the public instance by hand from the public checkout before the user's push, so the user can check the release working before it is committed. It runs the documented deployment for the public instance, proves that the entry points the workspace documents answer, and reports the result. Where the public checkout has a CI deploy job, that job is for small hotfix-type changes that need no check by the user before the push. A release that the user checks first is deployed by hand.

## The public boundary

The user makes every public commit and push unless the user explicitly says otherwise, and the release stops before them with a report of what changed, what is deployed, the verification and the open items.

Every round audits the whole public checkout: no secret, an ignore file that covers every runtime, data, cache, secret, local configuration and deployment path the product writes or reads, and no reference to this repository's workspace, deployment, hosts or paths. Committed public history is out of scope: the release audits the uncommitted changes and the checkout as it stands, and never rewrites a commit. A security defect is fixed before anything is reported ready.

A workspace whose `LOCAL/publish.md` names no public checkout skips the export and the public review, and its release only merges and closes.
