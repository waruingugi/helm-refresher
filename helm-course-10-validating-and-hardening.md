# Module 10 — Validating and Hardening: Schema, Capabilities, and `lookup`

> **Hands-on rule:** type every command. Each block shows the command and what to expect. Your IDs and generated values will differ — match the shape.
>
> **What this module is:** So far the chart trusts whoever installs it to pass sensible values. That's fine when you're the only user. It's not fine for a chart other people — or future-you — will install without reading the source. This module hardens it: we make bad input fail *early and clearly* with a JSON Schema, add template-level guardrails with `fail`, teach the chart to adapt to different clusters with `.Capabilities`, and read live cluster state with `lookup` — including the sharp edge that catches everyone.
>
> **Starting point:** the `dev` release from Module 9 running the full stack in the `demo` namespace.

---

## Chunk 1 — Why validate at all

Think back to the ways bad input has bitten us. In Module 2, a typo rendered `replicas: <no value>` and only failed later, at the Kubernetes API, with a cryptic message. In Module 4, quoting a number turned it into a string and the failure showed up as an `ImagePullBackOff` an hour later. In every case the problem was real but the *feedback was late and unclear*.

A hardened chart flips that around. It checks the values the moment you run `helm install`, `helm upgrade`, or even `helm template`, and if something's wrong it tells you exactly which value and why — before a single resource is created. Two tools do most of the work: a **schema** that describes what valid values look like, and the **`fail`** function for rules a schema can't express.

---

## Chunk 2 — `values.schema.json`

Helm looks for a file called `values.schema.json` at the chart root. If it's there, Helm validates the merged values against it (JSON Schema) on every install, upgrade, template, and lint. Create `flask/values.schema.json`:

```json
{
  "$schema": "https://json-schema.org/draft-07/schema#",
  "type": "object",
  "properties": {
    "replicaCount": {
      "type": "integer",
      "minimum": 1
    },
    "image": {
      "type": "object",
      "properties": {
        "repository": { "type": "string" },
        "pullPolicy": {
          "type": "string",
          "enum": ["Always", "IfNotPresent", "Never"]
        }
      },
      "required": ["repository"]
    },
    "service": {
      "type": "object",
      "properties": {
        "type": {
          "type": "string",
          "enum": ["ClusterIP", "NodePort", "LoadBalancer"]
        },
        "port": { "type": "integer" }
      }
    },
    "config": {
      "type": "object",
      "properties": {
        "environment": {
          "type": "string",
          "enum": ["dev", "staging", "prod"]
        }
      }
    }
  }
}
```

Read it plainly: `replicaCount` must be a whole number that's at least 1; `image.repository` is required and must be a string; `image.pullPolicy`, `service.type`, and `config.environment` must be one of a fixed set of allowed values. The schema describes *shape and allowed values*, not presence of every field — that's still the job of `required` in the template (which we keep for `config.environment`, so absence gets a friendly message and a wrong value gets caught by the enum).

Confirm your valid config still passes:

```bash
helm template dev ./flask -f values-dev.yaml > /dev/null && echo "valid"
```

```
valid
```

---

## Chunk 3 — Manufactured failure: the schema catches bad input

Now feed it bad values and watch it get rejected — early, and with a clear message.

> **Predict before you run:** `config.environment` must be one of `dev`, `staging`, `prod`. What happens if someone sets it to `production`?

```bash
helm template dev ./flask -f values-dev.yaml --set config.environment=production
```

```
Error: values don't meet the specifications of the schema(s) in the following chart(s):
flask:
- config.environment: config.environment must be one of the following: "dev", "staging", "prod"
```

That's a world better than a broken deployment. It names the exact value and lists what's allowed. Now the string-versus-number trap from Module 4 — but this time caught at the door:

```bash
helm template dev ./flask -f values-dev.yaml --set-string replicaCount=3
```

```
Error: values don't meet the specifications of the schema(s) in the following chart(s):
flask:
- replicaCount: Invalid type. Expected: integer, given: string
```

Remember in Module 4 this same mistake sailed through Helm and only blew up at the Kubernetes API with a confusing message? The schema catches it now, immediately, and says precisely what's wrong. That's the whole point of hardening: move failures earlier and make them readable.

---

## Chunk 4 — `helm lint` gets teeth

`helm lint` also runs the schema, so it can catch invalid *defaults* in your own `values.yaml` before you ever install. See it: temporarily set `replicaCount: "two"` (a string) in `flask/values.yaml`, then:

```bash
helm lint ./flask
```

```
==> Linting ./flask
[ERROR] values.yaml: - replicaCount: Invalid type. Expected: integer, given: string

Error: 1 chart(s) linted, 1 chart(s) failed
```

Lint failed on your own defaults. Fix `replicaCount` back to `2`. For CI, add `--strict`, which also turns lint *warnings* into failures so a sloppy chart can't merge:

```bash
helm lint --strict ./flask
```

```
==> Linting ./flask

1 chart(s) linted, 0 chart(s) failed
```

Wire `helm lint --strict` into your pipeline (Module 12) and a chart with a bad schema, a missing required field, or a malformed template never reaches `main`.

---

## Chunk 5 — Guardrails a schema can't express: `fail`

A schema checks each value on its own. It can't express rules that span *several* values, like "if you turn the database off, you must tell me where the external one is." For that, use the `fail` function, which stops rendering with a message you write.

This is a real gap in our chart. From Module 7, `postgres.enabled=false` means "use an external database" — but nothing forces the user to actually provide `config.postgres.host`. If they forget, Flask comes up pointed at a database that doesn't exist. Guard it.

Add a validation helper to `flask/templates/_helpers.tpl`:

```yaml
{{/*
Cross-field guardrails. Rendered for its side effects (fail); produces no output.
*/}}
{{- define "flask.validateValues" -}}
{{- if and (not .Values.postgres.enabled) (not .Values.config.postgres.host) -}}
{{- fail "postgres.enabled is false but config.postgres.host is not set — Flask would have no database. Set config.postgres.host to your external database." -}}
{{- end -}}
{{- end -}}
```

Then call it once, at the very top of `flask/templates/deployment.yaml` (add this as the first line):

```yaml
{{- include "flask.validateValues" . }}
```

It renders nothing normally, but it runs every time — and if the rule is violated, `fail` aborts. Test it:

> **Predict before you run:** you turn off in-cluster Postgres but *don't* give an external host. What happens?

```bash
helm template dev ./flask -f values-dev.yaml --set postgres.enabled=false
```

```
Error: execution error at (flask/templates/deployment.yaml:1:4): postgres.enabled is false
but config.postgres.host is not set — Flask would have no database. Set config.postgres.host
to your external database.
```

Provide the host and it passes:

```bash
helm template dev ./flask -f values-dev.yaml \
  --set postgres.enabled=false --set config.postgres.host=db.example.com > /dev/null && echo "ok"
```

```
ok
```

> **`required` vs `fail`:** `required` guards *one* value being present ("environment must be set"). `fail` handles *any* condition you can write ("this combination of values makes no sense"). Reach for `required` for presence, `fail` for cross-field rules.

---

## Chunk 6 — `.Capabilities`: adapt to the cluster you're on

The same chart often has to run on clusters of different Kubernetes versions, where some resources use different API versions. `.Capabilities` lets a template ask the cluster about itself:

- **`.Capabilities.KubeVersion.Version`** — the cluster's Kubernetes version.
- **`.Capabilities.APIVersions.Has "policy/v1"`** — whether a given API is available.

Let's add a PodDisruptionBudget that picks the right API version for the cluster. Add to `flask/values.yaml`:

```yaml
podDisruptionBudget:
  enabled: false
  minAvailable: 1
```

Create `flask/templates/pdb.yaml`:

```yaml
{{- if .Values.podDisruptionBudget.enabled }}
{{- if .Capabilities.APIVersions.Has "policy/v1" }}
apiVersion: policy/v1
{{- else }}
apiVersion: policy/v1beta1
{{- end }}
kind: PodDisruptionBudget
metadata:
  name: {{ include "flask.fullname" . }}
  labels:
    {{- include "flask.labels" . | nindent 4 }}
spec:
  minAvailable: {{ .Values.podDisruptionBudget.minAvailable }}
  selector:
    matchLabels:
      {{- include "flask.selectorLabels" . | nindent 6 }}
{{- end }}
```

Render it and see which API version it chose:

```bash
helm template dev ./flask -f values-dev.yaml --set podDisruptionBudget.enabled=true \
  | grep -A1 'kind: PodDisruptionBudget'
```

```
apiVersion: policy/v1
kind: PodDisruptionBudget
```

On a modern cluster it picked `policy/v1`; on an old one the template would fall to `policy/v1beta1`. One chart, correct on both.

**One caveat that connects to the next chunk:** `helm template` doesn't contact your cluster, so `.Capabilities` uses Helm's built-in *defaults*, not your real cluster. During a real `helm install` it uses the actual cluster's capabilities. You can simulate a specific cluster while rendering with `--kube-version` and `--api-versions`:

```bash
helm template dev ./flask -f values-dev.yaml --set podDisruptionBudget.enabled=true \
  --api-versions "policy/v1beta1" | grep 'apiVersion: policy'
```

```
apiVersion: policy/v1beta1
```

Forcing the available APIs made the template take the other branch — proof the logic works.

---

## Chunk 7 — `lookup`: reading live cluster state (and its sharp edge)

`lookup` fetches an actual object from the cluster at render time. Its signature is `lookup "<apiVersion>" "<kind>" "<namespace>" "<name>"`, and it returns the object as a dictionary, or empty if it's not there. The classic use is generating a password once and then *reusing* it on every later upgrade, so you don't reset your database password every time you deploy.

Rewrite the Postgres subchart's secret to do exactly that. Replace `subcharts/postgres/templates/secret.yaml` with:

```yaml
{{- $secretName := printf "%s-postgres" .Release.Name -}}
{{- $existing := lookup "v1" "Secret" .Release.Namespace $secretName -}}
apiVersion: v1
kind: Secret
metadata:
  name: {{ $secretName }}
type: Opaque
data:
  {{- if $existing }}
  password: {{ index $existing.data "password" }}
  {{- else if .Values.auth.password }}
  password: {{ .Values.auth.password | b64enc }}
  {{- else }}
  password: {{ randAlphaNum 20 | b64enc }}
  {{- end }}
```

The logic: if a Secret already exists, reuse its (already base64-encoded) password; otherwise use a provided `auth.password`; otherwise generate a random one. On a real upgrade, `lookup` finds the existing Secret and keeps the password stable — Postgres never gets locked out by a changed password. Rebuild the dependency and upgrade to pick it up:

```bash
helm dependency update ./flask
helm upgrade dev ./flask -f values-dev.yaml --set replicaCount=3
```

The upgrade succeeds and, because `lookup` found the existing `dev-postgres` Secret, the password is unchanged — nothing breaks.

Now the sharp edge, which is the manufactured failure for this module. Render the chart with the fixed password removed, so the `randAlphaNum` branch is in play:

> **Predict before you run:** `helm template` doesn't contact the cluster. So what does `lookup` return during a template, and which branch runs? Run it twice and compare the password.

```bash
helm template dev ./flask -f values-dev.yaml --set postgres.auth.password=null \
  | grep -A2 'kind: Secret'
helm template dev ./flask -f values-dev.yaml --set postgres.auth.password=null \
  | grep -A2 'kind: Secret'
```

```
kind: Secret
...
  password: N2xQ...        # first run
...
  password: aVr9...        # second run — DIFFERENT
```

Two renders, two *different* passwords. Here's why: `helm template` (and plain `helm install --dry-run`) never talk to the cluster, so `lookup` always returns **empty** there. With no existing Secret found and no fixed password, the template falls to `randAlphaNum` — and generates a fresh one every single time. The render is non-deterministic and doesn't reflect what a real install would do.

> **The lesson about `lookup`:** it only works when Helm is actually connected to the cluster — a real `helm install`/`helm upgrade`, or `helm install --dry-run=server`. During `helm template` or plain `--dry-run` it silently returns empty. So a chart that leans on `lookup` behaves differently when rendered than when installed, which makes it harder to test and reason about. Use `lookup` sparingly, for genuine "reuse what's already there" cases, and always write the empty-result branch so it does something sane.

---

## Chunk 8 — Cheat sheet

| Goal | How |
|---|---|
| Validate values by shape/type | `values.schema.json` at the chart root |
| Restrict a value to a set | `"enum": ["a","b","c"]` in the schema |
| Require a field to exist (shape) | `"required": ["repository"]` in the schema |
| Require a value present (friendly msg) | `{{ required "msg" .Values.x }}` |
| Enforce a cross-field rule | `{{ if COND }}{{ fail "msg" }}{{ end }}` |
| Fail lint on warnings (CI) | `helm lint --strict ./<chart>` |
| Cluster's Kubernetes version | `.Capabilities.KubeVersion.Version` |
| Is an API available? | `.Capabilities.APIVersions.Has "policy/v1"` |
| Simulate a cluster while rendering | `--kube-version` / `--api-versions` |
| Read a live cluster object | `lookup "v1" "Secret" "<ns>" "<name>"` |
| Base64 / random helpers | `b64enc` · `randAlphaNum 20` |

**Remember:** schema and `fail` move failures *earlier and clearer*. `.Capabilities` and `lookup` need the real cluster — both fall back to defaults or empty during `helm template`, so test them with a real install or `--dry-run=server`.

---

## Chunk 9 — Checkpoint challenges

Do these from memory — no scrolling up.

**Challenge A — write a schema rule.** Add a schema rule so `service.port` must be an integer between 1 and 65535, and `image.pullPolicy` (if set) must be one of the three valid policies. Then trigger each with a `--set` and read the rejection message.

**Challenge B — schema or fail?** For each rule, say whether you'd use the schema or `fail`, and why: (1) `replicaCount` must be at least 1; (2) if `service.type` is `LoadBalancer`, the user must also set `service.loadBalancerClass`; (3) `config.environment` must be `dev`, `staging`, or `prod`.

**Challenge C — the render/install mismatch.** A colleague's chart uses `lookup` to reuse an existing TLS Secret. Their `helm template` output looks wrong (empty cert), so they think the chart is broken — but it installs fine. Explain what's happening in one or two sentences, and tell them the one flag that would let them preview it correctly.

**Challenge D — cluster-aware rendering.** You need an Ingress that uses `networking.k8s.io/v1` on clusters 1.19+ and `networking.k8s.io/v1beta1` on older ones. Sketch the `if` using `.Capabilities.APIVersions.Has`, and explain how you'd render-test *both* branches on your single Docker Desktop cluster without actually having an old cluster.

**Bonus question (mental model).** Your Postgres Secret now does "reuse if it exists, else generate." Trace it across three events: a fresh `helm install`, a later `helm upgrade`, and a `helm template` run in a CI pipeline. What password value appears (or gets generated) in each case, and why is the CI `helm template` result both different every time *and* harmless to the real running database? Tie your answer to *when* `lookup` can see the cluster.

---

*End of Module 10. The chart now defends itself: bad values are rejected early and clearly, guardrails catch nonsensical combinations, and it adapts to the cluster it lands on. Next: Module 11 — Packaging and Distribution, where we stop installing from a local folder and turn the chart into a shippable artifact: `helm package`, the real meaning of chart version vs appVersion, pushing to and pulling from an OCI registry, and signing a chart so others can verify it.*
