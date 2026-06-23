# Helm: From `kubectl apply` to Production Releases — Course Overview

> This is the map, not a module. It tells you where we're going, why the modules
> are ordered the way they are, and how every Helm command you learn will keep
> coming back until it's muscle memory. Read it once now; come back to the
> **Command Spiral Map** whenever you want to see where a command lives.

---

## Where this course sits

This course is self-contained. In the first module we stand up a deliberately
minimal Flask + Redis + Postgres stack on raw Kubernetes manifests — handed to
you wholesale and applied fast, with K8s knowledge assumed rather than re-taught —
for one reason only: to give Helm something real to work on. From there it's all
Helm. We start at the pain of managing that stack with `kubectl apply -f .` and
end with the *same application* shipped as a versioned, validated,
multi-environment Helm chart you can install, upgrade, roll back, sign, and push
to a registry with single commands.

**Same project vehicle the whole way:** Flask (web) + Redis (cache) + Postgres
(database). The app stays trivial on purpose — it's a *vehicle, not a subject*.
We're changing *how it's packaged and shipped*, not writing application code and
not diving deep into Kubernetes. The raw manifests we build in Module 1 are the
material we templatize for the rest of the course.

**Environment:** macOS + Docker Desktop, single-node cluster (the Kubeadm
provisioner you've been using). Helm 3, installed via Homebrew.

---

## How these modules teach (the method, locked in)

Same cycle method as the Docker and Kubernetes courses, so nothing about *how
you learn* changes — only the subject:

- **Journey-based, not list-based.** A command appears when the story needs it.
  You meet `helm rollback` because you just shipped a broken upgrade — not
  because it's next in an alphabetical list.
- **Spiral reinforcement.** Once introduced, a command keeps reappearing in
  later modules in new contexts, without re-explanation. `helm template`,
  `helm upgrade --install`, and `helm get manifest` will show up constantly.
  This is deliberate — repetition in varied situations is what builds the reflex.
- **Predict-before-you-run.** Before key commands you'll be asked what you
  *think* will happen. Guessing wrong is the point; it's where the learning sticks.
- **Manufactured failures as the main teacher.** Just like CrashLoopBackOff and
  OOMKilled in K8s, we'll deliberately break things — bad indentation, a missing
  required value, a failed migration hook, a string where a number belongs — then
  read the error **root-cause first**, then fix it. You'll recognize these in the
  wild because you caused them on purpose.
- **What / why / when, in plain language.** Every concept answers: *what* it is,
  *why* it exists, *when* you'd actually reach for it — usually with a concrete
  real-world scenario so it's never abstract.
- **Each module closes the same way:** a command cheat sheet, from-memory
  checkpoint challenges, and a bonus mental-model question.
- **Deliverable:** one standalone markdown file per module.

---

## The narrative arc

The whole course is one story told in three acts:

1. **Consume, then author (Modules 1–6).** First feel Helm as a *user* — install
   someone else's chart, override its values, uninstall it. Then become a
   *producer* — turn your Flask manifests into a real chart and learn the
   template language deeply enough to bend it to your will.
2. **Assemble and operate (Modules 7–10).** Bring Redis and Postgres back in as
   dependencies, then learn to *run* the thing in anger: upgrades, rollbacks,
   release history, database-migration hooks, smoke tests, and schema validation.
3. **Ship and scale (Modules 11–13).** Package the chart, push it to a registry,
   sign it, and plug it into the way real teams deploy — CI/CD, GitOps,
   post-rendering — before a capstone failure lab where you diagnose breakage
   from symptoms alone.

The mental model that powers all of it (and rhymes with Docker's image/container):

> A **chart** is a packaged template — versioned, shareable, inert. A **release**
> is one installed instance of a chart in a cluster, with its own revision
> history. One chart, many releases. Uninstall a release, the chart is untouched.

---

## The modules

### Module 1 — Why Helm Exists: From `kubectl apply` to Releases
**Setup beat (kept fast):** stand up a minimal Flask + Redis + Postgres on raw
manifests — Deployments, Services, a ConfigMap and a Secret — handed to you
wholesale and applied with `kubectl apply -f .`. The Flask app is ~40 lines and
has a `/version` endpoint that earns its keep in Module 8. K8s is assumed, not
taught; this is just building the stage Helm performs on.
**What:** Then the real material — the problem Helm solves; charts, releases, and
repositories; Helm 3's client-only architecture (and why old tutorials mention
"Tiller"). Install Helm, and experience it purely as a consumer: `helm repo add`,
`helm search`, `helm install` a real Redis chart, `helm list`, `helm status`,
`helm uninstall`.
**Why:** You can't appreciate the machinery until you've felt the pain it removes —
so right after standing up the raw stack we reproduce its `kubectl apply -f .`
friction (change one image tag across files; try to cleanly undo a half-applied
change), then watch Helm dissolve it.
**When (real-world):** Every time you've run "git clone, then apply these eight
YAMLs in the right order" — that's the problem Helm was built for.
**Spirals in:** `kubectl get pods/svc`, namespaces, `curl`, port-forward.

### Module 2 — Anatomy of a Chart: `helm create` and the File Tree
**What:** `helm create`, then a guided tour of every file — `Chart.yaml`,
`values.yaml`, `templates/`, `_helpers.tpl`, `NOTES.txt`, `.helmignore`,
`charts/`. The three commands you'll use forever: `helm template` (render
locally, no cluster), `helm install --dry-run --debug`, and `helm lint`.
**Why:** Before authoring your own, you need to read the scaffold Helm hands you
fluently — and `helm template` is the single most important debugging tool in the
whole course.
**When:** Any time you inherit a chart and need to understand it, or you're about
to install something and want to *see the rendered YAML first*.
**Spirals in:** `helm install/list/uninstall/status` from Module 1.

### Module 3 — Helm-ifying the App: Templating the Flask Deployment
**What:** Start a fresh chart, move the Flask Deployment + Service from Module 1's
raw manifests into `templates/`, and replace hardcoded values with `{{ .Values.* }}`, `{{ .Release.Name }}`,
`{{ .Chart.Name }}`. Apply the standard `app.kubernetes.io/*` label set.
**Why:** This is the moment "a bunch of YAML" becomes "a parameterized package."
**When:** The first thing you do when adopting Helm for an existing service.
**Manufactured failure:** drop an `nindent` and watch indentation collapse the
YAML — read the parser error, fix the root cause.
**Spirals in:** your K8s Deployment/Service manifests, naming clarity
(`flask`, not `flask-deployment`), `helm template`, `helm lint`.

### Module 4 — Values Deep Dive: Defaults, Overrides, Environments
**What:** `values.yaml` structure and nesting; the full override precedence
(defaults < `-f file` < `--set` < `--set-string`); multiple values files for
dev/staging/prod; `helm get values`; the `default` and `required` functions.
**Why:** Values are the entire point of templating — one chart, many environments,
zero file duplication.
**When:** The day you need the same app in dev and prod with different replica
counts, image tags, and resource limits.
**Manufactured failures:** the `--set` comma-and-list trap; a value that silently
becomes a string when you needed an int; a missing `required` value caught at install.
**Spirals in:** `helm template`, `helm install -f`, `--dry-run`.

### Module 5 — Template Language I: Functions, Pipelines, Flow Control
**What:** Go templates + Sprig functions; pipelines
(`{{ .Values.x | default "y" | quote }}`); `if/else`, `eq/and/or/not` and
truthiness gotchas; `with` for scope narrowing; `range` over lists and maps;
`$` to escape scope; whitespace control (`{{-` and `-}}`).
**Why:** Real charts are full of conditional logic — optional ingress, optional
resource limits, per-environment toggles — and you need to write it confidently.
**When:** Any chart that has to behave differently based on its values.
**Manufactured failures:** lose access to `.Release` inside a `with` block; ship
rendered blank lines and broken indentation by forgetting whitespace chevrons.
**Spirals in:** `default`, `quote`, `nindent`, `toYaml` from Module 4.

### Module 6 — Template Language II: Named Templates, Helpers, DRY
**What:** `_helpers.tpl`; `define` / `include` / `template` (and why `include`
wins); finally *understanding* the `fullname`/`labels`/`selectorLabels` helpers
that `helm create` generated; writing your own helpers; scope passing
(`include "x" .` vs `$`); the `tpl` function for rendering values-as-templates.
**Why:** Copy-pasted label blocks across five templates is a bug waiting to
happen. Helpers are how charts stay maintainable.
**When:** The second your chart has more than two templates repeating the same block.
**Spirals in:** the standard label set, scope (`.` / `$`) from Module 5.

### Module 7 — Adding Redis & Postgres: Subcharts and Dependencies
**What:** The full stack comes back together. `dependencies:` in `Chart.yaml`,
`helm dependency update`/`build`, `Chart.lock`, the `charts/` directory;
**conditions and tags** to enable/disable subcharts per environment; passing
values *into* subcharts; **global values** shared across the umbrella.
**Why & when (real-world decision):** When do you *author* a subchart vs *depend*
on a community one? We'll make the call explicitly — don't maintain your own
Postgres chart; depend on a maintained one — and use a `condition` so dev runs
in-cluster Postgres while prod points at a managed database.
**Spirals in:** the K8s env-var injection conflict (`REDIS_PORT` auto-injected as
a TCP URL) — now solved cleanly with explicit templated env; your Redis/Postgres
manifests; `helm dependency`, `helm template` against subcharts.

### Module 8 — The Release Lifecycle: upgrade, rollback, history, atomic
**What:** `helm upgrade --install` (idempotency); revisions and `helm history`;
where Helm stores release state (Secrets in the namespace — we'll find them with
`kubectl`); `helm rollback`; `--atomic`, `--wait`, `--timeout`,
`--cleanup-on-fail`; `helm get manifest/values/notes/all`; the `helm diff` plugin.
**Why:** This is the day-to-day job. Shipping changes safely *is* the point of Helm.
**When:** Every deploy, every "oh no, roll it back," every "what actually changed?"
**Manufactured failure:** ship an upgrade with a bad image tag → ImagePullBackOff
(spiral from K8s) → watch the release fail → roll back → then re-do it with
`--atomic` and watch Helm roll back *for* you.
**Spirals in:** ImagePullBackOff, Secrets, `kubectl get`, `--dry-run`.

### Module 9 — Hooks & Tests: Database Migrations and Smoke Tests
**What:** Lifecycle hooks (`pre-install`, `post-install`, `pre-upgrade`, etc.),
hook weights, `hook-delete-policy`; `helm test` and test hooks; a templated
`NOTES.txt` that prints real access instructions.
**Why:** Some things must happen *in order* around a release — run DB migrations
before the new app starts; smoke-test after.
**When (real-world):** The canonical case — a Postgres migration Job as a
`pre-upgrade` hook that must succeed before Flask rolls forward.
**Manufactured failure:** make the migration job fail → the upgrade halts →
read what Helm does with a failed hook → fix and re-run.
**Spirals in:** Jobs, `helm upgrade`, `helm rollback`, port-forward (in NOTES).

### Module 10 — Validating & Hardening: Schema, Capabilities, `lookup`
**What:** `values.schema.json` (JSON-Schema validation of values); deeper
`helm lint --strict`; the `.Capabilities` object (render differently by cluster
/ API version); `required` and `fail` as guardrails; the `lookup` function
(cluster-aware templating) and its sharp edges.
**Why:** A chart that fails *fast and clearly* on bad input beats one that
deploys broken. This is what separates a toy chart from a shippable one.
**When:** Any chart other people (or future-you) will install without reading
the source.
**Manufactured failure:** pass a string where the schema demands a number →
rejected at install with a precise message; call `lookup` during `--dry-run`
and watch it return empty (and learn why).
**Spirals in:** `required`/`default`, `helm lint`, `helm template`.

### Module 11 — Packaging & Distribution: `helm package` and OCI Registries
**What:** `helm package` and the `.tgz`; **chart version vs appVersion** (the
distinction, with examples); classic `index.yaml` repos (briefly); the modern
path — **OCI registries**: `helm registry login`, `helm push oci://...`,
`helm pull`, `helm install` from `oci://`; provenance and signing
(`--sign`, `.prov`, `helm verify`).
**Why:** A chart on your laptop helps no one. Distribution is how it becomes
infrastructure other people consume.
**When:** The moment a second person — or a CI pipeline — needs your chart.
**Spirals in:** registries and tags from the Docker course (OCI registries *are*
the same registries that hold your images); dependencies (now pulled from OCI).

### Module 12 — Helm in the Real World: CI/CD, GitOps, helmfile, Post-Rendering
**What:** `--post-renderer` with kustomize (patch a chart you don't own);
`helmfile` for managing many releases declaratively; how ArgoCD / Flux consume
charts (they *render*, they don't `helm install` — an important mental shift);
chart testing in CI (`ct`, `chart-releaser`); umbrella-chart vs per-service
architecture as a decision.
**Why & when:** This is where Helm meets how teams actually deploy in 2026, and
where you decide which pattern fits your platform.
**Spirals in:** the "portable edges, swappable core" principle from observability —
written up senior-stakeholder style (summary-first, tradeoffs explicit).

### Module 13 — Capstone & Mastery: Full Production Chart + Failure Lab
**What:** Assemble everything — the Flask + Redis + Postgres umbrella chart,
multi-environment values, migration hooks, tests, schema validation, packaged
and pushed to OCI, with upgrade/rollback drills. Then a **failure lab**: a
battery of manufactured breakages you diagnose from symptoms alone, every
debugging command from the course back in play.
**Why:** Mastery is diagnosing from a symptom, not following a recipe.
**Closes with:** from-memory capstone challenges spanning the whole course.

---

## Command Spiral Map

Where each command is *introduced* (●) and where it *recurs* (·). Recurrence is
the design, not an accident — that's how it becomes reflexive.

| Command | M1 | M2 | M3 | M4 | M5 | M6 | M7 | M8 | M9 | M10 | M11 | M12 | M13 |
|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| `helm install / list / uninstall / status` | ● | · | · | · | | | · | · | · | · | · | · | · |
| `helm template` | | ● | · | · | · | · | · | · | · | · | | | · |
| `helm lint` | | ● | · | | | | | | | · | · | · | · |
| `--dry-run --debug` | | ● | · | · | | | | · | | · | | | · |
| `helm create` | | ● | · | | | | | | | | | | |
| `--set` / `-f` overrides | | · | · | ● | · | · | · | · | · | · | · | · | · |
| `helm get values/manifest/all` | | | | ● | | | · | · | · | · | | · | · |
| `default` / `required` / `quote` | | | | ● | · | · | | | | · | | | · |
| pipelines / `if` / `with` / `range` | | | | | ● | · | · | · | · | · | | | · |
| `_helpers.tpl` / `include` / `tpl` | | | | | | ● | · | · | · | · | | | · |
| `helm dependency update/build` | | | | | | | ● | | | | · | · | · |
| subchart values / globals / conditions | | | | | | | ● | · | · | | | · | · |
| `helm upgrade --install` | | | | | | | | ● | · | · | · | · | · |
| `helm history` / `helm rollback` | | | | | | | | ● | · | | | · | · |
| `--atomic` / `--wait` / `--timeout` | | | | | | | | ● | · | | · | · | · |
| hooks / `helm test` | | | | | | | | | ● | · | | · | · |
| `values.schema.json` / `.Capabilities` / `lookup` | | | | | | | | | | ● | | | · |
| `helm package` / OCI push-pull / `--sign` | | | | | | | | | | | ● | · | · |
| `--post-renderer` / helmfile / GitOps | | | | | | | | | | | | ● | · |

---

## What you'll have at the end

- A production-grade **umbrella chart** for Flask + Redis + Postgres, with Redis
  and Postgres pulled in as dependencies and toggleable per environment.
- **Three environment value files** (dev / staging / prod) driving the same chart.
- **Migration hooks** that run before the app rolls forward, and **`helm test`**
  smoke tests that verify it afterward.
- **Schema-validated values** that reject bad input at install time.
- The chart **packaged, signed, and pushed to an OCI registry**, installable by
  anyone with one command.
- Fluency in **upgrade / rollback / history / diff** — and the reflex to reach
  for `helm template` and `helm get manifest` the instant something looks wrong.

---

## Conventions

- **Type every command.** Reading isn't learning here — your fingers learn the verbs.
- Every code block shows the command **and** what to expect, so you always know
  whether you're on track.
- **Naming stays clear and intentional** (`flask`, not `flask-thing`); metadata
  labels, selector labels, and template labels are kept distinct even when they
  share values.
- Errors are explained **root-cause first**, then the fix.
- macOS + Docker Desktop specifics are called out where they change behavior.

---

*The sequence is deliberate but not sacred — if you want to fold two modules
together, split one, or detour, say so. Otherwise, next stop is Module 1.*
