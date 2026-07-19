# Module 12 — Helm in the Real World: CI/CD, GitOps, and Architecture

> **Hands-on rule:** type every command you can. This module is more about patterns than building the chart further, so some parts are "recognize and understand" rather than "install and run" — those are marked. The post-rendering section is fully hands-on.
>
> **What this module is:** You can now build, validate, package, and publish a chart. This module is about how that fits into the way real teams deploy: patching charts you don't own, managing many releases at once, letting GitOps tools drive deployments, testing charts in CI, and the one architecture decision every team faces — one big chart or many small ones.
>
> **Starting point:** the `flask` chart from Module 11, `dev` release running in `demo`, Docker Desktop and `kubectl` available.

---

## Chunk 1 — Post-rendering: patching a chart you don't own

Sooner or later you'll depend on someone else's chart that *almost* does what you need — but it doesn't expose the one value you have to set. Maybe your company requires a `cost-center` annotation on every Deployment, and the chart has no field for it. You can't edit their templates (you don't own them). **Post-rendering** is the escape hatch: Helm renders the chart as usual, then pipes the output through a program of your choice that can modify it, right before it's applied.

The common tool for that program is **kustomize**, which is built into `kubectl`. Let's add a `cost-center` annotation to the Flask Deployment without touching the chart.

Create a folder with two files. `postrender/kustomization.yaml`:

```yaml
resources:
  - all.yaml
patches:
  - target:
      kind: Deployment
      name: dev-flask
    patch: |
      apiVersion: apps/v1
      kind: Deployment
      metadata:
        name: dev-flask
        annotations:
          cost-center: platform
```

And `postrender/hook.sh` — the executable Helm will call. It reads the rendered manifests on standard input, saves them, and runs kustomize:

```sh
#!/bin/sh
cat > postrender/all.yaml
exec kubectl kustomize postrender
```

Make it executable, then render with `--post-renderer`:

```bash
chmod +x postrender/hook.sh
helm template dev ./flask -f values-dev.yaml --post-renderer ./postrender/hook.sh \
  | grep -B1 -A2 'cost-center'
```

```yaml
  labels:
    app.kubernetes.io/name: flask
  annotations:
    cost-center: platform
```

The annotation is on the Deployment even though the chart never offered a field for it. The chart output went in, kustomize patched it, the patched version came out. The same flag works on a real install or upgrade:

```bash
helm upgrade dev ./flask -f values-dev.yaml --post-renderer ./postrender/hook.sh
```

> **When to use it:** post-rendering is a last resort, for when a chart you can't modify won't let you make a change you need. It's powerful but it hides the change from the chart, so use it sparingly and document it. (The kustomize patch targets a resource by name — `dev-flask` — so it's tied to your release name.)

---

## Chunk 2 — helmfile: many releases, declared in one place

You currently run `helm upgrade --install` by hand, once per release, remembering the right values file each time. That doesn't scale to ten services across three environments. **helmfile** lets you *declare* all your releases in one file and reconcile them with a single command. (Install is optional: `brew install helmfile`.)

Create `helmfile.yaml`:

```yaml
releases:
  - name: dev
    namespace: demo
    chart: ./flask
    values:
      - values-dev.yaml
  - name: prod
    namespace: demo
    chart: ./flask
    values:
      - values-prod.yaml
```

Now single commands act on *everything*:

```bash
helmfile diff     # show what would change across all releases (uses the helm-diff plugin)
helmfile apply    # diff, then upgrade only what changed
helmfile sync     # force every release to match the file
helmfile destroy  # remove them all
```

```
Comparing release=dev, chart=./flask
Comparing release=prod, chart=./flask
...
```

The win is that your entire deployment — which releases exist, in which namespaces, with which values — is described in one version-controlled file, and `helmfile apply` makes reality match it. It's the declarative layer on top of Helm's imperative `upgrade`, and it leans on the `helm diff` plugin from Module 8 to show changes first. For a handful of services this is often all the "platform" you need.

---

## Chunk 3 — The GitOps shift: tools that render, not `install`

The biggest change in how Helm is used at scale is **GitOps**, and it comes with a mental shift worth getting right.

Everything so far has been *push*-based: you (or your CI) run `helm upgrade`, and Helm records the release as Secrets in the cluster (Module 8). GitOps flips this to *pull*-based: a controller runs *inside* the cluster, watches a Git repository, and continuously reconciles the cluster to match what's in Git. Nobody runs `helm upgrade`; you just merge a change to Git and the controller applies it. The two big tools are **Argo CD** and **Flux**.

Here's the shift that trips people up: **most GitOps tools use Helm to *render* the chart (like `helm template`), then apply the result themselves** — they often don't run a real `helm install` at all. Practical consequences:

- With Argo CD, there are usually **no Helm release Secrets** and no Helm history. `helm list` won't show the app; `helm rollback` doesn't apply — Argo has its *own* history and rollback, driven by Git. Argo renders the chart and reconciles the plain manifests.
- Flux is a bit different: its helm-controller *does* perform real Helm installs and upgrades, so Helm release state and hooks work more like you'd expect.

You don't install these here (they're cluster-wide systems), but you should recognize their manifests. An Argo CD `Application`:

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: flask-dev
spec:
  source:
    repoURL: https://github.com/you/charts
    path: flask
    helm:
      valueFiles: [values-dev.yaml]
  destination:
    namespace: demo
    server: https://kubernetes.default.svc
  syncPolicy:
    automated: {}
```

A Flux `HelmRelease`:

```yaml
apiVersion: helm.toolkit.fluxcd.io/v2
kind: HelmRelease
metadata:
  name: flask-dev
spec:
  chart:
    spec:
      chart: flask
      sourceRef: { kind: HelmRepository, name: my-charts }
  values:
    config: { environment: dev }
```

> **When to reach for GitOps vs CI-driven Helm:** if you have many services and clusters and want the live state to always match Git (with drift detection and automatic reconciliation), GitOps earns its complexity. For a small number of services, a CI pipeline running `helm upgrade --install` is simpler and perfectly good. The chart you built works with *all* of these — that's the point of a well-made chart. What changes is who runs it and where the state lives.

---

## Chunk 4 — Testing and releasing charts in CI

A chart is code, so it belongs in a pipeline that checks it before anyone installs it. A solid chart CI does four things, and you already know the first two:

1. **Lint, strictly** — `helm lint --strict ./flask` (Module 10). Fails on warnings and schema problems.
2. **Render and validate** — `helm template ./flask -f values-dev.yaml` proves it renders, then pipe it to a schema checker like **kubeconform** to confirm the output is valid Kubernetes:

   ```bash
   helm template dev ./flask -f values-dev.yaml | kubeconform -strict -summary
   ```
3. **Install and smoke-test** — the tool **`ct`** (chart-testing) spins up a throwaway `kind` cluster, installs the chart, and runs your `helm test` hooks (Module 9). It's what chart maintainers use to prove a chart actually works before publishing.
4. **Package and publish** — **`chart-releaser`** (`cr`) packages the chart and publishes it, either as a GitHub release with an index (classic repo) or by pushing to an OCI registry (Module 11).

Stitched together, a pipeline reads like: on every pull request, `helm lint --strict` and `kubeconform`; on merge to main, `ct install` in kind; on a version tag, package and push to the registry. Each step is a command you've already run in this course — CI just runs them for you, on every change, so a broken chart never ships.

---

## Chunk 5 — Architecture: one umbrella chart, or many?

This is the design decision every team hits, so let's treat it like a decision doc: recommendation first, then the tradeoffs, then how our chart already points the way.

**Recommendation.** Use a single **umbrella chart** (one chart that pulls in its dependencies, like ours does with Postgres and Redis) when the pieces are owned by one team, versioned together, and deployed together — a typical single application. Split into **per-service charts** (separate charts and releases, coordinated by helmfile or GitOps) when the pieces have genuinely independent lifecycles, separate owners, or different release cadences — a typical larger platform with shared datastores.

**The tradeoffs, plainly:**

| | Umbrella chart | Per-service charts |
|---|---|---|
| Deploy | One command, everything together (atomic) | Each service on its own schedule |
| Versioning | One version for the whole app | Each service versioned independently |
| Blast radius | Larger — one bad upgrade can affect all | Smaller — contained to one service |
| Ownership | Fits one team | Fits multiple teams |
| Coordination | Simple; nothing to orchestrate | Needs helmfile/GitOps to manage ordering and many releases |

Neither is "right" — it's about coupling. Tightly coupled, one team: umbrella. Loosely coupled, many owners: split.

**How our chart already got this half-right.** Back in Module 7 we made the data stores switchable: `postgres.enabled=false` plus a `config.postgres.host` lets the same chart run an in-cluster Postgres in dev and point at a managed database in prod. That's a principle worth naming — **keep the swappable parts at the edges, behind a value or condition, so the core stays stable.** The Flask app (the core) doesn't change between environments; only its *edges* (the backing services) swap. Whether you go umbrella or per-service, designing so the interchangeable pieces sit behind a clean value boundary is what keeps the whole thing maintainable. Our `postgres.enabled` condition is a small version of exactly that.

---

## Chunk 6 — Cheat sheet

| Goal | How |
|---|---|
| Patch a chart's output without editing it | `helm install/template ... --post-renderer ./hook.sh` |
| Post-renderer that uses kustomize | script: read stdin → save → `kubectl kustomize <dir>` |
| Declare many releases in one file | `helmfile.yaml` with a `releases:` list |
| Reconcile all releases | `helmfile apply` (diff + upgrade changed) |
| Preview all release changes | `helmfile diff` |
| Let a controller deploy from Git | Argo CD `Application` / Flux `HelmRelease` |
| Lint strictly in CI | `helm lint --strict ./<chart>` |
| Validate rendered output | `helm template ... \| kubeconform -strict` |
| Install + test a chart in CI | `ct install` (chart-testing, in kind) |
| Package + publish in CI | `chart-releaser` (`cr`) |

**Key ideas:** post-rendering is a last resort for charts you can't edit. GitOps tools mostly *render* charts and reconcile the output — so Helm's own release history may not apply. Umbrella vs per-service is a coupling decision; either way, keep the swappable parts behind a value.

---

## Chunk 7 — Checkpoint challenges

Do these from memory — no scrolling up.

**Challenge A — the annotation you can't set.** You depend on a third-party chart that gives every pod a label your monitoring needs, but *not* on the Service, and the chart exposes no Service-annotations field. Describe the mechanism you'd use, name the tool, and explain in one sentence why this is a last resort rather than a first choice.

**Challenge B — one file, two environments.** Write a `helmfile.yaml` that manages three releases of the `flask` chart — `dev`, `staging`, and `prod` — each with its own values file, all in the `demo` namespace. Which single command would bring all three into line with the file?

**Challenge C — the missing release.** A teammate deploys the chart through Argo CD, then runs `helm list` and `helm history` and sees nothing, and panics that the deploy "isn't real." Explain what's actually going on, where the deployment's state and history live in this setup, and how they'd roll back.

**Challenge D — umbrella or split?** Two scenarios: (1) a small internal tool — one web service, one database, one team; (2) a platform where five teams own five services that all talk to a shared, separately-managed Postgres. For each, say umbrella or per-service, and give the main reason.

**Bonus question (mental model).** In Module 7 you put the database behind `postgres.enabled` + `config.postgres.host`. Explain how that single design choice is what lets the *same* chart be deployed by a hand-run `helm upgrade`, by helmfile, and by Argo CD, in dev with an in-cluster database and in prod with a managed one — without changing a line of the Flask templates. What is the "edge" here, and what is the "core"?

---

*End of Module 12. You now know not just how to build a chart, but how it lives in a real deployment system — patched, managed in bulk, driven by Git, tested in CI, and shaped by a deliberate architecture choice. Next: Module 13 — the Capstone, where we put the whole course together on one production-grade chart and then run a failure lab: a series of broken releases you diagnose from the symptoms alone, using every debugging skill from Modules 1 through 12.*
