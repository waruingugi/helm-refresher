# Module 5 — Template Language I: Functions, Pipelines, and Flow Control

> **Hands-on rule:** type every command. Each block shows the command and what to expect. Your line numbers and IDs will differ — match the shape.
>
> **What this module is:** So far your templates just plug values into fixed spots. Real charts do more than that. They turn features on and off, behave differently per environment, and loop over lists the user provides. That needs logic: pipelines, `if`/`else`, `with`, `range`, and the whitespace controls that keep the output clean. We'll add several of these features to the Flask chart, one at a time, and hit the two mistakes that trip up everyone: losing track of scope inside a `with` block, and forgetting the whitespace markers.
>
> **Starting point:** the `flask` chart with the fixes from Module 4 (`WELCOME_MESSAGE` reads `.Values.config.welcomeMessage`, `APP_ENV` uses `required`, `LOG_LEVEL` uses `default`). The `dev` and `prod` releases are running.

---

## Chunk 1 — What's actually running your templates

When Helm renders a chart, it runs your files through Go's template engine, plus an extra library of helper functions called **Sprig**, plus a few functions Helm adds itself (like `toYaml`). You don't need to memorize where each function comes from. Just know: everything inside `{{ }}` is a small program, and you have a large toolbox of functions to call.

Two things are always true about that toolbox:

- **Functions are called by name, then arguments, with spaces** — not with parentheses and commas like most languages. So it's `default "info" .Values.x`, not `default(.Values.x, "info")`.
- **Comparisons and logic are functions too.** There's no `==` or `&&`. You write `eq a b` and `and x y`.

That second point catches everyone at first, so keep it in mind as we go.

---

## Chunk 2 — Pipelines and the functions you'll use most

You've already been writing pipelines: `{{ .Values.x | default "y" | quote }}`. Here's the rule that makes them readable.

> **The `|` takes the thing on its left and hands it to the function on its right as that function's *last* argument.**

So `.Values.x | default "info"` is the same as `default "info" .Values.x`. And chaining them:

```
.Values.config.logLevel | default "info" | quote
```

reads left to right as: take `logLevel`, run it through `default "info"`, then run that result through `quote`. Same as `quote (default "info" .Values.config.logLevel)`, but far easier on the eyes. Pipelines are just left-to-right function chaining.

A short list of functions worth knowing now. You'll meet more as you need them:

- **`default X`** — use `X` if the piped value is empty. (Module 4.)
- **`quote`** — wrap the value in double quotes. (Module 4.)
- **`upper`, `lower`, `title`** — change case.
- **`trimSuffix "-"`, `trimPrefix`, `trunc 63`** — trim and shorten strings (used constantly in name helpers to stay under Kubernetes' 63-character limit).
- **`printf "%s-%s" a b`** — build a string from parts. For example, `printf "%s-%s" .Release.Name .Chart.Name` is the tidy way to write the `demo-flask` name you've been building with a literal `-`.
- **`toYaml`** — turn a values block back into YAML text. (Module 3, with `nindent`.)
- **`nindent N` / `indent N`** — indent a block. `nindent` adds a leading newline; `indent` doesn't. (Module 3.)

Everything below combines these with flow control.

---

## Chunk 3 — `if` / `else` and comparisons

Let's add a real conditional. We'll tag prod deployments as high-criticality with an extra label, and leave other environments alone. Open `flask/templates/deployment.yaml` and change the pod template labels to this:

```yaml
      labels:
        app.kubernetes.io/name: {{ .Chart.Name }}
        app.kubernetes.io/instance: {{ .Release.Name }}
        {{- if eq .Values.config.environment "prod" }}
        criticality: high
        {{- end }}
```

`if` runs the block between it and `end` only when the condition is true. The condition here is `eq .Values.config.environment "prod"` — the function `eq` returns true when its two arguments are equal. (Ignore the `{{-` dashes for one more chunk; that's next.)

Render both environments and compare:

```bash
helm template prod ./flask -f values-prod.yaml | grep -A3 'labels:' | head -5
```

```yaml
      labels:
        app.kubernetes.io/name: flask
        app.kubernetes.io/instance: prod
        criticality: high
```

```bash
helm template dev ./flask -f values-dev.yaml | grep -A3 'labels:' | head -5
```

```yaml
      labels:
        app.kubernetes.io/name: flask
        app.kubernetes.io/instance: dev
```

Same chart, same template, different output based on a value. The prod render got the extra label; dev didn't.

The comparison and logic functions you'll reach for:

- **`eq a b`**, **`ne a b`** — equal, not equal.
- **`lt`, `le`, `gt`, `ge`** — less than, less-or-equal, greater than, greater-or-equal (for numbers).
- **`and x y`**, **`or x y`**, **`not x`** — combine conditions.

You nest them the same function-first way. "Prod and debug is on" is `and (eq .Values.config.environment "prod") .Values.debug`. The parentheses group a function call so its result becomes one argument. And `if`/`else if`/`else` works as you'd expect:

```yaml
{{- if eq .Values.config.environment "prod" }}
# prod stuff
{{- else if eq .Values.config.environment "staging" }}
# staging stuff
{{- else }}
# everything else
{{- end }}
```

---

## Chunk 4 — Whitespace control: the `{{-` and `-}}` markers

Now those dashes. A template action like `{{ if ... }}` produces no visible output, but the *line it sits on* — the indentation before it and the newline after it — is still there. Skip whitespace control and your conditionals leave blank lines all over the output.

See it. Temporarily remove the dashes from the block you just wrote:

```yaml
        {{ if eq .Values.config.environment "prod" }}
        criticality: high
        {{ end }}
```

Render dev (where the condition is false) and make the whitespace visible with `cat -A`, which marks line endings with `$`:

```bash
helm template dev ./flask -f values-dev.yaml | grep -A4 'instance: dev' | cat -A
```

```
        app.kubernetes.io/instance: dev$
        $
        $
    spec:$
```

Those two `        $` lines are blank lines made of 8 spaces each — the leftovers from the `{{ if }}` and `{{ end }}` lines. The condition was false, so nothing useful rendered, but the empty lines stayed.

Here's what the dashes do:

> **`{{-` trims all whitespace *before* the action, including the newline on the line above it. `-}}` trims all whitespace *after* it. Put the dash on the side you want cleaned up.**

Put the dashes back:

```yaml
        {{- if eq .Values.config.environment "prod" }}
        criticality: high
        {{- end }}
```

Render dev again and the blank lines are gone. The `{{-` on each control line pulls the line up, so a false condition leaves no trace.

Two things to remember:

- **Put `{{-` on your `if`, `else`, `end`, `with`, and `range` lines almost every time.** Those are the lines that would otherwise leave blanks.
- Blank lines are often *tolerated* by YAML, so a missing dash frequently renders "successfully" but dirty. It becomes a real, fatal error when the stray whitespace lands real content at the wrong indentation — which is exactly the "broken indentation" failure you already met in Module 3 with a wrong `nindent`. Same family of bug: whitespace you didn't control.

---

## Chunk 5 — Truthiness (and the trap that ruins your day)

`if` needs to decide true or false, and Helm has specific rules for what counts as "empty" (false):

> **These are false:** `false`, `0`, an empty string `""`, an empty list `[]`, an empty map `{}`, and `nil` (missing). **Everything else is true.**

Let's use that to make the `resources` block optional. Wrap it so an empty `resources` produces nothing at all:

```yaml
          {{- if .Values.resources }}
          resources:
            {{- toYaml .Values.resources | nindent 12 }}
          {{- end }}
```

Now a user who sets `resources: {}` gets no resources block instead of an empty broken one, because an empty map is false. With your normal values (which do set resources), it renders as before.

Now the trap, and it is a genuinely nasty one. Add a debug toggle. First add `debug: false` to `values.yaml`, then add this to the `env:` list in the Deployment:

```yaml
            {{- if .Values.debug }}
            - name: FLASK_DEBUG
              value: "1"
            {{- end }}
```

Turn it on with a real boolean and it works as expected:

```bash
helm template dev ./flask -f values-dev.yaml --set debug=true | grep FLASK_DEBUG
```

```
            - name: FLASK_DEBUG
```

Off with a real boolean, it disappears:

```bash
helm template dev ./flask -f values-dev.yaml --set debug=false | grep FLASK_DEBUG
# (no output — correct)
```

> **Predict before you run:** now set debug to the *string* `"false"` instead of the boolean. `--set-string` forces it to be text. Will the `FLASK_DEBUG` block appear or not?

```bash
helm template dev ./flask -f values-dev.yaml --set-string debug=false | grep FLASK_DEBUG
```

```
            - name: FLASK_DEBUG
```

It appeared. This surprises everyone: the string `"false"` is **true**, because it's a non-empty string, and non-empty strings are true. The word inside doesn't matter. This is why quoting a boolean in a values file (`debug: "false"`) silently breaks the toggle — it turns your `false` into a truthy string. **Booleans go in unquoted.** (The same trap turns `"0"` truthy.)

---

## Chunk 6 — `with`: narrow the scope, and the trap that comes with it

`with` does two jobs at once: it acts like an `if` (skips the block if the value is empty), and inside the block it changes what `.` means so you don't repeat a long path.

Let's add optional pod annotations. Add `podAnnotations: {}` to `values.yaml`, then put this just above the pod `labels:`:

```yaml
    metadata:
      {{- with .Values.podAnnotations }}
      annotations:
        {{- toYaml . | nindent 8 }}
      {{- end }}
      labels:
```

Read it: if `podAnnotations` is empty, the whole block is skipped (no empty `annotations:` key). If it has something, we render the `annotations:` key and dump the map with `toYaml .`. Notice the `.` — inside `with`, `.` is now the annotations map, not the chart root. That's the convenience: you write `toYaml .` instead of `toYaml .Values.podAnnotations`.

Try it with an annotation supplied on the fly:

```bash
helm template dev ./flask -f values-dev.yaml --set podAnnotations.team=payments | grep -A2 annotations:
```

```yaml
      annotations:
        team: payments
```

Now the trap. Say you also want to stamp on a `deployed-by` annotation using `.Release.Service`. The obvious thing is to add it inside the `with` block:

```yaml
      {{- with .Values.podAnnotations }}
      annotations:
        {{- toYaml . | nindent 8 }}
        deployed-by: {{ .Release.Service }}
      {{- end }}
```

> **Predict before you run:** inside the `with`, `.` is the annotations map. What happens when you ask that map for `.Release.Service`?

```bash
helm template dev ./flask -f values-dev.yaml --set podAnnotations.team=payments
```

```
Error: template: flask/templates/deployment.yaml:20:34: executing "flask/templates/deployment.yaml"
at <.Release.Service>: nil pointer evaluating interface {}.Service
```

It broke. Inside the `with`, `.` no longer points at the chart root, so `.Release` doesn't exist there. The fix is `$`, which **always** points at the root context no matter how deep you are:

```yaml
        deployed-by: {{ $.Release.Service }}
```

```bash
helm template dev ./flask -f values-dev.yaml --set podAnnotations.team=payments | grep -A3 annotations:
```

```yaml
      annotations:
        team: payments
        deployed-by: Helm
```

> **Remember this:** inside `with` (and `range`, next), `.` changes. If you need something from the root — `.Release`, `.Chart`, `.Values` — reach for it with `$` instead.

---

## Chunk 7 — `range`: loop over lists and maps

`range` repeats a block once per item. It's how you let users pass a variable number of things.

Let's let users add arbitrary extra environment variables. Add `extraEnv: {}` to `values.yaml`, then append this to the `env:` list:

```yaml
            {{- range $key, $value := .Values.extraEnv }}
            - name: {{ $key }}
              value: {{ $value | quote }}
            {{- end }}
```

Over a map, `range $key, $value := ...` gives you both the key and the value each time round. Try it:

```bash
helm template dev ./flask -f values-dev.yaml \
  --set extraEnv.FEATURE_X=on --set extraEnv.REGION=eu | grep -A1 'FEATURE_X\|REGION'
```

```yaml
            - name: FEATURE_X
              value: "on"
            - name: REGION
              value: "eu"
```

Two env vars from two supplied values, with no change to the template. If `extraEnv` is empty, the loop runs zero times and adds nothing.

`range` also loops over plain lists, where you get the index and the item:

```yaml
{{- range $index, $item := .Values.someList }}
- {{ $item }}
{{- end }}
```

And the same scope rule from `with` applies: **inside `range`, `.` is the current item**, so if you need the chart root use `$`. That's why we wrote `$key` and `$value` as named variables — it sidesteps the confusion entirely and is the style most charts use.

---

## Chunk 8 — The full template, and a look at the result

You made a lot of edits. Here's the complete `flask/templates/deployment.yaml` so you have the whole thing in one place (full file, not a diff):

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
      {{- with .Values.podAnnotations }}
      annotations:
        {{- toYaml . | nindent 8 }}
        deployed-by: {{ $.Release.Service }}
      {{- end }}
      labels:
        app.kubernetes.io/name: {{ .Chart.Name }}
        app.kubernetes.io/instance: {{ .Release.Name }}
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

And the complete `flask/values.yaml` with the new keys added:

```yaml
replicaCount: 2

image:
  repository: flask-app
  tag: ""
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
    passwordSecret: app-secret

debug: false

podAnnotations: {}

extraEnv: {}

resources:
  requests:
    cpu: 50m
    memory: 64Mi
  limits:
    cpu: 250m
    memory: 128Mi
```

Do a final clean render of each environment to confirm everything holds together and the logic differs where it should:

```bash
helm template prod ./flask -f values-prod.yaml | grep -E 'criticality|LOG_LEVEL' -A1
helm template dev  ./flask -f values-dev.yaml  | grep -E 'criticality|LOG_LEVEL' -A1
helm lint ./flask
```

Prod shows `criticality: high` and a `warning` log level; dev has no criticality label and a `debug` log level; lint passes. (Applying these template changes to your *running* `dev` and `prod` releases is a `helm upgrade` — that's Module 8. For now, rendering proves the logic.)

---

## Chunk 9 — Command and syntax cheat sheet

| Goal | Syntax |
|---|---|
| Chain functions left to right | `{{ .Values.x \| default "y" \| quote }}` |
| Build a string | `{{ printf "%s-%s" .Release.Name .Chart.Name }}` |
| Run a block only if true | `{{- if COND }} ... {{- end }}` |
| Two-way / multi-way branch | `{{- if C }}...{{- else if D }}...{{- else }}...{{- end }}` |
| Equal / not equal | `eq a b` · `ne a b` |
| Numeric compare | `lt` `le` `gt` `ge` |
| Combine conditions | `and x y` · `or x y` · `not x` |
| Trim whitespace before / after | `{{-` · `-}}` |
| Scope into a value (skips if empty) | `{{- with .Values.foo }} ... {{- end }}` |
| Loop a map | `{{- range $k, $v := .Values.foo }} ... {{- end }}` |
| Loop a list | `{{- range $i, $item := .Values.list }} ... {{- end }}` |
| Reach the root from inside with/range | `$` (e.g. `$.Release.Name`, `$.Values.x`) |

**Truthiness:** false, `0`, `""`, `[]`, `{}`, `nil` are false; everything else (including the string `"false"`) is true.
**Scope:** `with` and `range` change what `.` means. Use `$` for the root.

---

## Chunk 10 — Checkpoint challenges

Do these from memory — no scrolling up.

**Challenge A — read a pipeline out loud.** Without running it, rewrite `{{ .Values.name | default "app" | upper | trunc 10 }}` as plain nested function calls, and say what it produces if `name` is unset. Then say what it produces if `name` is `"my-long-service-name"`.

**Challenge B — a conditional with logic.** Add an env var `EXTRA_LOGGING` set to `"1"`, but only when the environment is `prod` **and** `debug` is on. Write the block. Then render prod with `--set debug=true` and with debug off, and confirm it appears only in the first case. (Hint: `and` with a grouped `eq`.)

**Challenge C — the scope trap, on purpose.** Inside a `{{- with .Values.podAnnotations }}` block, add an annotation `chart-version` whose value is the chart's version. First write it the wrong way (using `.Chart.Version` directly) and render it with an annotation set — capture the error. Then fix it and explain in one sentence why the first version failed and what `$` did.

**Challenge D — the boolean that lies.** A teammate's values file has `debug: "true"` (quoted) for dev and `debug: "false"` (quoted) for prod, and reports that debug mode is on in *both* environments. Explain exactly why, and give the one-character-per-line fix.

**Bonus question (mental model).** You wrapped `resources` in `{{- if .Values.resources }}`. Someone sets `resources: {}` in their values file to "clear" the resources. Walk through what the truthiness rule does with an empty map, what the rendered Deployment looks like as a result, and whether that's the behavior you'd want. Then contrast: what would happen instead if you'd used `{{- with .Values.resources }}` — and why `with` and `if .Values.x` behave the same way for an empty value here.

---

*End of Module 5. Your chart now has real logic — it turns features on and off, adapts per environment, and loops over user-supplied lists. But look back at that template: the standard label block is still copy-pasted in several places, and it'll be copy-pasted again in the Service. Next: Module 6 — Template Language II, where we pull all that repetition into named templates in `_helpers.tpl`, finally understand the helpers `helm create` generated back in Module 2, and use `include` and `tpl` to keep the whole chart DRY.*
