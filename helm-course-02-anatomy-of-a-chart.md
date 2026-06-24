# Module 2 — Anatomy of a Chart: `helm create` and the File Tree

> **Hands-on rule:** type every command. Reading is not learning here; your fingers need to learn the verbs. Every code block shows the command *and* what to expect. Version numbers and IDs in the expected output will differ from yours — match the *shape*, not the digits.
>
> **Run from your working directory.** A couple of commands below depend on where you are (`helm create` drops a folder in the current directory; `./scaffold` is a relative path). Run them from a directory you're happy to make a mess in.
>
> **What this module is:** in Module 1 you *consumed* a chart. Before you *author* one in Module 3, you need to read a chart fluently — every file, what it's for, where the values flow. The fastest way to learn that is to have Helm generate a complete, working chart and take it apart like a museum exhibit. Along the way you'll meet the three commands you'll use on every chart for the rest of your life: `helm template`, `helm install --dry-run`, and `helm lint`.
>
> Your Flask + Redis + Postgres stack from Module 1 should still be running. We don't touch it today — it just sits in the `demo` namespace as a reminder of the "before."

---

## Chunk 1 — Why generate a chart you're going to throw away

You could learn chart structure by reading the docs. You'll learn it ten times faster by holding a real, complete, *working* one in your hands and poking it. That's what `helm create` gives you: a fully-formed chart that deploys a real app (nginx, as it happens), wired up with every convention the Helm community has settled on — naming helpers, the standard label set, health probes, a toggleable ingress, an autoscaler, a test hook.

We are **not** authoring yet. This chart is a reference specimen. We'll read it, render it, validate it, install it once to prove it works, and then in Module 3 we'll start fresh and build our *own* chart for the Flask app — but armed with everything we learned here about what a good chart looks like.

---

## Chunk 2 — `helm create` and the tree

```bash
helm create scaffold
```

```
Creating scaffold
```

One folder appeared. Look at the whole thing at once:

```bash
find scaffold -type f | sort
```

```
scaffold/.helmignore
scaffold/Chart.yaml
scaffold/charts/        (a directory — empty for now)
scaffold/templates/NOTES.txt
scaffold/templates/_helpers.tpl
scaffold/templates/deployment.yaml
scaffold/templates/hpa.yaml
scaffold/templates/ingress.yaml
scaffold/templates/service.yaml
scaffold/templates/serviceaccount.yaml
scaffold/templates/tests/test-connection.yaml
scaffold/values.yaml
```

That's the entire anatomy of a chart. Five things to understand, in order of how often you'll touch them:

- **`Chart.yaml`** — the chart's identity card (metadata: name, version, description).
- **`values.yaml`** — the default knobs.
- **`templates/`** — the manifests, with the values stamped in.
- **`charts/`** — where dependencies (subcharts) live. Empty now; the whole of Module 7.
- **`.helmignore`** — what to leave out when packaging, like a `.gitignore`.

Let's walk them.

---

## Chunk 3 — `Chart.yaml`: the identity card

```bash
cat scaffold/Chart.yaml
```

Stripped of comments, it's small:

```yaml
apiVersion: v2
name: scaffold
description: A Helm chart for Kubernetes
type: application
version: 0.1.0
appVersion: "1.16.0"
```

Each line earns its place:

- **`apiVersion: v2`** — the *chart* format version. `v2` means Helm 3 (it's where dependencies moved into `Chart.yaml`). If you ever see `apiVersion: v1`, you're looking at a Helm 2-era chart. ***Why you care:*** it's a one-glance "is this chart current?" check.
- **`name`** — the chart's name. This feeds resource naming (remember `demo-web-podinfo` from Module 1? That `-podinfo` came from the chart's `name`). 
- **`type: application`** — this chart deploys things. The other type is `library` (shared template helpers with nothing to install) — a Module 6/advanced concern.
- **`version: 0.1.0`** — the version of *the chart itself* (the packaging). You bump this whenever you change the chart.
- **`appVersion: "1.16.0"`** — the version of *the software inside* (here, nginx). 

That last pair is the single most common point of confusion in Helm, so name it now and we'll nail it properly in Module 11:

> **`version` is the version of the box. `appVersion` is the version of what's in the box.** You can repackage the same app (bump `version`) without changing the app (`appVersion` stays put), and vice versa. They move independently.

Quoting matters here: `appVersion: "1.16.0"` is quoted so YAML reads it as a string, not a number it might mangle. Unquoted `1.16.0` would be ambiguous; `1.20` could even be read as the number `1.2`. Quote your versions.

---

## Chunk 4 — `values.yaml`: the default knobs

This is the file you'll edit most as a chart author and the file consumers override. It's the *defaults* — every knob the chart exposes, set to a sensible starting value.

```bash
cat scaffold/values.yaml
```

The top of it, trimmed:

```yaml
replicaCount: 1

image:
  repository: nginx
  pullPolicy: IfNotPresent
  tag: ""

service:
  type: ClusterIP
  port: 80

ingress:
  enabled: false
  # ...

autoscaling:
  enabled: false
  # ...

resources: {}
```

Read it like a menu. `replicaCount: 1` — one pod by default. `image.repository: nginx` — this chart runs nginx. `image.tag: ""` — *empty*, which (we'll see) means "fall back to `appVersion` from Chart.yaml." `service.port: 80`. `ingress.enabled: false` and `autoscaling.enabled: false` — features that are *off* unless you turn them on.

Here's the relationship that powers everything: **`values.yaml` holds defaults; anything you pass at install time wins over them.** In Module 1 you ran `--set replicaCount=3` against podinfo — that override beat the chart's default of 1. Same mechanism here. The chart ships opinions; the operator overrides the ones that don't fit. Module 4 is entirely about the layering rules; for now, just hold the idea: *the template reads `.Values`, and `.Values` is "defaults, with your overrides stacked on top."*

---

## Chunk 5 — `templates/`: where values become manifests

This is the engine room. A template is an ordinary Kubernetes manifest with `{{ ... }}` actions punched into it. At render time Helm replaces every action with a real value and hands the resulting plain YAML to Kubernetes.

Open the deployment:

```bash
cat scaffold/templates/deployment.yaml
```

You don't need to absorb all of it — your generated copy may differ slightly by Helm version — but these lines teach the core ideas (excerpted):

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: {{ include "scaffold.fullname" . }}
  labels:
    {{- include "scaffold.labels" . | nindent 4 }}
spec:
  {{- if not .Values.autoscaling.enabled }}
  replicas: {{ .Values.replicaCount }}
  {{- end }}
  ...
  template:
    spec:
      serviceAccountName: {{ include "scaffold.serviceAccountName" . }}
      containers:
        - name: {{ .Chart.Name }}
          image: "{{ .Values.image.repository }}:{{ .Values.image.tag | default .Chart.AppVersion }}"
          imagePullPolicy: {{ .Values.image.pullPolicy }}
          ports:
            - name: http
              containerPort: {{ .Values.service.port }}
```

Three kinds of action are visible, and they're the three you'll write constantly:

**1. Reading values** — `{{ .Values.replicaCount }}`, `{{ .Values.image.repository }}`. The dotted path walks down `values.yaml`. `.Values.image.repository` is the `repository` key under `image`.

**2. Reading built-in objects** — `{{ .Chart.Name }}`, `{{ .Chart.AppVersion }}`. These don't come from `values.yaml`; Helm provides them. More on this in a second.

**3. Calling helpers and functions** — `{{ include "scaffold.fullname" . }}` pulls in a *named template* defined elsewhere; `{{ .Values.image.tag | default .Chart.AppVersion }}` pipes the tag through a `default` function so an empty tag falls back to `appVersion`. (That's why `image.tag: ""` in values is fine — `default` catches it.)

### The built-in objects

Templates can read three families of data. You'll lean on these forever:

- **`.Values`** — everything from `values.yaml` plus the overrides stacked on top. *Your* configuration.
- **`.Chart`** — fields straight from `Chart.yaml`: `.Chart.Name`, `.Chart.Version`, `.Chart.AppVersion`. *Who the chart is.*
- **`.Release`** — facts about *this particular installation*, filled in by Helm at install/render time: `.Release.Name` (the name you chose, like `demo`), `.Release.Namespace`, `.Release.Revision` (which revision number this is), and the booleans `.Release.IsInstall` / `.Release.IsUpgrade`. *This specific release.*

There are a few more you'll meet later — `.Capabilities` (what the cluster can do, Module 10), `.Files` (bundle a non-template file into the chart), `.Template` (info about the file currently rendering) — but `.Values`, `.Chart`, and `.Release` carry the weight.

`.Release` is the key to a mystery from Module 1. Remember podinfo's service was named `demo-web-podinfo`? Open the helper that builds names:

```bash
sed -n '/define "scaffold.fullname"/,/end/p' scaffold/templates/_helpers.tpl
```

It combines `.Release.Name` with the chart name — `printf "%s-%s" .Release.Name $name`. So a release named `demo` of a chart named `scaffold` produces resources named **`demo-scaffold`**. Release name + chart name. That's the convention, and it's why one chart installed under two different release names produces two non-colliding sets of resources — the *one chart, many releases* idea from Module 1, made mechanical.

### The rest of `templates/`, briefly

- **`_helpers.tpl`** — the underscore prefix means "not a manifest, don't try to deploy this." It holds reusable named templates (`scaffold.fullname`, `scaffold.labels`, `scaffold.selectorLabels`, etc.). For now just know they exist and where they live; **Module 6 is dedicated to writing your own.**
- **`service.yaml`, `serviceaccount.yaml`** — same templating ideas, fewer of them. Read them; they'll feel easy now.
- **`ingress.yaml`, `hpa.yaml`** — wrapped in `{{- if .Values.ingress.enabled }}` / `{{- if .Values.autoscaling.enabled }}`. Since both default to `false`, **these templates render to nothing.** A template can produce zero output based on a value — your first glimpse of conditional logic (Module 5).
- **`NOTES.txt`** — the post-install message. *This* is where the `NOTES:` block you saw after installing podinfo came from. It's a template too, so it can print release-specific instructions.
- **`tests/test-connection.yaml`** — a test hook: a throwaway pod that checks the service responds, run on demand by `helm test`. Module 9.

---

## Chunk 6 — `charts/` and `.helmignore`

```bash
ls scaffold/charts/        # empty
cat scaffold/.helmignore   # patterns to exclude when packaging
```

**`charts/`** is where *subcharts* live — other charts this one depends on (a database, a cache). It's empty because the scaffold has no dependencies. In Module 7 we'll declare dependencies in `Chart.yaml` and watch them land here as `.tgz` files.

**`.helmignore`** works exactly like `.gitignore` or `.dockerignore`: when you eventually `helm package` the chart into a shippable `.tgz` (Module 11), anything matching these patterns is left out — editor backups, `.git`, secrets you don't want baked in.

That's the whole anatomy. Now the three commands that turn a chart from text into something you trust.

---

## Chunk 7 — `helm template`: render locally, the most important command in the course

A chart is potential energy — text with holes in it. `helm template` is how you make it kinetic *without touching a cluster*: it stamps the values into the templates and prints the resulting Kubernetes YAML to your screen. No install, no API call, no risk.

> **Predict before you run:** the chart's `replicaCount` default is `1` and its `image.tag` is `""`. In the rendered Deployment, what will the `replicas:` line say, and what will the full `image:` string be?

```bash
helm template demo ./scaffold
```

You get the full set of rendered manifests. Find the Deployment in the output — the interesting lines:

```yaml
# Source: scaffold/templates/deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: demo-scaffold
  ...
spec:
  replicas: 1
  ...
      containers:
        - name: scaffold
          image: "nginx:1.16.0"
```

Everything resolved. `name: demo-scaffold` (release `demo` + chart `scaffold`). `replicas: 1` (the default). `image: "nginx:1.16.0"` — the empty tag fell back through `default` to `appVersion`. Notice the `ingress` and `hpa` templates produced **no output at all** (they're disabled), and there are no errors. *This is exactly what Kubernetes would receive.*

Now feed it an override and watch it flow through — the same `--set` you used on podinfo, but now you can *see* the effect before anything is deployed:

```bash
helm template demo ./scaffold --set replicaCount=4 | grep -A1 'kind: Deployment' -m1
helm template demo ./scaffold --set replicaCount=4 | grep 'replicas:'
```

```
replicas: 4
```

That round-trip — change a value, render, read the YAML — is the tightest feedback loop in Helm. You'll run `helm template` hundreds of times this course. **When something deploys wrong, the first instinct is always: render it and read what Kubernetes actually got.**

**The one caveat:** `helm template` runs entirely on your laptop. It invents a default `.Release` and does **not** contact your cluster, so anything that needs the live cluster — `.Capabilities`, the `lookup` function (Module 10) — comes back empty or default here. For 95% of debugging that doesn't matter. When it does, you reach for the next command.

---

## Chunk 8 — `helm install --dry-run --debug`: render *and* validate

`helm template` renders. `helm install --dry-run` renders **and** runs the result past your cluster's API server to check it's actually valid — without persisting anything. Add `--debug` and Helm also prints the computed values and the would-be release metadata.

```bash
helm install demo ./scaffold --dry-run --debug
```

Trimmed, you get four sections you don't get from `helm template`:

```
NAME: demo
LAST DEPLOYED: ...
NAMESPACE: demo
STATUS: pending-install
REVISION: 1
USER-SUPPLIED VALUES:
{}
COMPUTED VALUES:
autoscaling:
  enabled: false
image:
  repository: nginx
  ...
replicaCount: 1
...
HOOKS:
# Source: scaffold/templates/tests/test-connection.yaml
...
MANIFEST:
# Source: scaffold/templates/serviceaccount.yaml
...
```

The gold here is **`COMPUTED VALUES`** — the *full* merged values after defaults and your overrides are combined. When a deploy behaves oddly and you can't tell which value won, this is the answer. (`USER-SUPPLIED VALUES` shows only what *you* passed; `COMPUTED VALUES` shows the complete picture.)

For a stricter check, add `=server`:

```bash
helm install demo ./scaffold --dry-run=server --debug | head -5
```

Plain `--dry-run` validates client-side against schemas Helm fetched; `--dry-run=server` sends the manifests to the API server's admission and validation path for real — the closest you can get to installing without installing. Use it before any upgrade you're nervous about.

---

## Chunk 9 — `helm lint`: catch structural problems early

`helm template` and `--dry-run` test a chart *with values filled in*. `helm lint` checks the chart's *structure and conventions* — is `Chart.yaml` well-formed, are required fields present, do the templates parse:

```bash
helm lint ./scaffold
```

```
==> Linting ./scaffold
[INFO] Chart.yaml: icon is recommended

1 chart(s) linted, 0 chart(s) failed
```

`[INFO]` is advisory (a chart icon is nice-to-have, not required). `0 chart(s) failed` is the verdict. `helm lint` is what you wire into CI so a malformed chart never merges — we'll do exactly that in Module 12.

You now have three lenses on a chart. They overlap deliberately, and each has a blind spot — which is the whole point of the next chunk.

---

## Chunk 10 — Manufactured failure: the typo that renders `<no value>`

Let's break the chart on purpose and watch each tool's reaction. This teaches what each command *can't* catch — the most useful thing to know about any safety tool.

Edit `scaffold/templates/deployment.yaml` and introduce a one-letter typo in the replicas line — `replicaCount` → `replicaCountt`:

```yaml
  {{- if not .Values.autoscaling.enabled }}
  replicas: {{ .Values.replicaCountt }}
  {{- end }}
```

> **Predict before you run:** `.Values.replicaCountt` doesn't exist. What will the rendered `replicas:` line say — a number, a blank, or an error?

**Tool 1 — render it:**

```bash
helm template demo ./scaffold | grep 'replicas:'
```

```
replicas: <no value>
```

No error. Go's template engine, asked for a key that isn't there, quietly renders the literal text `<no value>`. As far as YAML is concerned `replicas: <no value>` is a perfectly valid line — it's just a *string*. This is the silent-garbage failure mode, and it's exactly why "render and *read*" beats "render and assume." (Remember this `<no value>` behavior — it comes back in Modules 4 and 5, where we learn to defend against it with `default` and `required`.)

**Tool 2 — lint it:**

```bash
helm lint ./scaffold
```

```
1 chart(s) linted, 0 chart(s) failed
```

Lint **passes.** It has no idea `replicas` is supposed to be an integer; the templates parse and the YAML is structurally fine. Lint's blind spot: it doesn't know your *intent*.

**Tool 3 — dry-run it:**

```bash
helm install demo ./scaffold --dry-run
```

```
Error: unable to build kubernetes objects from release manifest: error validating "":
ValidationError(Deployment.spec.replicas): invalid type for ...DeploymentSpec.replicas:
got "string", expected "integer"
```

*There* it is. The moment Helm tries to turn that text into a real Kubernetes object, the schema says "replicas must be an integer, you gave me a string." The bug is caught — on your laptop, in a dry run, with a message that points at the exact field. Nothing reached the cluster.

That's the thesis of this entire module:

> Render locally, then validate locally. The cost of a chart mistake should be an error message in your terminal — never a broken release in a cluster. `helm template` shows you what you built; `--dry-run` proves the cluster would accept it; `lint` guards the structure. Use all three, and know that each one alone has a gap the others cover.

Now fix it — revert `replicaCountt` back to `replicaCount` — and confirm you're clean:

```bash
helm template demo ./scaffold | grep 'replicas:'
```

```
replicas: 1
```

---

## Chunk 11 — Install it for real (and spiral the Module 1 verbs)

The chart renders, validates, and lints. Install it — and notice the new wrinkle: in Module 1 you installed `repo/chart` (from a repository); here you install from a **local directory path**. Charts come from a repo reference, a local folder, or a `.tgz` — all the same `helm install`.

```bash
helm install demo ./scaffold
```

```
NAME: demo
LAST DEPLOYED: ...
NAMESPACE: demo
STATUS: deployed
REVISION: 1
NOTES:
1. Get the application URL by running these commands:
  export POD_NAME=$(kubectl get pods ...)
  kubectl port-forward $POD_NAME 8080:80
```

Those NOTES came from `templates/NOTES.txt` — the file you read in Chunk 5, now rendered for *this* release. Spiral the inspection verbs from Module 1:

```bash
helm list
```

```
NAME	NAMESPACE	REVISION	STATUS  	CHART         	APP VERSION
demo	demo     	1       	deployed	scaffold-0.1.0	1.16.0
```

```bash
helm status demo
kubectl get pods,svc -l app.kubernetes.io/instance=demo
```

> **Predict before you run:** the service is named `demo-scaffold` on port 80. What's the right `port-forward` to reach nginx on your Mac's 8080?

```bash
kubectl port-forward svc/demo-scaffold 8080:80
# another terminal:
curl -s localhost:8080 | head -4
```

```html
<!DOCTYPE html>
<html>
<head>
<title>Welcome to nginx!</title>
```

A working nginx, deployed from a chart you generated, rendered, validated, and installed — and you can name every file that made it happen. `Ctrl+C` the port-forward, then clean up the release (your Flask stack stays untouched):

```bash
helm uninstall demo
helm list
```

You can keep the `scaffold/` folder around as a reference, or delete it — Module 3 starts a fresh chart from scratch for the Flask app.

---

## Chunk 12 — Command cheat sheet

| Goal | Command |
|---|---|
| Generate a complete starter chart | `helm create <name>` |
| See a chart's whole file tree | `find <chart> -type f \| sort` |
| Read the identity card | `cat <chart>/Chart.yaml` |
| Read the default knobs | `cat <chart>/values.yaml` |
| **Render templates locally (no cluster)** | `helm template <release> <chart>` |
| Render with an override | `helm template <release> <chart> --set key=val` |
| Render + validate against the API, show computed values | `helm install <release> <chart> --dry-run --debug` |
| Render + validate server-side | `helm install <release> <chart> --dry-run=server` |
| Static structure/convention checks | `helm lint <chart>` |
| Install from a local directory | `helm install <release> ./<chart>` |
| *(spiral)* List releases | `helm list` |
| *(spiral)* Release status | `helm status <release>` |
| *(spiral)* Reach a Service locally | `kubectl port-forward svc/<name> <local>:<svc>` |
| *(spiral)* Remove a release | `helm uninstall <release>` |

**Built-in objects worth memorizing:** `.Values` (your config), `.Chart` (from `Chart.yaml`: `.Chart.Name`, `.Chart.AppVersion`), `.Release` (this install: `.Release.Name`, `.Release.Namespace`, `.Release.Revision`).

---

## Chunk 13 — Checkpoint challenges

Do these from memory — no scrolling up.

**Challenge A — read a chart cold.** Generate a fresh chart called `probe` (`helm create probe`).
1. From `Chart.yaml` alone, state its chart version and the version of the software it deploys, and explain the difference between those two numbers.
2. Without installing anything, render it and find: the rendered `metadata.name` of the Deployment (for a release you'll call `lab`), and the full `image:` string. Explain where each piece of `lab-probe` and the image tag came from.
3. Name the two templates that render to *nothing* by default, and the one value that controls each.

**Challenge B — the three lenses.** Still on the `probe` chart:
1. Turn the autoscaler on *only at render time* (don't edit the file) and confirm the `hpa.yaml` template now produces output, while the `replicas:` line disappears. (Hint: one `--set`, and recall the `{{- if not .Values.autoscaling.enabled }}` wrapper around replicas.)
2. Run the command that shows you the full *computed* values for an install named `lab`, without creating that install.
3. Run the static structural check on the chart.

**Bonus question (mental model).** In Chunk 10, `helm template` happily printed `replicas: <no value>`, `helm lint` reported zero failures, but `helm install --dry-run` rejected it. Explain *why* each tool behaved the way it did — what each one actually inspects — and from that, state the rule for which command you'd reach for first when (a) a value isn't showing up in your manifests, versus (b) you're about to push an upgrade to a cluster you can't afford to break.

---

*End of Module 1's reference specimen. Next: Module 3 — Helm-ifying the App, where we abandon the generated scaffold, start a clean chart, and turn the real Flask Deployment and Service from Module 1's raw manifests into templated, parameterized resources — and meet our first `nindent` failure in the wild.*
