# Module 13 — Capstone and Failure Lab

> **Hands-on rule:** type every command. This module is different from the others — the first half assembles what you've built, and the second half is a **failure lab**: a series of broken releases where *you* diagnose the problem from the symptoms before reading the answer. Try each one yourself first. The whole point is to practice reading Helm's signals under pressure, the way you will in a real incident.
>
> **What this module is:** the finish line. We take the chart you've grown across twelve modules, confirm it's production-shaped, then break it in ten different ways and fix it. No new concepts — just proof that the tools are now reflexes.
>
> **Starting point:** the `flask` chart from Module 12 with the `dev` release running in `demo`.

---

## Chunk 1 — What you've actually built

Step back and look at the chart. It started in Module 3 as a hand-written Deployment and Service. It's now a real, shippable application chart:

- **A parameterized web tier** (Module 3) with the standard label set and an immutable-safe selector.
- **Environment-driven values** (Module 4) — one chart, `dev`/`staging`/`prod`, with `required` and `default` guarding input.
- **Real template logic** (Modules 5–6) — conditionals, loops, whitespace control, and named helpers in `_helpers.tpl` so nothing is copy-pasted.
- **Its data stores as dependencies** (Module 7) — Postgres and Redis as subcharts, wired through globals and switchable per environment with a `condition`.
- **A safe lifecycle** (Module 8) — versioned releases, history, rollback, and `--atomic` upgrades.
- **Ordered migrations and smoke tests** (Module 9) — a `pre-upgrade` hook that must pass before new code ships, `helm test`, and a real `NOTES.txt`.
- **Self-defense** (Module 10) — a JSON schema, `fail` guardrails, capability-aware resources, and `lookup` for stable secrets.
- **Distribution** (Module 11) — packaged, versioned, and pushed to an OCI registry.
- **A place in a real system** (Module 12) — post-rendering, helmfile, GitOps, CI.

Confirm the whole thing is healthy before we start breaking it:

```bash
helm lint --strict ./flask
helm template dev ./flask -f values-dev.yaml > /dev/null && echo "renders clean"
helm test dev
```

All three should pass. Now let's assemble a proper production values file so the capstone has something realistic to run.

---

## Chunk 2 — A production-shaped values file

Create `values-prod.yaml` (or update yours) so it exercises the hardening you built. This is what a real prod config looks like for this chart:

```yaml
config:
  environment: prod
  welcomeMessage: "welcome"
  logLevel: warning

replicaCount: 3

image:
  tag: "2.0"

resources:
  requests:
    cpu: 100m
    memory: 128Mi
  limits:
    cpu: 500m
    memory: 256Mi

podDisruptionBudget:
  enabled: true
  minAvailable: 2

postgres:
  enabled: true
  auth:
    password: "prod-secret-change-me"

redis:
  enabled: true
```

Do a full dress rehearsal — package it, push it, and install it from the registry with the safe-upgrade flags, exactly as you would for real. (Make sure the Module 11 local registry is still running, or start it again.)

```bash
helm package --dependency-update ./flask
helm push flask-0.2.0.tgz oci://localhost:5000/charts --plain-http
helm install prod oci://localhost:5000/charts/flask --version 0.2.0 \
  -f values-prod.yaml --plain-http --atomic --timeout 120s
```

```
NAME: prod
STATUS: deployed
REVISION: 1
```

```bash
helm list
```

You now have `dev` and `prod`, both from the same chart, `prod` installed straight from a registry with a PodDisruptionBudget, three replicas, and atomic safety. That's the finished product. Time to break it.

---

## Chunk 3 — The Failure Lab

Ten broken scenarios. For each: read the **symptom**, try to work out the cause and fix *before* reading the answer, then confirm. The debugging move is almost always one of three things — **render it** (`helm template`), **look at what's deployed** (`helm get manifest`, `kubectl get`), or **read the history** (`helm history`, `kubectl logs`).

### Failure 1 — the upgrade that changed nothing you wanted

**Symptom:** you run `helm upgrade prod ./flask --set replicaCount=5` and it fails with `config.environment is required`, even though prod has been running for days.

<details answer>
**Cause:** `helm upgrade` doesn't remember your last values (Module 8). Without `-f values-prod.yaml`, it started from chart defaults, where `environment` is unset, and the `required` guard fired.
**Fix:** re-pass the file: `helm upgrade prod ./flask -f values-prod.yaml --set replicaCount=5`.
</details>

### Failure 2 — the version tag that shrank

**Symptom:** you set `image.tag: 1.10` in a values file, and pods fail with `ImagePullBackOff` for `flask-app:1.1`.

<details answer>
**Cause:** unquoted `1.10` in YAML is the number 1.1 (Module 4). The trailing zero vanished.
**Fix:** quote it — `image.tag: "1.10"` — or use `--set-string`. Confirm with `helm template ... | grep image:`.
</details>

### Failure 3 — the label block that broke the YAML

**Symptom:** after editing a template you get `Error: YAML parse error ... mapping values are not allowed in this context`.

<details answer>
**Cause:** you used `{{ template "flask.labels" . }}` instead of `{{ include "flask.labels" . | nindent N }}` (Module 6), so only the first label line was indented and the rest collapsed.
**Fix:** switch to `include ... | nindent`. Render to confirm the labels sit at the right column.
</details>

### Failure 4 — the annotation that killed the render

**Symptom:** `helm template` fails with `nil pointer evaluating interface {}.Service` on a line inside a `with .Values.podAnnotations` block.

<details answer>
**Cause:** inside `with`, `.` is the annotations map, not the chart root, so `.Release.Service` doesn't exist there (Module 5).
**Fix:** use `$.Release.Service` — `$` always points at the root.
</details>

### Failure 5 — the toggle that wouldn't turn off

**Symptom:** a values file has `debug: "false"` (quoted) and debug mode is *on* anyway.

<details answer>
**Cause:** the string `"false"` is truthy — any non-empty string is true (Module 5). The word doesn't matter.
**Fix:** unquote it: `debug: false`.
</details>

### Failure 6 — the upgrade Helm said worked, but didn't

**Symptom:** `helm upgrade` printed `STATUS: deployed`, but the app is serving errors and `kubectl get pods` shows a new pod in `ImagePullBackOff`.

<details answer>
**Cause:** plain `helm upgrade` doesn't wait for pods to be healthy (Module 8); it only checks the API accepted the manifests.
**Fix:** `helm rollback prod` to recover, then re-deploy with `--atomic --timeout 120s` so Helm waits and rolls back on failure.
</details>

### Failure 7 — the migration that blocked the release

**Symptom:** `helm upgrade` fails with `pre-upgrade hooks failed: job ... BackoffLimitExceeded`, and the app is untouched, still on the old version.

<details answer>
**Cause:** the migration hook Job failed, so Helm halted the upgrade before touching the Deployment (Module 9). This is the *good* kind of failure — bad migrations don't ship.
**Fix:** `kubectl logs job/prod-flask-migrate` to read the SQL error, fix the migration, upgrade again. The failed Job is cleaned up by the `before-hook-creation` policy on the next run.
</details>

### Failure 8 — the value the schema rejected

**Symptom:** install fails immediately with `config.environment must be one of the following: "dev", "staging", "prod"`.

<details answer>
**Cause:** someone set `environment: production`, which the JSON schema doesn't allow (Module 10). This is the schema doing its job — failing early and clearly.
**Fix:** use an allowed value (`prod`). The schema message told you exactly what's valid.
</details>

### Failure 9 — the database with no home

**Symptom:** install fails with your own message: `postgres.enabled is false but config.postgres.host is not set`.

<details answer>
**Cause:** the `fail` guardrail (Module 10) — the in-cluster database was turned off but no external host was given, so Flask would have nowhere to connect.
**Fix:** either turn Postgres back on (`--set postgres.enabled=true`) or point at an external host (`--set config.postgres.host=...`).
</details>

### Failure 10 — the release GitOps "lost"

**Symptom:** an app deployed through Argo CD shows nothing in `helm list` or `helm history`, and a teammate thinks the deploy failed.

<details answer>
**Cause:** Argo CD renders the chart and applies the output itself; it doesn't create Helm release Secrets (Module 12). So Helm's own commands can't see it.
**Fix:** nothing's broken — look at Argo's UI/CLI for status and history, and roll back through Git, not `helm rollback`.
</details>

---

## Chunk 4 — Reading the signals: the debugging playbook

Notice the pattern across all ten failures. There were only ever three questions, and the command for each:

- **"What did the chart actually produce?"** → `helm template <r> ./flask -f <values>` (and `--debug` when a value's involved). This catches render errors, wrong values, scope traps, whitespace, and schema/`fail` rejections — Failures 2, 3, 4, 5, 8, 9.
- **"What's really running, and is it healthy?"** → `kubectl get pods`, `kubectl logs`, `helm get manifest <r>`. This catches the gap between "Helm said deployed" and reality — Failures 6, 7.
- **"What happened, and when?"** → `helm history <r>`, and remember where the state lives (Secrets in the cluster — or *not*, under GitOps). This catches Failures 1, 6, 10.

When something breaks, don't guess. Pick the question that fits the symptom and run its command. That reflex — render, inspect, read history — is the single most valuable thing to carry out of this course.

---

## Chunk 5 — The full command map

Everything, one place, grouped by what you're trying to do.

| Situation | Command |
|---|---|
| **Explore** a chart | `helm show chart\|values\|readme <ref>` · `helm search repo\|hub` |
| **Render** locally | `helm template <r> ./flask -f <v>` · add `--debug` |
| **Validate** before install | `helm lint --strict` · `helm install --dry-run=server` |
| **Install / upgrade** | `helm install\|upgrade --install <r> ./flask -f <v> --atomic --timeout 120s` |
| **Inspect** a release | `helm get manifest\|values\|notes\|hooks\|all <r>` · `helm get values --all` |
| **History / undo** | `helm history <r>` · `helm rollback <r> <rev>` |
| **Test** | `helm test <r>` |
| **Dependencies** | `helm dependency update\|build ./flask` · check `Chart.lock` |
| **Package / ship** | `helm package --dependency-update ./flask` · `helm push <tgz> oci://…` |
| **Consume from registry** | `helm install <r> oci://…/flask --version X` |
| **Patch what you don't own** | `--post-renderer ./hook.sh` |
| **Many releases** | `helmfile apply` |
| **Find release state** | `kubectl get secret -l owner=helm,name=<r>` |

---

## Chunk 6 — Capstone challenges

No answers this time. These span the whole course — do them from scratch.

**Challenge A — a new environment, end to end.** Create a `staging` environment: 2 replicas, `environment: staging`, in-cluster Postgres and Redis, PDB disabled, a custom welcome message. Package the chart, push it to your registry, and install `staging` *from the registry* with atomic safety. Then run its smoke test and read its notes.

**Challenge B — a safe version bump.** Ship app version `2.1`: build the image, decide which of `version`/`appVersion` to change and why, upgrade `prod` with `--atomic`, confirm `/version` reports `2.1`, then roll it back to the previous revision and confirm `/version` reverts. Explain what rollback did and did *not* touch.

**Challenge C — a new feature with logic.** Add an optional `Ingress` to the chart: off by default (`ingress.enabled`), rendered only when enabled *and* the cluster supports `networking.k8s.io/v1` (use `.Capabilities`). Give it a host value that can contain template syntax (use `tpl`). Render it both on and off, and force-test the capability branch with `--api-versions`.

**Challenge D — the incident drill.** Have someone (or your future self) introduce one of the ten lab failures into a values file or template without telling you which. Diagnose it using only the three-question playbook from Chunk 4, name the module it came from, and fix it.

**Challenge E — the architecture write-up.** In a short paragraph, argue whether this app should stay an umbrella chart or split into per-service charts *if* the database were handed to a separate platform team. State your recommendation first, then the tradeoff that drives it, and where the "edge" would move.

---

## Course wrap-up

You began at `kubectl apply -f .` with hardcoded YAML and no way to version, configure, or safely change an application. You're ending with a chart that:

- runs the same app across any number of environments from one source,
- versions every change and rolls back safely,
- runs migrations in order and refuses to ship on failure,
- rejects bad input before it reaches the cluster,
- ships as a signed, versioned artifact in a registry,
- and slots into CI, helmfile, or GitOps without changes.

More important than the chart is the reflex you built along the way: **render it, inspect it, read the history.** Every module manufactured a failure on purpose so that when a real one shows up — and it will — you'll recognize the signal and know which of those three moves to make. That's what separates someone who *uses* Helm from someone who *understands* it.

That's the whole course. Go build something and break it a few more times — it's still the fastest way to learn.

*— End of the Helm course. Modules 1–13 complete.*
