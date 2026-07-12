# Module 4 — Values Deep Dive: Defaults, Overrides, and Environments

> **Hands-on rule:** type every command. Each block shows the command and what to expect. Your version numbers and line numbers will differ — match the shape, not the digits.
>
> **What this module is:** Values are the whole point of a chart. They're the reason one chart can run your app in dev, staging, and prod without copying a single file. In this module we slow down and get precise about three things people usually just guess at: where values come from, who wins when two sources set the same value, and how to make a chart refuse bad or missing input instead of quietly deploying garbage.
>
> **Starting point:** your `flask` chart from Module 3, with the `demo` release running in the `demo` namespace against the raw Redis and Postgres. If your namespace drifted: `kubectl config set-context --current --namespace=demo`.

---

## Chunk 1 — Why values are worth a whole module

Think about what actually changes between your environments. In dev you want one replica and chatty logs. In prod you want several replicas, tighter resource limits, and a real welcome message. The *app* is identical. Only the settings differ.

Without Helm you'd solve this by copying the manifests into a `dev/` folder and a `prod/` folder and editing each by hand. Two copies to keep in sync, and they always drift.

Values fix this. You write the chart once, list every setting that might change as a value, and then feed different values per environment. One chart, many configs. That's it. Everything in this module is in service of doing that safely.

---

## Chunk 2 — The shape of `values.yaml`

Open your chart's defaults:

```bash
cat flask/values.yaml
```

It's a tree of settings. Some are single values (`replicaCount: 2`), some are groups (`image:` has `repository`, `tag`, `pullPolicy` underneath it), and some are groups inside groups (`config.postgres.host`).

A template reads any setting by walking down that tree with dots. So `image.repository` in the file becomes `.Values.image.repository` in a template. The nesting in the file and the dotted path in the template are the same structure, just written two ways.

Quick way to see the whole tree for any chart, yours or someone else's:

```bash
helm show values ./flask
```

That prints the chart's default values exactly as shipped. It answers the question "what can I configure here?" — the same habit you used on podinfo in Module 1. Skim it and notice: everything the chart lets you change is in this one file.

---

## Chunk 3 — Who wins: the order of precedence

Here's the rule, and it's worth memorizing because it explains almost every "why isn't my setting taking effect?" moment you'll ever have:

> **Values stack from weakest to strongest:**
> 1. The chart's `values.yaml` (the defaults)
> 2. Values files you pass with `-f` (and if you pass several, each later one beats the earlier ones)
> 3. `--set` and `--set-string` on the command line (the strongest)
>
> When two sources set the same key, the stronger one wins. Sources that set *different* keys just add up.

Let's see the two ends of that stack. The default first:

```bash
helm template demo ./flask | grep 'replicas:'
```

```
  replicas: 2
```

That `2` came from `values.yaml`. Now beat it with `--set`, the strongest source:

```bash
helm template demo ./flask --set replicaCount=6 | grep 'replicas:'
```

```
  replicas: 6
```

The default didn't change; the override just outranked it. The middle layer — values files with `-f` — slots between these two, and we'll use it heavily in Chunk 5 once we have some files to pass.

One thing that surprises people, so learn it now: **when a value is a list, a stronger source replaces the whole list. It does not merge item by item.** Maps (groups of keys) merge nicely. Lists get swapped out entirely. If your override "loses" the other items in a list, this is why.

---

## Chunk 4 — Making the chart defend itself: `default` and `required`

Back in Module 2 you saw that a missing value renders the literal text `<no value>`, and nothing stops it. That's a silent bug waiting to happen. Helm gives you two functions to close that gap, and they're opposites:

- **`default`** — "if this value is empty or missing, use this fallback instead." For *optional* settings.
- **`required`** — "if this value is empty or missing, stop and refuse to render, with this message." For settings that *must* be provided.

You already have one `default` in the chart: the image tag falls back to `appVersion`. Let's add one more of each so the difference is concrete. Open `flask/templates/deployment.yaml` and add two entries to the `env:` list, right after the existing ones:

```yaml
            - name: APP_ENV
              value: {{ required "config.environment is required — set it per environment (dev/staging/prod)" .Values.config.environment | quote }}
            - name: LOG_LEVEL
              value: {{ .Values.config.logLevel | default "info" | quote }}
```

Notice we are **not** adding `environment` or `logLevel` to `values.yaml`. That's on purpose. `logLevel` is optional, so leaving it out is fine — `default` will handle it. `environment` is mandatory, so leaving it out should make the chart complain.

> **Predict before you run:** you render the chart with no environment set. `logLevel` has a `default` of `"info"`. `environment` has a `required`. What happens — does it render with some fallback, or does it stop?

```bash
helm template demo ./flask
```

```
Error: execution error at (flask/templates/deployment.yaml:29:22):
config.environment is required — set it per environment (dev/staging/prod)
```

The chart refused to render, and it told you exactly why and where. This is the whole value of `required`: a missing setting becomes a clear error at build time, not a broken pod at 2 a.m. (Compare with the silent `<no value>` from Module 2 — that's what you get *without* this guard.)

Now give it what it wants and confirm both new settings behave:

```bash
helm template demo ./flask --set config.environment=dev | grep -A1 'APP_ENV\|LOG_LEVEL'
```

```yaml
            - name: APP_ENV
              value: "dev"
            - name: LOG_LEVEL
              value: "info"
```

`APP_ENV` is `dev` because you supplied it. `LOG_LEVEL` is `info` because you didn't, and `default` filled it in. That's the pair: `required` for the settings you must not forget, `default` for the ones with a sensible fallback.

---

## Chunk 5 — Real environments: one file per environment

Passing `--set config.environment=dev` on the command line every time is fine for a quick test, but it doesn't scale. Environments have many settings, and you want them written down and version-controlled. That's what values files are for. Create one per environment, next to the chart (not inside it).

**`values-dev.yaml`**

```yaml
config:
  environment: dev
  welcomeMessage: "dev build"
  logLevel: debug

replicaCount: 1

resources:
  requests:
    cpu: 25m
    memory: 32Mi
  limits:
    cpu: 100m
    memory: 64Mi
```

**`values-prod.yaml`**

```yaml
config:
  environment: prod
  welcomeMessage: "welcome"
  logLevel: warning

replicaCount: 3

image:
  tag: "1.0"

resources:
  requests:
    cpu: 100m
    memory: 128Mi
  limits:
    cpu: 500m
    memory: 256Mi
```

Each file only lists what's *different* from the chart defaults. Everything you don't mention (the image repository, the service port, the container port) keeps its default from `values.yaml`. That's the layering doing its job — you never repeat settings that don't change.

Render prod and check a couple of settings landed:

```bash
helm template prod ./flask -f values-prod.yaml | grep -E 'replicas:|APP_ENV' -A1
```

```
  replicas: 3
            - name: APP_ENV
              value: "prod"
```

Now prove the "later file wins" rule. Make a tiny extra file that only bumps the replica count:

**`values-scale.yaml`**

```yaml
replicaCount: 8
```

Pass both files, prod first then scale:

```bash
helm template prod ./flask -f values-prod.yaml -f values-scale.yaml | grep -E 'replicas:|APP_ENV' -A1
```

```
  replicas: 8
            - name: APP_ENV
              value: "prod"
```

`replicaCount` became `8` because `values-scale.yaml` came last and both files set it. But `environment` stayed `prod`, because only `values-prod.yaml` set that — non-overlapping keys just add together. Swap the file order (`-f values-scale.yaml -f values-prod.yaml`) and you'd get `3` back, since prod would now be the later, stronger file. That ordering is the whole trick to layering a shared base file under an environment-specific one.

---

## Chunk 6 — Seeing what actually got applied

Let's stop rendering and actually run the environments. First retire the generic `demo` release from Module 3 — we're switching to proper named environments:

```bash
helm uninstall demo
```

Install dev and prod from their files:

```bash
helm install dev ./flask -f values-dev.yaml
helm install prod ./flask -f values-prod.yaml
helm list
```

```
NAME	NAMESPACE	REVISION	STATUS  	CHART      	APP VERSION
dev 	demo     	1       	deployed	flask-0.1.0	1.0
prod	demo     	1       	deployed	flask-0.1.0	1.0
```

Two environments, one chart, both live. Now, three commands that look similar but answer different questions. Learn which is which — you'll mix them up otherwise:

**"What are the chart's built-in defaults?"**

```bash
helm show values ./flask
```

This reads the chart file. It's the same for everyone, before any install.

**"What did I override for *this release*?"**

```bash
helm get values prod
```

```
USER-SUPPLIED VALUES:
config:
  environment: prod
  logLevel: warning
  welcomeMessage: welcome
image:
  tag: "1.0"
replicaCount: 3
resources:
  ...
```

This shows only what you passed in — basically the contents of `values-prod.yaml`. It's how you check what makes prod different.

**"What's the *complete* effective config for this release, defaults and overrides combined?"**

```bash
helm get values prod --all
```

That prints everything — your overrides *plus* every default you didn't touch (service port, container port, image repository, and so on). This is the one to reach for when a release behaves oddly and you can't tell which value is actually in effect. It's the same information as the `COMPUTED VALUES` block from `--dry-run --debug` in Module 2, but for a release that's already running.

Quick sanity check that the two environments really differ:

```bash
kubectl get pods -l app.kubernetes.io/instance=dev
kubectl get pods -l app.kubernetes.io/instance=prod
```

One pod for dev, three for prod, from the same chart. That's the payoff.

---

## Chunk 7 — Two traps with `--set`

`--set` is handy for quick overrides, but it has two sharp edges that bite everyone once. Better to meet them on purpose.

### Trap 1: commas

`--set` uses commas to separate one setting from the next. So a value that *contains* a comma gets torn in half.

> **Predict before you run:** you try to set a welcome message that has a comma in it. What does Helm do with the part after the comma?

```bash
helm template dev ./flask -f values-dev.yaml --set config.welcomeMessage="Hello, team"
```

```
Error: failed parsing --set data: key " team" has no value
```

Helm read `Hello` as the message, then treated ` team` as the start of a *second* setting — one with no `=`, so it errored. Two ways to fix it. Escape the comma with a backslash:

```bash
helm template dev ./flask -f values-dev.yaml --set 'config.welcomeMessage=Hello\, team' | grep -A1 WELCOME_MESSAGE
```

```yaml
            - name: WELCOME_MESSAGE
              value: "Hello, team"
```

Or, much better, just put it in a values file where commas are ordinary characters. **Rule of thumb: use `--set` for simple, short values. For anything with commas, spaces, or special characters, use a values file.**

### Trap 2: numbers that eat your version tags

This one is nastier because it fails *silently*. YAML reads an unquoted number as a number. A version like `1.10` is not a version to YAML — it's the number one-point-one, and `1.10` and `1.1` are the same number.

Add an unquoted tag to a values file to see it. Temporarily edit `values-prod.yaml` so the image block reads:

```yaml
image:
  tag: 1.10        # no quotes — watch what happens
```

> **Predict before you run:** you asked for tag `1.10`. What tag will actually render into the image string?

```bash
helm template prod ./flask -f values-prod.yaml | grep 'image:'
```

```
          image: "flask-app:1.1"
```

You asked for `1.10` and got `1.1`. YAML dropped the trailing zero because it treated the tag as a number. If `flask-app:1.1` doesn't exist, you'd get an `ImagePullBackOff` and spend an hour wondering why, because your file clearly *says* `1.10`. (The same thing turns `1.0` into `1`.)

The fix is one character: quote it.

```yaml
image:
  tag: "1.10"      # quoted — stays a string
```

```
          image: "flask-app:1.10"
```

On the command line, the equivalent is `--set-string` instead of `--set`. `--set-string image.tag=1.10` forces the value to be treated as text, so it stays `1.10`. **Rule of thumb: always quote version numbers and anything else where the exact characters matter.** Put the `values-prod.yaml` tag back to `"1.0"` (quoted) before moving on.

---

## Chunk 8 — Command cheat sheet

| Goal | Command |
|---|---|
| See a chart's default values | `helm show values ./<chart>` |
| Override one value at install/render | `--set key=value` |
| Force a value to be treated as text | `--set-string key=value` |
| Override many values from a file | `-f values-<env>.yaml` |
| Stack files (later file wins) | `-f base.yaml -f prod.yaml` |
| See what *you* overrode for a release | `helm get values <release>` |
| See the *full* effective config | `helm get values <release> --all` |
| Fallback for an optional value | `{{ .Values.x \| default "y" }}` |
| Refuse to render if a value is missing | `{{ required "message" .Values.x }}` |
| *(spiral)* Render with a file | `helm template <release> ./<chart> -f values-<env>.yaml` |
| *(spiral)* Install with a file | `helm install <release> ./<chart> -f values-<env>.yaml` |

**Precedence, weakest to strongest:** chart `values.yaml` → `-f` files (later beats earlier) → `--set` / `--set-string`. Maps merge; lists get replaced whole.

---

## Chunk 9 — Checkpoint challenges

Do these from memory — no scrolling up.

**Challenge A — predict the winner.** You run:
`helm template prod ./flask -f values-prod.yaml -f values-scale.yaml --set replicaCount=2`
`values-prod.yaml` says `replicaCount: 3`, `values-scale.yaml` says `replicaCount: 8`. Before running it, write down the replica count you expect and *why*. Then run it and check.

**Challenge B — optional vs mandatory.** Add a new setting called `config.timezone`.
1. Make it optional with a sensible fallback of `"UTC"`, wired into the pod as a `TZ` environment variable. Confirm it renders as `UTC` when nobody sets it, and as your value when someone does.
2. Now imagine the timezone were mandatory instead. Write the one-line change that would make the chart refuse to render if it's missing, and describe the exact error a user would see.

**Challenge C — read the effective config.** Install a release called `staging` from a new `values-staging.yaml` (2 replicas, `environment: staging`, `logLevel: info`). Then, using one command, answer: what is the *complete* set of values actually in effect for `staging`, including the defaults you never touched? Which command shows only the three things you overrode, and which shows all of it?

**Challenge D — the silent trap.** A colleague reports that setting `image.tag` to `2.0` in their values file gives them `ImagePullBackOff`, even though an image tagged `2.0` definitely exists. In one sentence, say what almost certainly went wrong, and give them the one-character fix.

**Bonus question (mental model).** You now have `dev` and `prod` running from the same chart with different values. Suppose you delete `values-prod.yaml` from your laptop by accident. Is the running `prod` release affected? Where does Helm actually keep the values that a release is using — and how would you recover the contents of the lost file from the cluster? (Hint: one of the three "what got applied" commands from Chunk 6 is also a backup.)

---

*End of Module 4. You can now drive one chart across as many environments as you like, and make it fail loudly on bad input. Next: Module 5 — Template Language I, where we go past simple value substitution into real logic: pipelines, `if`/`else`, `with`, `range`, and the whitespace controls (`{{-` and `-}}`) that decide whether your YAML comes out clean or full of blank lines.*
