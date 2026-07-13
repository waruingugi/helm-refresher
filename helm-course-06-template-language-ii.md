# Module 6 — Template Language II: Named Templates, Helpers, and Staying DRY

> **Hands-on rule:** type every command. Each block shows the command and what to expect. Your line numbers will differ — match the shape.
>
> **What this module is:** Your chart works, but it repeats itself. The same block of labels is copy-pasted several times, and the name expression `{{ .Release.Name }}-{{ .Chart.Name }}` shows up again and again. Copy-paste like that is a slow-motion bug: change a label in four places, forget the fifth, and your Service quietly stops matching your pods. The fix is *named templates* — reusable snippets you define once and pull in wherever you need them. By the end you'll understand exactly why the helpers `helm create` generated back in Module 2 look the way they do, because you'll have written the same ones yourself.
>
> **Starting point:** the `flask` chart from Module 5, with the running `dev` and `prod` releases.

---

## Chunk 1 — Count the repetition

Look at your `deployment.yaml` and `service.yaml` and count how many times these two lines appear:

```yaml
app.kubernetes.io/name: {{ .Chart.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
```

They're in the Deployment's top labels, its selector, its pod template labels, and again in the Service's labels and selector. That's five copies of the same idea, spread across two files. And the full label set (with version, managed-by, and the chart label) is written out twice.

The danger isn't the typing. It's that these copies have to *stay in agreement*. The Service's selector must match the Deployment's pod labels exactly, or traffic goes nowhere — and nothing warns you if they drift apart. The moment a chart repeats a block more than once, it's time to define it in one place.

---

## Chunk 2 — Named templates and the `_helpers.tpl` file

A **named template** is a reusable chunk of template you give a name to, then pull in wherever you want. You declare one with `define`:

```yaml
{{- define "flask.greeting" -}}
Hello from {{ .Chart.Name }}
{{- end }}
```

By convention, all of a chart's named templates live in a file called `templates/_helpers.tpl`. Two things about that name:

- The **underscore** matters. When Helm looks through `templates/` for manifests to install, it skips any file whose name starts with `_` (or `.`). So `_helpers.tpl` holds reusable pieces without Helm ever trying to deploy it as a Kubernetes object.
- The template **names are global** across the whole chart — and, importantly, across any subcharts too (that's Module 7). If two charts both defined a template called `labels`, they'd collide. That's why every name is prefixed with the chart name, like `flask.labels`. Get in the habit now; it saves you real pain later.

Let's build the helpers our chart needs, starting with names.

---

## Chunk 3 — The name helpers

Create `flask/templates/_helpers.tpl` and add two helpers. The first gives the chart's name, with a way for users to override it:

```yaml
{{/*
The app name. Defaults to the chart name, overridable via nameOverride.
*/}}
{{- define "flask.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}
```

The second builds the full resource name — the `demo-flask` pattern you've been writing by hand:

```yaml
{{/*
The full resource name: "<release>-<name>", with overrides and a 63-char cap.
*/}}
{{- define "flask.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}
```

That looks like a lot, but it's just handling the edge cases you'd eventually hit by hand:

- If the user set `fullnameOverride`, use it exactly.
- Otherwise combine the release name and the app name — *unless* the release name already contains the app name (so `helm install flask ./flask` gives you `flask`, not the silly `flask-flask`).
- `trunc 63` keeps it under Kubernetes' 63-character name limit, and `trimSuffix "-"` cleans up a trailing dash if the truncation left one.

Add the two override knobs to the top of `values.yaml` so those references resolve:

```yaml
nameOverride: ""
fullnameOverride: ""
```

Comments in templates use `{{/* ... */}}` and render to nothing — use them to explain what each helper is for.

---

## Chunk 4 — `include` vs `template`, learned the hard way

Before we write the label helpers, we need to settle which command actually *uses* a named template, because there are two and only one of them is the right habit.

Let's write the labels helper and try to use it. Add this to `_helpers.tpl`:

```yaml
{{- define "flask.labels" -}}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
app.kubernetes.io/name: {{ include "flask.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}
```

Now try to use it in the Deployment with the `template` command. Change the metadata block to:

```yaml
metadata:
  name: {{ include "flask.fullname" . }}
  labels:
    {{ template "flask.labels" . }}
```

> **Predict before you run:** the labels helper produces five lines. It sits at 4 spaces of indentation in the file. Do you think all five lines end up at 4 spaces, or just the first?

```bash
helm template dev ./flask -f values-dev.yaml
```

```
Error: YAML parse error on flask/templates/deployment.yaml: error converting YAML to JSON:
yaml: line 8: mapping values are not allowed in this context
```

Here's what went wrong. `template` drops the helper's output into the document as-is, starting right where the action is. So the *first* line picked up the 4 spaces of indentation from the file, but the other four lines came out at column 0 — as if they were brand-new top-level keys. The YAML fell apart.

The obvious instinct is to pipe the output through `nindent` to fix the indentation. **You can't.** `template` is a statement that writes directly to the document; it doesn't hand you back anything to pipe. This is the whole reason `include` exists:

> **`template "name" .`** writes the helper's output straight into the document. You can't do anything to it.
> **`include "name" .`** *returns* the helper's output as a string, so you can pipe it — through `nindent`, `quote`, `indent`, whatever.

Since you almost always need to indent a helper's output, **use `include`, basically always.** Fix the metadata block:

```yaml
metadata:
  name: {{ include "flask.fullname" . }}
  labels:
    {{- include "flask.labels" . | nindent 4 }}
```

```bash
helm template dev ./flask -f values-dev.yaml | grep -A5 'labels:' | head -6
```

```yaml
  labels:
    helm.sh/chart: flask-0.1.0
    app.kubernetes.io/name: flask
    app.kubernetes.io/instance: dev
    app.kubernetes.io/version: "1.0"
    app.kubernetes.io/managed-by: Helm
```

All five lines indented to 4 spaces, because `include` gave us a string and `nindent 4` indented the whole thing. That's the pattern you'll write hundreds of times: `{{- include "some.helper" . | nindent N }}`.

---

## Chunk 5 — Finish the helpers, then refactor the manifests

We need one more helper: the selector labels — the small, stable subset (name and instance only) that goes in selectors, exactly as we discussed in Module 3. And it's cleaner to have the full labels helper *reuse* it, so there's only one place that defines "name and instance." Replace your `flask.labels` and add `flask.selectorLabels` so `_helpers.tpl` reads like this:

```yaml
{{/*
The app name. Defaults to the chart name, overridable via nameOverride.
*/}}
{{- define "flask.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
The full resource name: "<release>-<name>", with overrides and a 63-char cap.
*/}}
{{- define "flask.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{/*
The helm.sh/chart label value.
*/}}
{{- define "flask.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Selector labels: the small, stable subset that goes in selectors.
*/}}
{{- define "flask.selectorLabels" -}}
app.kubernetes.io/name: {{ include "flask.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/*
The full label set. Reuses selectorLabels so "name/instance" lives in one place.
*/}}
{{- define "flask.labels" -}}
helm.sh/chart: {{ include "flask.chart" . }}
{{ include "flask.selectorLabels" . }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}
```

Notice `flask.labels` calls `include "flask.selectorLabels"` inside itself. Helpers can use other helpers, so the name-and-instance pair is now defined in exactly one spot. Change it once, and every label block and selector updates together.

Now refactor both manifests to use the helpers. Here's the complete `flask/templates/deployment.yaml` (full file):

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: {{ include "flask.fullname" . }}
  labels:
    {{- include "flask.labels" . | nindent 4 }}
spec:
  replicas: {{ .Values.replicaCount }}
  selector:
    matchLabels:
      {{- include "flask.selectorLabels" . | nindent 6 }}
  template:
    metadata:
      {{- with .Values.podAnnotations }}
      annotations:
        {{- toYaml . | nindent 8 }}
        deployed-by: {{ $.Release.Service }}
      {{- end }}
      labels:
        {{- include "flask.labels" . | nindent 8 }}
        {{- if eq .Values.config.environment "prod" }}
        criticality: high
        {{- end }}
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
            - name: APP_ENV
              value: {{ required "config.environment is required — set it per environment (dev/staging/prod)" .Values.config.environment | quote }}
            - name: LOG_LEVEL
              value: {{ .Values.config.logLevel | default "info" | quote }}
            {{- if .Values.debug }}
            - name: FLASK_DEBUG
              value: "1"
            {{- end }}
            {{- range $key, $value := .Values.extraEnv }}
            - name: {{ $key }}
              value: {{ $value | quote }}
            {{- end }}
          readinessProbe:
            httpGet:
              path: /healthz
              port: http
          {{- if .Values.resources }}
          resources:
            {{- toYaml .Values.resources | nindent 12 }}
          {{- end }}
```

And the complete `flask/templates/service.yaml` (full file):

```yaml
apiVersion: v1
kind: Service
metadata:
  name: {{ include "flask.fullname" . }}
  labels:
    {{- include "flask.labels" . | nindent 4 }}
spec:
  type: {{ .Values.service.type }}
  selector:
    {{- include "flask.selectorLabels" . | nindent 4 }}
  ports:
    - port: {{ .Values.service.port }}
      targetPort: http
      protocol: TCP
      name: http
```

The manifests are now much shorter and, more to the point, they have **no copied label blocks left**. Confirm the refactor didn't change the actual output — it should render exactly what it did before, just written better:

```bash
helm template dev ./flask -f values-dev.yaml | grep -A5 'kind: Service' -A20 | grep -A3 selector:
helm lint ./flask
```

The Service selector still shows `name: flask` and `instance: dev`, matching the pod labels, and lint passes. Same result, one source of truth.

---

## Chunk 6 — Passing scope to a helper

Every time you called a helper you passed `.` at the end: `include "flask.labels" .`. That `.` is the context the helper runs with — it's how the helper can reach `.Release`, `.Chart`, and `.Values`. If you forget it (or pass the wrong thing), the helper can't see those, and your labels come out blank or error.

This connects straight to the scope lesson from Module 5. Inside a `with` or a `range`, `.` has *changed* — it points at the loop item, not the chart root. So if you call a helper inside one of those and pass `.`, the helper gets the wrong context. The fix is the same `$`:

```yaml
{{- range .Values.someList }}
  labels:
    {{- include "flask.labels" $ | nindent 4 }}   # pass $, not . — the helper needs the root
{{- end }}
```

The rule is short: **a helper almost always wants the chart root, so pass it `.` normally, and pass it `$` whenever you're inside a `with` or `range`.**

---

## Chunk 7 — `tpl`: when a value is itself a template

Sometimes you want users to put template syntax *inside a value*. For example, someone might want a welcome message that includes the release name:

```yaml
config:
  welcomeMessage: "Hello from {{ .Release.Name }}"
```

By default that won't work the way they hope. Helm renders your *templates*, but it treats the *values* as plain text — so it would print the literal string `Hello from {{ .Release.Name }}`, braces and all. The `tpl` function fixes that: it takes a string and renders it as a template, right now.

Update the `WELCOME_MESSAGE` line in your Deployment to run the value through `tpl`:

```yaml
            - name: WELCOME_MESSAGE
              value: {{ tpl .Values.config.welcomeMessage . | quote }}
```

`tpl` needs two things: the string to render, and the context to render it with (`.` — the root, so it can see `.Release`). Try it:

```bash
helm template dev ./flask -f values-dev.yaml \
  --set config.welcomeMessage='Hello from {{ .Release.Name }}' | grep -A1 WELCOME_MESSAGE
```

```yaml
            - name: WELCOME_MESSAGE
              value: "Hello from dev"
```

The value resolved to the release name. This is genuinely useful for things like ingress hostnames (`"{{ .Release.Name }}.example.com"`) or any config where the operator needs to reference release-specific values. One caution: because `tpl` really does render the string, a broken template *in a value* becomes a render error — so only use it where you actually want that power.

---

## Chunk 8 — Full circle: the scaffold helpers now make sense

Back in Module 2, `helm create` generated a `_helpers.tpl` full of things like `scaffold.fullname`, `scaffold.labels`, and `scaffold.selectorLabels`, and we said "don't worry about these yet." Go look at that generated file again if you kept it:

```bash
cat scaffold/templates/_helpers.tpl   # if you still have it
```

You'll recognize every helper in it — because you just wrote the same ones. The `fullname` with its override logic and 63-character cap, the `labels` that reuses `selectorLabels`, the `chart` label helper: that's the community-standard set, and it's standard precisely because it solves the repetition and immutability problems you've now hit yourself. From here on, when you `helm create` a chart or read someone else's, `_helpers.tpl` is no longer a mystery — it's the first file you'll read to understand how a chart names and labels things.

---

## Chunk 9 — Cheat sheet

| Goal | Syntax |
|---|---|
| Define a named template | `{{- define "chart.thing" -}} ... {{- end }}` |
| Use a helper (and indent its output) | `{{- include "chart.thing" . \| nindent N }}` |
| A template comment (renders nothing) | `{{/* explanation */}}` |
| Standard name helper | `include "chart.name" .` |
| Standard full-name helper | `include "chart.fullname" .` |
| Full label block | `include "chart.labels" .` |
| Selector-only labels | `include "chart.selectorLabels" .` |
| Pass the root scope from inside with/range | `include "chart.thing" $` |
| Render a value that contains template syntax | `{{ tpl .Values.someString . }}` |

**Rules to keep:** use `include`, not `template` (only `include` can be piped). Prefix helper names with the chart name (names are global, even across subcharts). Define shared blocks once and have other helpers reuse them.

---

## Chunk 10 — Checkpoint challenges

Do these from memory — no scrolling up.

**Challenge A — spot the wrong command.** A chart has `labels:` followed by `{{ template "app.labels" . }}` and it fails to install with a YAML error. In one sentence, say what's wrong and write the corrected line. Then explain, in one more sentence, why you can't fix it by adding `| nindent 4` to the `template` version.

**Challenge B — add a helper.** Add a named template `flask.image` that builds the full image string (`repository:tag`, with the `tag`-defaults-to-`appVersion` logic). Use it in the Deployment in place of the inline expression, and confirm the rendered image is unchanged.

**Challenge C — the scope catch.** You add a `range` loop that stamps `flask.labels` onto each item, and you write `include "flask.labels" .`. The labels render with an empty name and instance. Explain why, and give the fix.

**Challenge D — a template inside a value.** A user sets `config.welcomeMessage: "Serving {{ .Chart.Name }} v{{ .Chart.AppVersion }}"`. With your Chunk 7 change in place, what exact string renders? What would render *without* `tpl`?

**Bonus question (mental model).** You moved the name-and-instance pair into `flask.selectorLabels`, and `flask.labels` now calls it. Suppose next month you rename `app.kubernetes.io/instance` to something else across the whole chart. With the helpers in place, how many lines do you edit — and how many would you have had to edit in the Module 5 version of the chart? Use that to explain, in your own words, what "DRY" is actually buying you here beyond less typing.

---

*End of Module 6. Your chart is now clean, DRY, and readable — a solid foundation. Next: Module 7 — Adding Redis and Postgres, where the whole stack finally comes back together. We stop treating the data stores as raw manifests running nearby and pull them into the chart as real dependencies, learning `dependencies` in `Chart.yaml`, `helm dependency update`, subchart values, global values, and how to switch a dependency on or off per environment.*
