# Module 7 — Adding Redis and Postgres: Subcharts and Dependencies

> **Hands-on rule:** type every command. Each block shows the command and what to expect. Your IDs and line numbers will differ — match the shape.
>
> **What this module is:** The whole stack comes back together. Since Module 3, Redis and Postgres have been running as raw manifests off to the side while we built the Flask chart. Now we pull them *into* the chart as real dependencies, so one `helm install` brings up the entire app — web, cache, and database — as a single release you can version, upgrade, and roll back as a unit. Along the way you'll learn how one chart depends on another, how to configure a dependency, how to share values across the whole thing, and how to switch a dependency on or off per environment.
>
> **Starting point:** the `flask` chart from Module 6, with `dev` and `prod` releases running and the raw Redis/Postgres/Secret from Module 1 still in the `demo` namespace.

---

## Chunk 1 — Build your own, or depend on someone else's?

The first question isn't technical, it's a judgment call: should you *write* a Redis and Postgres chart, or *reuse* one someone else maintains?

For real production work, the answer is almost always **reuse**. A good community Postgres chart handles backups, replication, TLS, metrics, upgrade safety, and a hundred edge cases you don't want to own. Rewriting that yourself is a job you'll regret. So in a real project you'd add a maintained chart (the best-known ones come from Bitnami) as a dependency and configure it.

> **A note on Bitnami:** through 2025 Bitnami changed how its images are distributed, and some pinned image versions moved to a separate `bitnamilegacy` location. If you add a Bitnami chart and hit `ImagePullBackOff`, that's why — check Bitnami's current docs (or search) for the right image settings. The *dependency mechanics* you learn here are identical no matter whose chart you depend on, so this doesn't change what you're learning.

For this course we'll do something slightly different, and on purpose: we'll write our **own** tiny Redis and Postgres charts. Two reasons. First, it's completely reliable — they use the same plain `redis:7-alpine` and `postgres:16-alpine` images you already pulled in Module 1, so nothing can fail on an image download. Second, and more important, it teaches you what a subchart actually *is*:

> **A subchart is just a chart that lives inside another chart.** Nothing more. Everything you learned about writing the Flask chart applies to writing a Redis chart. "Depending on" a chart simply means "having a copy of it in your `charts/` folder," and Helm's dependency commands are the tools that put it there.

At the end I'll show you exactly how you'd swap in a Bitnami chart instead. The wiring is the same.

---

## Chunk 2 — Write the two subcharts

Keep the subcharts *outside* the Flask chart for now, in a sibling folder — Helm's dependency step will copy them in. Your layout will look like this:

```
helm-refresher/
├── flask/            (the parent chart)
└── subcharts/
    ├── postgres/
    └── redis/
```

Create the folders:

```bash
mkdir -p subcharts/postgres/templates subcharts/redis/templates
```

**The Postgres subchart.** `subcharts/postgres/Chart.yaml`:

```yaml
apiVersion: v2
name: postgres
description: Minimal in-cluster Postgres for the demo app
type: application
version: 0.1.0
appVersion: "16"
```

`subcharts/postgres/values.yaml`:

```yaml
image:
  repository: postgres
  tag: "16-alpine"

auth:
  password: changeme

# defaults; the parent chart will override these via global values
global:
  postgres:
    database: appdb
    username: appuser
```

`subcharts/postgres/templates/secret.yaml` — the database password lives in a Secret this chart owns (so Flask no longer needs the hand-made one from Module 1):

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: {{ .Release.Name }}-postgres
type: Opaque
stringData:
  password: {{ .Values.auth.password | quote }}
```

`subcharts/postgres/templates/deployment.yaml`:

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: {{ .Release.Name }}-postgres
  labels:
    app.kubernetes.io/name: postgres
    app.kubernetes.io/instance: {{ .Release.Name }}
spec:
  replicas: 1
  selector:
    matchLabels:
      app.kubernetes.io/name: postgres
      app.kubernetes.io/instance: {{ .Release.Name }}
  template:
    metadata:
      labels:
        app.kubernetes.io/name: postgres
        app.kubernetes.io/instance: {{ .Release.Name }}
    spec:
      containers:
        - name: postgres
          image: "{{ .Values.image.repository }}:{{ .Values.image.tag }}"
          ports:
            - containerPort: 5432
          env:
            - name: POSTGRES_DB
              value: {{ .Values.global.postgres.database | quote }}
            - name: POSTGRES_USER
              value: {{ .Values.global.postgres.username | quote }}
            - name: POSTGRES_PASSWORD
              valueFrom:
                secretKeyRef:
                  name: {{ .Release.Name }}-postgres
                  key: password
```

`subcharts/postgres/templates/service.yaml`:

```yaml
apiVersion: v1
kind: Service
metadata:
  name: {{ .Release.Name }}-postgres
  labels:
    app.kubernetes.io/name: postgres
    app.kubernetes.io/instance: {{ .Release.Name }}
spec:
  selector:
    app.kubernetes.io/name: postgres
    app.kubernetes.io/instance: {{ .Release.Name }}
  ports:
    - port: 5432
      targetPort: 5432
```

**The Redis subchart** is thinner — no auth, no secret. `subcharts/redis/Chart.yaml`:

```yaml
apiVersion: v2
name: redis
description: Minimal in-cluster Redis for the demo app
type: application
version: 0.1.0
appVersion: "7"
```

`subcharts/redis/values.yaml`:

```yaml
image:
  repository: redis
  tag: "7-alpine"
```

`subcharts/redis/templates/deployment.yaml`:

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: {{ .Release.Name }}-redis
  labels:
    app.kubernetes.io/name: redis
    app.kubernetes.io/instance: {{ .Release.Name }}
spec:
  replicas: 1
  selector:
    matchLabels:
      app.kubernetes.io/name: redis
      app.kubernetes.io/instance: {{ .Release.Name }}
  template:
    metadata:
      labels:
        app.kubernetes.io/name: redis
        app.kubernetes.io/instance: {{ .Release.Name }}
    spec:
      containers:
        - name: redis
          image: "{{ .Values.image.repository }}:{{ .Values.image.tag }}"
          ports:
            - containerPort: 6379
```

`subcharts/redis/templates/service.yaml`:

```yaml
apiVersion: v1
kind: Service
metadata:
  name: {{ .Release.Name }}-redis
  labels:
    app.kubernetes.io/name: redis
    app.kubernetes.io/instance: {{ .Release.Name }}
spec:
  selector:
    app.kubernetes.io/name: redis
    app.kubernetes.io/instance: {{ .Release.Name }}
  ports:
    - port: 6379
      targetPort: 6379
```

Notice both subcharts name their Service `{{ .Release.Name }}-postgres` and `{{ .Release.Name }}-redis`. That matters in a minute: because a subchart shares the parent's release name, the Flask chart can predict those names and point at them.

---

## Chunk 3 — Declare the dependencies

Right now the subcharts are just sitting in a folder. To make Flask *depend* on them, add a `dependencies:` section to the **parent** `flask/Chart.yaml`:

```yaml
apiVersion: v2
name: flask
description: The Flask web tier of the demo app
type: application
version: 0.1.0
appVersion: "1.0"

dependencies:
  - name: postgres
    version: "0.1.0"
    repository: "file://../subcharts/postgres"
    condition: postgres.enabled
    tags:
      - datastores
  - name: redis
    version: "0.1.0"
    repository: "file://../subcharts/redis"
    condition: redis.enabled
    tags:
      - datastores
```

Each entry says: the name of the chart, which version to use, and where to find it (`repository`). Normally `repository` is a URL to a chart repo or an OCI registry; here it's a `file://` path to our local subcharts. Ignore `condition` and `tags` for now — that's Chunk 8.

Now pull the dependencies in:

```bash
helm dependency update ./flask
```

```
Saving 2 charts
Deleting outdated charts
```

Two things just happened. Look:

```bash
ls flask/charts/
cat flask/Chart.lock
```

```
postgres-0.1.0.tgz   redis-0.1.0.tgz
```

```yaml
dependencies:
- name: postgres
  repository: file://../subcharts/postgres
  version: 0.1.0
- name: redis
  repository: file://../subcharts/redis
  version: 0.1.0
digest: sha256:...
generated: "..."
```

`helm dependency update` packaged each subchart into a `.tgz` and dropped it into `flask/charts/`. That `charts/` folder — empty since Module 2 — is where dependencies live. It also wrote `Chart.lock`, which records the *exact* versions it resolved, like a `package-lock.json`. There are two commands here, and the difference matters:

- **`helm dependency update`** re-reads `Chart.yaml`, resolves versions, rewrites `Chart.lock`, and downloads into `charts/`. Run it when you *change* your dependencies.
- **`helm dependency build`** rebuilds `charts/` from the *existing* `Chart.lock`, without re-resolving. Run it in CI or on a fresh checkout to get exactly the locked versions. Reproducible.

Commit `Chart.lock` to git; that's what makes everyone's build identical.

---

## Chunk 4 — Configuring subcharts: the name key, and globals

A subchart has its own `values.yaml` with its own defaults. The parent overrides them using a **top-level key named exactly after the subchart**. So anything you put under a `postgres:` key in the *parent's* values goes straight into the *postgres subchart's* `.Values`.

But there's a second problem: some settings are needed by *both* charts. The database name and username, for instance — Postgres needs them to create the database, and Flask needs them to connect. You don't want to write those twice and risk them drifting apart. That's what **global values** are for:

> **Anything under a `global:` key is shared with the parent and every subchart.** A normal top-level value in the parent is *not* visible to subcharts — only the subchart's own key, and `global`, cross the boundary.

Add both mechanisms to `flask/values.yaml`. Here's the complete file:

```yaml
nameOverride: ""
fullnameOverride: ""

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
  # host / passwordSecret / redisHost default to the in-cluster subcharts.
  # Set them to point Flask at an external service instead.
  postgres: {}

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

# shared with the parent AND every subchart
global:
  postgres:
    database: appdb
    username: appuser

# passed into the postgres subchart (key name == subchart name)
postgres:
  enabled: true
  auth:
    password: supersecret

# passed into the redis subchart
redis:
  enabled: true
```

So `global.postgres.database` is read by both the Postgres subchart (to create the DB) and Flask (to connect). And `postgres.auth.password` flows into the Postgres subchart, which turns it into a Secret. The password is written in exactly one place.

---

## Chunk 5 — Wire Flask to the subcharts

Flask needs to talk to the new in-cluster services. Because the subcharts name their Services `<release>-postgres` and `<release>-redis`, and Flask shares the release name, Flask can compute those hostnames itself. Update the `env:` block. Here's the complete `flask/templates/deployment.yaml`:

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
              value: {{ tpl .Values.config.welcomeMessage . | quote }}
            - name: REDIS_HOST
              value: {{ .Values.config.redisHost | default (printf "%s-redis" .Release.Name) | quote }}
            - name: POSTGRES_HOST
              value: {{ .Values.config.postgres.host | default (printf "%s-postgres" .Release.Name) | quote }}
            - name: POSTGRES_DB
              value: {{ .Values.global.postgres.database | quote }}
            - name: POSTGRES_USER
              value: {{ .Values.global.postgres.username | quote }}
            - name: POSTGRES_PASSWORD
              valueFrom:
                secretKeyRef:
                  name: {{ .Values.config.postgres.passwordSecret | default (printf "%s-postgres" .Release.Name) }}
                  key: password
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

The four wiring lines: `REDIS_HOST` and `POSTGRES_HOST` default to the subchart service names (`<release>-redis`, `<release>-postgres`), the password comes from the subchart's Secret (`<release>-postgres`, key `password`), and `POSTGRES_DB`/`POSTGRES_USER` come from the shared globals. Because every default is computed, `config.postgres.host` and friends are only needed when you want to point Flask at an *external* database instead — which is exactly the prod scenario in Chunk 8.

Render it to check it all resolves before installing anything:

```bash
helm template dev ./flask -f values-dev.yaml | grep -E 'POSTGRES_HOST|REDIS_HOST|kind: (Deployment|Service|Secret)'
```

```
kind: Secret
kind: Deployment
kind: Service
kind: Deployment
kind: Service
kind: Deployment
kind: Service
            - name: REDIS_HOST
            - name: POSTGRES_HOST
```

One render now produces the Flask Deployment/Service *plus* the Postgres Secret/Deployment/Service *plus* the Redis Deployment/Service. The whole stack, from one chart.

---

## Chunk 6 — Install the whole stack as one release

Time to switch over. First clear out the old world — the separate Flask releases and the raw Module 1 manifests:

```bash
helm uninstall dev prod          # remove the old flask-only releases
kubectl delete -f k8s/           # remove raw redis, postgres, configmap, secret
```

Rebuild dependencies (in case you edited a subchart) and install fresh:

```bash
helm dependency update ./flask
helm install dev ./flask -f values-dev.yaml
```

```
NAME: dev
NAMESPACE: demo
STATUS: deployed
REVISION: 1
```

> **Predict before you run:** the Flask chart depends on Postgres and Redis. When you run `helm list`, how many releases will you see — one, or three?

```bash
helm list
```

```
NAME	NAMESPACE	REVISION	STATUS  	CHART      	APP VERSION
dev 	demo     	1       	deployed	flask-0.1.0	1.0
```

**One release.** This is the key idea: dependencies are part of a single release, not separate ones. Upgrade `dev`, and the whole stack upgrades together. Roll it back, and the whole stack rolls back. But look at what that one release created:

```bash
kubectl get pods,svc -l app.kubernetes.io/instance=dev
```

```
NAME                            READY   STATUS    RESTARTS   AGE
pod/dev-flask-...               1/1     Running   0          40s
pod/dev-postgres-...            1/1     Running   0          40s
pod/dev-redis-...               1/1     Running   0          40s
service/dev-flask               ...
service/dev-postgres            ...
service/dev-redis               ...
```

Flask, Postgres, and Redis — all under one release. Prove the whole thing works end to end:

```bash
kubectl port-forward svc/dev-flask 8080:8080
# second terminal:
curl -s localhost:8080/ ; echo
```

```json
{"db_visits":1,"message":"Hello from the Helm-managed Flask chart","redis_hits":1,"version":"1.0"}
```

The Flask pod is talking to the Postgres and Redis that the *same chart* created, with hostnames it computed and a password it read from a Secret the subchart owns. Nothing is wired by hand anymore.

---

## Chunk 7 — The `REDIS_PORT` gotcha, revisited

Here's a bug that has cost people entire afternoons, and it's worth seeing now that the naming has changed. Kubernetes automatically injects environment variables into every pod for each Service in the namespace. A Service named `redis` produces a variable `REDIS_PORT` — but its value isn't `6379`, it's something like `tcp://10.96.0.12:6379`. Plenty of apps and Redis client libraries read `REDIS_PORT` expecting a plain port number, get a URL, and fall over with a confusing error.

Look inside the running Flask pod:

```bash
POD=$(kubectl get pod -l app.kubernetes.io/name=flask,app.kubernetes.io/instance=dev -o name | head -1)
kubectl exec $POD -- sh -c 'env | grep -i redis'
```

```
REDIS_HOST=dev-redis
DEV_REDIS_SERVICE_HOST=10.96.0.31
DEV_REDIS_SERVICE_PORT=6379
DEV_REDIS_PORT=tcp://10.96.0.31:6379
```

Two things saved us here. First, our app reads the `REDIS_HOST` we set *explicitly*, not any injected variable — so it never touches the surprise. Second, because the subchart named the Service `dev-redis` (not the bare `redis`), Kubernetes injected `DEV_REDIS_PORT`, not `REDIS_PORT`. Back in Module 1 the raw Service *was* named `redis`, so the bare `REDIS_PORT` existed and would have clashed with an app that trusted it.

> **The lesson:** set the environment your app reads *explicitly* in the chart. Don't rely on the variables Kubernetes injects for Services — their names depend on Service names, and they can collide in ways that are maddening to debug.

---

## Chunk 8 — Turning subcharts on and off: conditions and tags

Remember the `condition: postgres.enabled` in the dependency list? That's how you switch a dependency off. The most common reason: in dev you want an in-cluster Postgres, but in prod you point at a managed database (RDS, Cloud SQL) and don't want a Postgres pod at all.

Render prod with the in-cluster Postgres switched off, pointing Flask at an external host instead:

```bash
helm template prod ./flask -f values-prod.yaml \
  --set postgres.enabled=false \
  --set config.postgres.host=prod-db.example.com \
  --set config.postgres.passwordSecret=external-db-secret \
  | grep -E 'kind: |POSTGRES_HOST' 
```

```
kind: Deployment      # flask
kind: Service         # flask
kind: Deployment      # redis
kind: Service         # redis
            - name: POSTGRES_HOST
```

The Postgres Secret, Deployment, and Service are **gone** — the `condition` turned the whole subchart off — and Flask's `POSTGRES_HOST` now points at the external database. That's the real-world pattern: same chart, in-cluster database in dev, managed database in prod, controlled by one value.

**Tags** do the same thing for *groups* of dependencies. Both our subcharts carry `tags: [datastores]`, so you can switch both at once:

```bash
helm template dev ./flask -f values-dev.yaml --set tags.datastores=false | grep -c 'kind:'
```

That renders only the Flask resources — both data stores off with a single tag. Use `condition` for per-chart switches and `tags` when several charts should flip together.

> **How you'd use Bitnami instead:** everything above stays the same except the dependency entry. Rather than `repository: "file://../subcharts/postgres"`, you'd write the community chart's repo, for example:
> ```yaml
>   - name: postgresql
>     version: "15.x.x"
>     repository: "oci://registry-1.docker.io/bitnamicharts"
>     condition: postgresql.enabled
> ```
> then `helm dependency update`, and configure it under a `postgresql:` key. Same commands, same `charts/`, same `Chart.lock`. The only new thing is reading *their* `values.yaml` (with `helm show values`) to learn *their* knobs.

---

## Chunk 9 — Cheat sheet

| Goal | Command / syntax |
|---|---|
| Declare a dependency | `dependencies:` block in `Chart.yaml` (name, version, repository) |
| Pull dependencies into `charts/` | `helm dependency update ./<chart>` |
| Rebuild `charts/` from the lock file | `helm dependency build ./<chart>` |
| See resolved versions | `cat <chart>/Chart.lock` |
| Configure a subchart | top-level key named after the subchart |
| Share a value with all subcharts | put it under `global:` |
| Switch one dependency on/off | `condition: <key>.enabled` + `--set <key>.enabled=false` |
| Switch a group on/off | `tags: [name]` + `--set tags.name=false` |
| *(spiral)* Render the whole stack | `helm template <r> ./flask -f values-<env>.yaml` |
| *(spiral)* See a chart's knobs | `helm show values <repo>/<chart>` |

**Key facts:** a subchart is just a chart in `charts/`. Dependencies are part of *one* release. Normal parent values don't reach subcharts — only the subchart's own key and `global` do.

---

## Chunk 10 — Checkpoint challenges

Do these from memory — no scrolling up.

**Challenge A — one release, many parts.** After `helm install dev ./flask -f values-dev.yaml`, a colleague runs `kubectl get deployments` and sees three. They ask "why does `helm list` only show one thing?" Answer them in two sentences, using the words *chart*, *dependency*, and *release*.

**Challenge B — where does a value land?** For each of these, say which chart actually reads it and why: (1) `postgres.auth.password`, (2) `global.postgres.database`, (3) `replicaCount`, (4) a made-up top-level `foo: bar` in the parent values. Which one does *not* reach the Postgres subchart, and what would you change to make it?

**Challenge C — the managed-database switch.** Write the values (in a `values-prod.yaml`) that would: run Redis in-cluster, but turn off in-cluster Postgres and point Flask at `orders-db.internal` using an existing Secret named `orders-db-auth`. Render it and confirm no Postgres resources appear and `POSTGRES_HOST` is correct.

**Challenge D — the injected-variable trap.** Suppose you renamed the Redis subchart's Service back to the bare `redis` and your app read `REDIS_PORT` instead of `REDIS_HOST`. Describe exactly what value the app would receive and why it would break — then state the fix in one sentence.

**Bonus question (mental model).** You deleted the raw Module 1 Redis and Postgres with `kubectl delete -f k8s/`, but the `dev` release's Postgres is running fine. If you now run `helm uninstall dev`, what happens to the Postgres pod, its Service, and its Secret — and why is that fundamentally different from the Module 3 situation, where uninstalling the Flask release left Redis and Postgres untouched? Tie your answer back to the Module 3 bonus question about what Helm "tracks."

---

*End of Module 7. Your entire application — web, cache, and database — is now one versioned chart, installable with a single command and switchable per environment. Next: Module 8 — The Release Lifecycle, where we finally use `helm upgrade` in anger: revisions, history, rollback, and what happens when an upgrade goes wrong. We'll bump the app to version 2.0, watch `/version` change, then deliberately ship a broken upgrade and recover from it — including letting Helm roll back for us automatically with `--atomic`.*
