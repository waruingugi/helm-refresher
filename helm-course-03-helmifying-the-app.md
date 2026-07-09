# Module 3 — Helm-ifying the App: Templating the Flask Deployment

> **Hands-on rule:** type every command. Every code block shows the command *and* what to expect. Version numbers, IDs, and line numbers in the expected output will differ from yours — match the *shape*.
>
> **What this module is:** the pivot. Modules 1 and 2 made you a fluent *reader* of charts. Now you become an *author*. We take the real Flask Deployment and Service from Module 1's raw manifests and turn them into a templated, parameterized chart — built by hand, file by file, so you see there's nothing magic about a chart: it's a directory with a few files in it. By the end you'll have replaced raw `kubectl apply` management of the web tier with a proper Helm release, and you'll have met the single most common Helm authoring bug — a missing `nindent` — on purpose.
>
> **Prerequisite state:** your Module 1 stack should still be running in the `demo` namespace (`kubectl get pods` should show `flask`, `redis`, `postgres`). If your context namespace drifted, reset it: `kubectl config set-context --current --namespace=demo`.

---

## Chunk 1 — The plan: what we chart, and what we leave alone

Right now the web tier is managed by `k8s/flask.yaml` — a hand-written Deployment and Service you `kubectl apply`. We're going to **adopt Helm for that service**: pull it out of raw-manifest land and into a chart, so it gains the identity, knobs, and history that Module 1 showed Helm provides.

What we are deliberately **not** charting today:

- **Redis and Postgres** stay as raw manifests for now. They're the backing services; the web tier connects to them over their Services (`redis`, `postgres`). They become proper Helm *dependencies* in Module 7 — that's a big enough topic to earn its own module.
- **The ConfigMap and Secret** also stay raw for now. The chart will read its plain configuration from *values* (the Helm-native way) and reference the existing `app-secret` for the database password. Making the chart own its own Secret is a later refinement.

Why start with just the web tier? Because it's the piece that *changes* — new image versions, more replicas, tweaked config. The data stores sit still. You always Helm-ify the thing you redeploy most first. And a single Deployment + Service is exactly enough surface to learn every core authoring move without drowning.

---

## Chunk 2 — Build the chart skeleton by hand

In Module 2 you let `helm create` generate everything. This time you'll make the files yourself — it's the fastest way to internalize that *a chart is just a directory*. Create the structure:

```bash
mkdir -p flask/templates
```

Create **`flask/Chart.yaml`** — the identity card:

```yaml
apiVersion: v2
name: flask
description: The Flask web tier of the demo app
type: application
version: 0.1.0
appVersion: "1.0"
```

Two deliberate choices here. The chart `name` is `flask`, not `flask-deployment` or `flask-chart` — a chart describes an *application*, and Kubernetes will append the resource kind itself; doubling it up (`flask-deployment-deployment`) is noise. And `appVersion: "1.0"` matches the image tag you built in Module 1 (`flask-app:1.0`). That alignment isn't cosmetic — we're about to wire the image tag *and* the app's `/version` endpoint to read from `appVersion`, so bumping one number drives everything. (That's the seed of Module 8's upgrade story.)

Create **`flask/values.yaml`** — the knobs and their defaults:

```yaml
replicaCount: 2

image:
  repository: flask-app
  tag: ""              # empty -> falls back to .Chart.AppVersion
  pullPolicy: IfNotPresent

service:
  type: ClusterIP
  port: 8080

containerPort: 5000

config:
  welcomeMessage: "Hello from the Helm-managed Flask chart"
  redisHost: redis
  postgres:
    host: postgres
    db: appdb
    user: appuser
    passwordSecret: app-secret   # the Secret created back in Module 1

resources:
  requests:
    cpu: 50m
    memory: 64Mi
  limits:
    cpu: 250m
    memory: 128Mi
```

Read this as the contract the chart offers the world: *here is everything you're allowed to change, and here's what you get if you change nothing.* Every one of these keys will be reachable from a template as `.Values.<path>`. Now let's write the templates that consume them.

---

## Chunk 3 — The first template: parameterizing the Deployment

Here's the move at the heart of this module. We take the raw Flask Deployment from Module 1 — where every value was baked in — and replace each baked-in value with an action that reads from `.Values`, `.Release`, or `.Chart`.

Create **`flask/templates/deployment.yaml`**:

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: {{ .Release.Name }}-{{ .Chart.Name }}
  labels:
    app.kubernetes.io/name: {{ .Chart.Name }}
    app.kubernetes.io/instance: {{ .Release.Name }}
    app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
    app.kubernetes.io/managed-by: {{ .Release.Service }}
    helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
spec:
  replicas: {{ .Values.replicaCount }}
  selector:
    matchLabels:
      app.kubernetes.io/name: {{ .Chart.Name }}
      app.kubernetes.io/instance: {{ .Release.Name }}
  template:
    metadata:
      labels:
        app.kubernetes.io/name: {{ .Chart.Name }}
        app.kubernetes.io/instance: {{ .Release.Name }}
    spec:
      containers:
        - name: {{ .Chart.Name }}
          image: "{{ .Values.image.repository }}:{{ .Values.image.tag | default .Chart.AppVersion }}"
          imagePullPolicy: {{ .Values.image.pullPolicy }}
          ports:
            - name: http
              containerPort: {{ .Values.containerPort }}
          env:
            - name: APP_VERSION
              value: {{ .Chart.AppVersion | quote }}
            - name: WELCOME_MESSAGE
              value: {{ .Values.config.welcomeMessage | quote }}
            - name: REDIS_HOST
              value: {{ .Values.config.redisHost | quote }}
            - name: POSTGRES_HOST
              value: {{ .Values.config.postgres.host | quote }}
            - name: POSTGRES_DB
              value: {{ .Values.config.postgres.db | quote }}
            - name: POSTGRES_USER
              value: {{ .Values.config.postgres.user | quote }}
            - name: POSTGRES_PASSWORD
              valueFrom:
                secretKeyRef:
                  name: {{ .Values.config.postgres.passwordSecret }}
                  key: POSTGRES_PASSWORD
          readinessProbe:
            httpGet:
              path: /healthz
              port: http
          resources:
            {{- toYaml .Values.resources | nindent 12 }}
```

Walk the substitutions, because each one is a pattern you'll reuse forever:

- **`name: {{ .Release.Name }}-{{ .Chart.Name }}`** — the resource name is now *computed*. Install this chart as release `demo` and you get `demo-flask`; install it again as `staging` and you get `staging-flask`, with no collision. This is the *one chart, many releases* idea made mechanical (and it's the same `release-chart` pattern you traced through `_helpers.tpl` in Module 2 — we're writing the simple version by hand for now).
- **`image: "{{ .Values.image.repository }}:{{ .Values.image.tag | default .Chart.AppVersion }}"`** — two values plus a pipeline. The `| default .Chart.AppVersion` means an empty `image.tag` falls back to `appVersion` (`"1.0"`), so the rendered image is `flask-app:1.0`. Change `appVersion` and the image tag follows.
- **`env:` driven by values** — in Module 1 these came from a ConfigMap. Here they're chart values rendered straight into the Deployment. Both are legitimate; values are the Helm-native way for non-secret config. Note every string value is piped through **`| quote`** — that wraps it in quotes so a value like `Hello from...` (with spaces) can't confuse the YAML parser. Quoting templated strings is a habit; we'll see *exactly* what goes wrong without it in Module 5.
- **`POSTGRES_PASSWORD` via `secretKeyRef`** — the password is the one thing that does *not* go in values. Secrets don't belong in a values file (it's plain text in your repo). So the chart references the `app-secret` Secret that already lives in the namespace. The Secret name is itself a value (`passwordSecret`), so it's swappable per environment.

Two things on that template are worth their own chunks: the block of `app.kubernetes.io/*` labels, and that last `nindent` line. Let's take them in turn.

---

## Chunk 4 — The standard label set (and why the selector is different)

You'll see those `app.kubernetes.io/*` labels on essentially every well-made chart. They're the Kubernetes community's *recommended* label set — a shared vocabulary so that humans, `kubectl`, dashboards, and Helm itself can all reason about "what is this resource and where did it come from." What each one means:

- **`app.kubernetes.io/name: flask`** — *what* this is (the chart name). Stable forever.
- **`app.kubernetes.io/instance: demo`** — *which install* it belongs to (the release name). This is what lets two releases of the same chart coexist without their resources getting confused.
- **`app.kubernetes.io/version: "1.0"`** — the app version, for information.
- **`app.kubernetes.io/managed-by: Helm`** — who's in charge (`.Release.Service` renders to `Helm`). This is part of how `helm uninstall` knows which resources are its to delete.
- **`helm.sh/chart: flask-0.1.0`** — chart name + chart version, for traceability back to the exact package.

Now look carefully: the full label set appears in `metadata.labels`, but the **selector** (`spec.selector.matchLabels`) and the pod template labels use only *two* of them — `name` and `instance`. That is not laziness. It's a rule with teeth:

> **A Deployment's selector is immutable.** Once created, you cannot change `spec.selector.matchLabels`. So it must contain only labels that never change for the life of a release. `name` and `instance` are stable. But `version` changes on *every upgrade* — if you put `app.kubernetes.io/version` in the selector, your first `helm upgrade` to a new app version would try to mutate an immutable field, and Kubernetes would reject the whole release with `field is immutable`.

That's why the convention splits the labels in two: a rich set for *all* metadata, and a minimal stable subset for *selectors*. (You met an immutable-field wall in Kubernetes before — a Service's `clusterIP`. Same principle, different field.) Get this wrong and the failure doesn't show up until an upgrade weeks later, which is exactly the kind of trap worth learning before you ever hit it.

One more thing you can't help but notice: those `name`/`instance` lines are written out **four times** across the Deployment (metadata, selector, pod template) and they'll appear again in the Service. That repetition is a real smell — copy-paste a label and forget one spot, and your selector silently matches nothing. We're tolerating it *on purpose* right now, because the fix — named template helpers — is the whole of Module 6. Feel the annoyance; it's motivation.

---

## Chunk 5 — `nindent`, and the failure every Helm author hits once

That final line of the Deployment is doing something new:

```yaml
          resources:
            {{- toYaml .Values.resources | nindent 12 }}
```

`.Values.resources` is a *nested block* (requests and limits), not a single string. `toYaml` turns that block back into YAML text. But text dropped into a template doesn't know how far to indent itself — and YAML lives and dies by indentation. That's what `nindent` fixes:

> **`nindent N`** does two things: it prepends a **n**ewline, then **indent**s every line of the block by `N` spaces. The leading newline is the part people forget — it's what pushes the block down onto its own lines *under* the `resources:` key instead of gluing the first line onto it.

The `{{-` at the start chomps the whitespace before the action so we don't get a stray blank line. `12` is the ind: `resources:` sits at 10 spaces, its contents need 12.

Let's prove we understand it by breaking it. Edit the line to drop the `nindent` entirely:

```yaml
          resources:
            {{ toYaml .Values.resources }}
```

> **Predict before you run:** `toYaml` will emit a six-line block (`requests:` … `limits:` …). Only the first line sits where the template action is; the rest carry only `toYaml`'s own indentation. What do you think `helm template` will say?

```bash
helm template demo ./flask
```

```
Error: YAML parse error on flask/templates/deployment.yaml: error converting YAML to JSON:
yaml: line 41: did not find expected key
```

There it is — the chart won't even render. The first line of the block landed at column 12, but the next lines fell back to column 0–2, so `limits:` ended up looking like a brand-new top-level key in the middle of a Deployment. YAML's structure collapsed and the parser gave up. (Your line number will differ.)

This is *the* Helm authoring bug — far and away the most common one — and now you can read it on sight: **"did not find expected key" + a templated block = an indentation problem, almost always a missing or wrong `nindent`.** Put it back:

```yaml
          resources:
            {{- toYaml .Values.resources | nindent 12 }}
```

And confirm it renders clean (we'll do the full render in Chunk 7).

---

## Chunk 6 — The Service template

The Service is the easy one — fewer moving parts, same ideas. Create **`flask/templates/service.yaml`**:

```yaml
apiVersion: v1
kind: Service
metadata:
  name: {{ .Release.Name }}-{{ .Chart.Name }}
  labels:
    app.kubernetes.io/name: {{ .Chart.Name }}
    app.kubernetes.io/instance: {{ .Release.Name }}
    app.kubernetes.io/managed-by: {{ .Release.Service }}
    helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
spec:
  type: {{ .Values.service.type }}
  selector:
    app.kubernetes.io/name: {{ .Chart.Name }}
    app.kubernetes.io/instance: {{ .Release.Name }}
  ports:
    - port: {{ .Values.service.port }}
      targetPort: http
      protocol: TCP
      name: http
```

The one detail worth pausing on: **`targetPort: http`**. Instead of repeating the number `5000`, the Service points at the *named* port `http` we defined on the container. Now if you ever change `containerPort`, you change it in one place and the Service follows. The Service's selector uses the same stable `name`/`instance` pair as the Deployment — that's the wire that connects them; get those two labels out of sync between Deployment pods and Service selector and traffic goes nowhere.

---

## Chunk 7 — Render and lint (spiraling Module 2)

You wrote it; now look at what it actually produces, the same way you'd inspect any chart. Render it locally first:

```bash
helm template demo ./flask
```

The Deployment comes out fully resolved — the lines that matter:

```yaml
metadata:
  name: demo-flask
  labels:
    app.kubernetes.io/name: flask
    app.kubernetes.io/instance: demo
    app.kubernetes.io/version: "1.0"
    app.kubernetes.io/managed-by: Helm
    helm.sh/chart: flask-0.1.0
spec:
  replicas: 2
  ...
      containers:
        - name: flask
          image: "flask-app:1.0"
          ...
          resources:
            requests:
              cpu: 50m
              memory: 64Mi
            limits:
              cpu: 250m
              memory: 128Mi
```

Everything resolved: `demo-flask` (release + chart), `flask-app:1.0` (tag from `appVersion`), and the `resources` block sitting at the correct indentation thanks to `nindent 12`. Now the structural check:

```bash
helm lint ./flask
```

```
==> Linting ./flask
[INFO] Chart.yaml: icon is recommended

1 chart(s) linted, 0 chart(s) failed
```

Clean. Renders correctly, passes lint — exactly the two-lens habit from Module 2, now applied to a chart you wrote.

---

## Chunk 8 — Swap raw management for the chart

Time to actually adopt Helm. First, retire the raw web tier — we're handing its job to the chart. (Redis, Postgres, the ConfigMap, and the Secret stay; only `flask` is being replaced.)

```bash
kubectl delete deployment flask
kubectl delete service flask
```

> **Predict before you run:** you're about to `helm install demo ./flask`. The chart references the `app-secret` Secret for the DB password. That Secret still exists from Module 1 — so will the install succeed and the pods reach `Running`, or fail?

```bash
helm install demo ./flask
```

```
NAME: demo
LAST DEPLOYED: ...
NAMESPACE: demo
STATUS: deployed
REVISION: 1
```

No `NOTES:` block this time — we didn't write a `templates/NOTES.txt`. (We add one, with real access instructions, in Module 9.) Spiral the inspection verbs:

```bash
helm list
```

```
NAME	NAMESPACE	REVISION	STATUS  	CHART      	APP VERSION
demo	demo     	1       	deployed	flask-0.1.0	1.0
```

```bash
kubectl get pods -l app.kubernetes.io/instance=demo
```

```
NAME                          READY   STATUS    RESTARTS   AGE
demo-flask-6c8b9f7d5-4xn2k    1/1     Running   0          20s
demo-flask-6c8b9f7d5-r9plt    1/1     Running   0          20s
```

Two pods, selected cleanly by the `instance=demo` label. Now prove the whole chain still works — the chart-managed Flask talking to the still-raw Redis and Postgres:

```bash
kubectl port-forward svc/demo-flask 8080:8080
# second terminal:
curl -s localhost:8080/ ; echo
curl -s localhost:8080/version ; echo
```

```json
{"db_visits":1,"message":"Hello from the Helm-managed Flask chart","redis_hits":1,"version":"1.0"}
{"version":"1.0"}
```

The web tier is now a Helm release — it has identity (`helm list`), and the `/version` endpoint reports `1.0`, which traced from `appVersion` → the `APP_VERSION` env var. Hold that thread: in Module 8 we'll bump `appVersion`, rebuild the image, and watch `/version` flip — *that's* how we'll see an upgrade with our own eyes. `Ctrl+C` the port-forward when done.

---

## Chunk 9 — The payoff: one chart, many configs

The whole reason we templated this is so the *same chart* can produce *different* deployments without editing a single template. Prove it — render with overrides (no install needed to see it work):

```bash
helm template demo ./flask --set replicaCount=5 --set config.welcomeMessage="staging build" \
  | grep -E 'replicas:|WELCOME_MESSAGE' -A0
```

```
  replicas: 5
            - name: WELCOME_MESSAGE
```

```bash
helm template demo ./flask --set config.welcomeMessage="staging build" \
  | grep -A1 WELCOME_MESSAGE
```

```yaml
            - name: WELCOME_MESSAGE
              value: "staging build"
```

Five replicas and a different welcome message, from the identical chart — the override beat the `values.yaml` default, exactly as `--set` beat podinfo's defaults in Module 1. You've now *built* the machine that makes that possible.

A natural question: how do you apply that change to the **running** `demo` release, not just render it? That's `helm upgrade`, and it deserves real care — revisions, rollback, atomic failures — so it's the whole of Module 8. And the precedence rules (what wins when a values file, a `--set`, and a default all touch the same key) are the whole of Module 4, which is next. For now, the win is this: *your raw Flask manifests are gone, and the web tier is a parameterized, versioned, install-and-uninstall-by-name Helm release.* Leave it running — Module 4 builds straight on top of it.

---

## Chunk 10 — Command cheat sheet

| Goal | Command |
|---|---|
| Make a chart skeleton by hand | `mkdir -p <chart>/templates` + create `Chart.yaml`, `values.yaml` |
| Compute a resource name in a template | `{{ .Release.Name }}-{{ .Chart.Name }}` |
| Read a nested value | `{{ .Values.config.postgres.host }}` |
| Provide a fallback | `{{ .Values.image.tag \| default .Chart.AppVersion }}` |
| Safely quote a string value | `{{ .Values.config.welcomeMessage \| quote }}` |
| Inject a nested block at the right indent | `{{- toYaml .Values.resources \| nindent 12 }}` |
| Pull a password from an existing Secret | `valueFrom: { secretKeyRef: { name: ..., key: ... } }` |
| *(spiral)* Render locally | `helm template <release> ./<chart>` |
| *(spiral)* Render with overrides | `helm template <release> ./<chart> --set key=val` |
| *(spiral)* Structural check | `helm lint ./<chart>` |
| *(spiral)* Install from a local path | `helm install <release> ./<chart>` |
| *(spiral)* List / status / uninstall | `helm list` · `helm status <r>` · `helm uninstall <r>` |

**The standard label set:** `app.kubernetes.io/name` (chart name), `/instance` (release name), `/version` (appVersion), `/managed-by` (Helm), `helm.sh/chart` (chart-version). **Selectors use only `name` + `instance`** — never `version`, because selectors are immutable.

---

## Chunk 11 — Checkpoint challenges

Do these from memory — no scrolling up.

**Challenge A — author from scratch.** Without copying the files above, recreate the `flask` chart's Deployment from memory enough to answer:
1. Write the line that names the Deployment so that release `prod` yields a resource called `prod-flask`.
2. Write the `image:` line so an empty `image.tag` falls back to the chart's `appVersion`.
3. Render the chart for a release named `prod` with three replicas, *without installing*, and confirm both the replica count and the rendered Deployment name in the output.

**Challenge B — the immutability trap.** A teammate "tidied up" the chart by adding `app.kubernetes.io/version` into `spec.selector.matchLabels` so the selector "matches the version too."
1. Explain, in one sentence, what will break and *when* (not at install — be specific).
2. Reproduce the spirit of it: add `version` to the pod template labels and selector, render, install as a new release `lab`, then change `appVersion` in `Chart.yaml` and try to `helm upgrade lab ./flask` (you'll meet `helm upgrade` properly in Module 8 — here just observe the error). What field does Kubernetes complain is immutable?
3. Revert, and state the rule about which labels are safe in a selector.

**Challenge C — break and read.** Reintroduce the Chunk 5 failure: change `| nindent 12` to `| nindent 4` on the `resources` line (this time *wrong* indent, not missing). Render it. Does it fail the same way, a different way, or render "successfully" but wrong? Explain what `nindent 4` actually produced and why YAML did or didn't accept it. Then fix it.

**Bonus question (mental model).** You replaced the raw `flask` Deployment and Service with a release named `demo`, but left Redis and Postgres as raw manifests in the same namespace — and the app still works end to end. In terms of *what Helm tracks*, what would `helm uninstall demo` remove, and what would it leave behind? Use that to explain why, in Module 7, pulling Redis and Postgres *into* the chart as dependencies is a meaningfully different thing than just having them running nearby.

---

*End of Module 3. The web tier is now your own chart — parameterized, labeled, and installed as a release. Next: Module 4 — Values Deep Dive, where we stop hand-waving about "overrides win" and pin down the exact precedence of defaults vs. values files vs. `--set`, build real dev/staging/prod value sets, and weaponize the `default` and `required` functions against the `<no value>` ghost from Module 2.*
