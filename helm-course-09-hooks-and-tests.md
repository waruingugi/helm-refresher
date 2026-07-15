# Module 9 — Hooks and Tests: Migrations, Smoke Checks, and NOTES

> **Hands-on rule:** type every command. Each block shows the command and what to expect. Your IDs and revision numbers will differ — match the shape.
>
> **What this module is:** Some things have to happen at a specific *moment* around a release — a database migration that must run *before* the new app code starts, or a smoke test that runs *after* everything is up. Regular chart resources can't guarantee that ordering; **hooks** can. In this module we add a real migration hook to the chart, watch it run in the right place, deliberately break it to see how Helm reacts (very differently from the broken upgrade in Module 8), add a `helm test` check, and finally write a proper `NOTES.txt` so the release tells its user how to use it.
>
> **Starting point:** the `dev` release from Module 8 running Flask 2.0 + Redis + Postgres in the `demo` namespace. Confirm with `helm list`.

---

## Chunk 1 — What hooks are, and when they fire

A hook is an ordinary Kubernetes resource — usually a Job — with one special annotation that tells Helm "don't treat me as part of the normal release; run me at *this* point in the lifecycle." The points you can hook into:

- **`pre-install`** — before any chart resources are created.
- **`post-install`** — after all chart resources are created.
- **`pre-upgrade`** — before an upgrade applies changes.
- **`post-upgrade`** — after an upgrade applies changes.
- **`pre-delete` / `post-delete`** — around an uninstall.
- **`pre-rollback` / `post-rollback`** — around a rollback.
- **`test`** — only when you run `helm test` (Chunk 5).

The single most important fact, and the reason hooks exist:

> **Helm runs a hook and waits for it to finish before moving on.** For a Job hook, "finish" means the Job completed successfully. If the hook fails, Helm stops the whole operation. This is different from your normal Deployment, which (as you saw in Module 8) Helm does *not* wait for unless you pass `--wait`. Hooks are always waited on. That's what makes them the right tool for "this must succeed before that happens."

The classic use is a database migration: run the schema change first, and only let the new app version roll out if the migration succeeded.

---

## Chunk 2 — A migration hook for Postgres

Our app has carried a smell since Module 1: it creates its database table inside a request handler. Schema setup belongs in a migration that runs *before* the app, so let's do it properly.

First, add the migration statement as a value so it's easy to change (and easy to break on purpose later). Add this to `flask/values.yaml`:

```yaml
migration:
  statement: "CREATE TABLE IF NOT EXISTS visits (id SERIAL PRIMARY KEY);"
```

Now create the hook. `flask/templates/migration-job.yaml`:

```yaml
apiVersion: batch/v1
kind: Job
metadata:
  name: {{ include "flask.fullname" . }}-migrate
  labels:
    {{- include "flask.labels" . | nindent 4 }}
  annotations:
    "helm.sh/hook": post-install,pre-upgrade
    "helm.sh/hook-weight": "-5"
    "helm.sh/hook-delete-policy": before-hook-creation,hook-succeeded
spec:
  backoffLimit: 2
  template:
    metadata:
      labels:
        {{- include "flask.selectorLabels" . | nindent 8 }}
    spec:
      restartPolicy: Never
      containers:
        - name: migrate
          image: "postgres:16-alpine"
          env:
            - name: PGPASSWORD
              valueFrom:
                secretKeyRef:
                  name: {{ .Values.config.postgres.passwordSecret | default (printf "%s-postgres" .Release.Name) }}
                  key: password
          command: ["sh", "-c"]
          args:
            - |
              HOST={{ .Values.config.postgres.host | default (printf "%s-postgres" .Release.Name) }}
              DB={{ .Values.global.postgres.database }}
              USER={{ .Values.global.postgres.username }}
              echo "Waiting for Postgres at $HOST ..."
              until psql -h "$HOST" -U "$USER" -d "$DB" -c '\q' 2>/dev/null; do sleep 2; done
              echo "Running migration ..."
              psql -h "$HOST" -U "$USER" -d "$DB" -v ON_ERROR_STOP=1 -c "{{ .Values.migration.statement }}"
              echo "Migration complete."
```

The three hook annotations are the whole lesson here:

- **`helm.sh/hook: post-install,pre-upgrade`** — *when* it runs. We use two phases on purpose. On a fresh install we use `post-install`, not `pre-install`, because our Postgres runs in-cluster as a subchart — during `pre-install` it doesn't exist yet, so there'd be nothing to connect to. `post-install` runs after Postgres has been created. On an upgrade we use `pre-upgrade`, so the migration runs *before* the new app pods roll out. (If your database were external and always-on, `pre-install` would be fine too.)
- **`helm.sh/hook-weight: "-5"`** — *ordering*. When several hooks share a phase, Helm runs them in ascending weight order. Lower runs first. `-5` keeps our migration ahead of any weight-0 hook you add later.
- **`helm.sh/hook-delete-policy: before-hook-creation,hook-succeeded`** — *cleanup*. `before-hook-creation` deletes the previous copy of this Job before making a new one (so re-runs don't collide). `hook-succeeded` deletes it once it works. Crucially, it does **not** delete on failure — a failed migration Job sticks around so you can read its logs. That's deliberate, and we'll use it in a minute.

The `until psql ... do sleep 2; done` loop makes the Job wait for Postgres to be reachable before running the migration — robust against the database still starting up.

---

## Chunk 3 — Watch it run

Upgrade the release. There's no app change, but adding the hook means the migration now runs as part of the upgrade:

```bash
helm upgrade dev ./flask -f values-dev.yaml --set replicaCount=3
```

> **Predict before you run:** Helm hits the `pre-upgrade` phase first. What does it do before it touches the Flask Deployment — and what happens to the upgrade if that step were to fail?

```
Release "dev" has been upgraded. Happy Helming!
STATUS: deployed
REVISION: ...
```

Behind that, Helm created the migrate Job, *waited* for it to complete, and only then applied the rest of the upgrade. Because our delete policy removes the Job on success, it's already gone — but you can always see the hook that ran:

```bash
helm get hooks dev
```

That prints the migration Job manifest with its annotations. And you can confirm the migration actually did its job by looking at the database:

```bash
kubectl exec deploy/dev-postgres -- psql -U appuser -d appdb -c '\dt'
```

```
          List of relations
 Schema |  Name  | Type  |  Owner
--------+--------+-------+---------
 public | visits | table | appuser
```

The `visits` table is there, created by the hook rather than by the app on its first request. (In a real app you'd now delete that `CREATE TABLE` line from the request handler — the migration owns the schema.)

---

## Chunk 4 — Manufactured failure: a migration that won't run

Now the important part: what happens when a migration fails? Ship a broken one by overriding the statement with SQL that errors:

```bash
helm upgrade dev ./flask -f values-dev.yaml --set 'migration.statement=SELECT * FROM does_not_exist;'
```

> **Predict before you run:** the migration Job will fail. Compare this to Module 8, where a bad *image tag* still let Helm report success. Will this upgrade succeed, or stop — and will the running app change?

```
Error: UPGRADE FAILED: pre-upgrade hooks failed: warning: Hook pre-upgrade
flask/templates/migration-job.yaml failed: 1 error occurred:
	* job: dev-flask-migrate failed: BackoffLimitExceeded
```

The upgrade **stopped**. This is the opposite of Module 8's silent "success." Because the `pre-upgrade` hook failed, Helm never applied the rest of the upgrade — the Flask Deployment was not touched, and the app is still serving the previous, working revision. Check:

```bash
helm list                # still shows the previous good revision as deployed
kubectl get pods -l app.kubernetes.io/name=flask,app.kubernetes.io/instance=dev
```

The Flask pods are unchanged. That's the safety a hook buys you: **the migration must pass or the new code doesn't ship.** Now read *why* it failed — the failed Job is still there (thanks to the delete policy):

```bash
kubectl get jobs
kubectl logs job/dev-flask-migrate
```

```
Waiting for Postgres at dev-postgres ...
Running migration ...
ERROR:  relation "does_not_exist" does not exist
```

There's the root cause, straight from the migration itself. Fix it by running the upgrade again with the correct (default) statement:

```bash
helm upgrade dev ./flask -f values-dev.yaml --set replicaCount=3
```

The `before-hook-creation` policy deletes the failed Job, a fresh migration runs, succeeds, and the upgrade proceeds. This is the pattern the Module 8 bonus was pointing at: pair `--atomic` (so a *bad app* rolls back) with migration hooks (so a *bad migration* never ships in the first place).

> **The Module 8 caveat, resolved:** rollback can't un-migrate a database. Hooks are how you keep migrations safe *going forward* — they run in order, they're waited on, and a failure blocks the release instead of leaving you with new code against an unmigrated (or half-migrated) database.

---

## Chunk 5 — `helm test`: a smoke check on demand

A `test` hook is a resource Helm only runs when you explicitly ask, with `helm test`. It's how you answer "is this release actually working?" after an install or upgrade. Create `flask/templates/tests/test-connection.yaml`:

```yaml
apiVersion: v1
kind: Pod
metadata:
  name: {{ include "flask.fullname" . }}-test
  labels:
    {{- include "flask.labels" . | nindent 4 }}
  annotations:
    "helm.sh/hook": test
spec:
  restartPolicy: Never
  containers:
    - name: healthcheck
      image: busybox:1.36
      command: ["wget"]
      args:
        - "-qO-"
        - "http://{{ include "flask.fullname" . }}:{{ .Values.service.port }}/healthz"
```

It's a tiny pod that fetches the app's `/healthz` endpoint through its Service. If the fetch succeeds, the pod exits 0 and the test passes; if the app is down, `wget` fails and so does the test. Apply the chart so the test resource exists, then run it:

```bash
helm upgrade dev ./flask -f values-dev.yaml --set replicaCount=3
helm test dev
```

```
NAME: dev
STATUS: deployed
...
TEST SUITE:     dev-flask-test
Last Started:   ...
Last Completed: ...
Phase:          Succeeded
```

`Phase: Succeeded` — the app responded. See what it actually got back:

```bash
kubectl logs dev-flask-test
```

```
{"status":"ok"}
```

`helm test` doesn't run during install or upgrade; it's a check you run whenever you want confidence — after a deploy, or as a gate in CI. (Add `helm.sh/hook-delete-policy: hook-succeeded` to the test pod if you'd rather it clean itself up; leaving it lets you read the logs.)

---

## Chunk 6 — A real `NOTES.txt`

Back in Module 8, `helm get notes dev` came back empty — our chart never had a `NOTES.txt`. That's the file Helm prints after every install and upgrade, and it's a template like any other, so it can give the user real, release-specific instructions. Create `flask/templates/NOTES.txt`:

```
Thanks for installing {{ .Chart.Name }} ({{ .Chart.Name }}-{{ .Chart.Version }}, app version {{ .Chart.AppVersion }}).

Release:    {{ .Release.Name }}
Namespace:  {{ .Release.Namespace }}
Environment: {{ .Values.config.environment }}

Reach the app by port-forwarding its Service:

  kubectl port-forward --namespace {{ .Release.Namespace }} svc/{{ include "flask.fullname" . }} 8080:{{ .Values.service.port }}

Then open http://localhost:8080/

{{ if .Values.postgres.enabled -}}
Database: in-cluster Postgres created by this release.
{{- else -}}
Database: external, at {{ .Values.config.postgres.host }}.
{{- end }}

Run a smoke test any time with:

  helm test {{ .Release.Name }}
```

Notice it uses everything you've learned: built-in objects (`.Release`, `.Chart`), a helper (`flask.fullname`), a value (`service.port`), and a conditional that changes the database line depending on whether the in-cluster Postgres is on. Upgrade once more and Helm prints it:

```bash
helm upgrade dev ./flask -f values-dev.yaml --set replicaCount=3
```

```
...
NOTES:
Thanks for installing flask (flask-0.2.0, app version 2.0).

Release:    dev
Namespace:  demo
Environment: dev

Reach the app by port-forwarding its Service:

  kubectl port-forward --namespace demo svc/dev-flask 8080:8080
...
```

And the command that was empty in Module 8 now works:

```bash
helm get notes dev
```

A good `NOTES.txt` is the difference between a chart someone can use immediately and one they have to reverse-engineer. Write real instructions, not a generic greeting.

---

## Chunk 7 — Cheat sheet

| Goal | How |
|---|---|
| Run something before/after install | `annotations: {"helm.sh/hook": pre-install}` (or `post-install`) |
| Run something around an upgrade | `helm.sh/hook: pre-upgrade` / `post-upgrade` |
| Order hooks in the same phase | `helm.sh/hook-weight: "-5"` (lower runs first) |
| Clean up hooks | `helm.sh/hook-delete-policy: before-hook-creation,hook-succeeded` |
| Keep a failed hook for debugging | omit `hook-failed` from the delete policy |
| See a release's hooks | `helm get hooks <release>` |
| Read a failed hook's logs | `kubectl logs job/<name>` |
| Define an on-demand test | `helm.sh/hook: test` on a Pod/Job |
| Run the tests | `helm test <release>` |
| Read test output | `kubectl logs <test-pod>` |
| Post-install message | `templates/NOTES.txt` (it's a template) |
| Read the notes later | `helm get notes <release>` |

**The core idea:** Helm *waits* on hooks (unlike your normal Deployment), so a failing `pre-upgrade` hook halts the release before new code ships. That's exactly what you want for migrations.

---

## Chunk 8 — Checkpoint challenges

Do these from memory — no scrolling up.

**Challenge A — pick the phase.** You need a Job that seeds initial reference data, and it must run on the *very first* install only, against the in-cluster Postgres. Which hook phase(s) do you use, which do you avoid, and why? What extra step does the Job need because the database might not be ready the instant the hook runs?

**Challenge B — two hooks, right order.** You add a second `pre-upgrade` hook that backs up the database, and it must run *before* the migration. Give both hooks weights that guarantee backup-then-migrate, and explain the rule you're relying on.

**Challenge C — the two kinds of failure.** In Module 8, a bad image tag let Helm report `deployed`. In Chunk 4, a bad migration made the upgrade fail and stop. Explain the difference in one or two sentences — what does Helm wait for in each case? — and describe the combined setup (which flag plus which hook) that protects against *both* a bad migration and bad app code.

**Challenge D — the vanishing Job.** After a successful upgrade, a teammate runs `kubectl get jobs` and the migration Job isn't there, so they conclude the migration never ran. Explain why the Job is gone, and give the command that proves the migration actually executed.

**Bonus question (mental model).** Your migration hook uses delete policy `before-hook-creation,hook-succeeded`. Trace what happens to the Job resource across three upgrades: one that succeeds, then one whose migration fails, then one that succeeds again. At each step, is there a Job in the namespace, and is it the old one or a new one? Use that to explain why "keep failed hooks, delete succeeded ones" is the sensible default for debugging.

---

*End of Module 9. Your chart now runs migrations at the right moment, refuses to ship code on a failed migration, ships with a smoke test, and greets its user with real instructions. Next: Module 10 — Validating and Hardening, where we make the chart reject bad input before it ever installs: JSON Schema validation of values, the `.Capabilities` object for adapting to different clusters, and the `lookup` function for reading live cluster state (plus the sharp edges that come with it).*
