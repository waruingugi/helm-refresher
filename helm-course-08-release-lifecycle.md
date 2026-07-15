# Module 8 — The Release Lifecycle: Upgrade, Rollback, and Recovery

> **Hands-on rule:** type every command. Each block shows the command and what to expect. Your IDs, timestamps, and revision numbers will differ — match the shape.
>
> **What this module is:** Installing a chart once is the easy part. The real job is *changing* a running app safely — over and over, for years. This module is about that: how `helm upgrade` works, how Helm remembers every version of a release so you can roll back, and the one thing about upgrades that surprises everyone and bites hard in production. We'll ship a real new version of the app, roll it back, then deliberately break an upgrade and recover from it — first by hand, then by letting Helm do it for us.
>
> **Starting point:** the `dev` release from Module 7 running the full stack (Flask 1.0 + Redis + Postgres) in the `demo` namespace. Confirm with `helm list` and `helm status dev`.

---

## Chunk 1 — Your first upgrade (and the gotcha nobody warns you about)

`helm upgrade` takes a running release and applies changes to it. Each upgrade bumps the release's **revision** number, so Helm keeps a history you can return to. Let's make a small change — three replicas instead of one.

But first, a trap that catches almost everyone. Try the "obvious" command:

```bash
helm upgrade dev ./flask --set replicaCount=3
```

> **Predict before you run:** `dev` is already running happily with `environment: dev` from its values file. Will this upgrade just change the replica count, or something else?

```
Error: execution error at (flask/templates/deployment.yaml:...): config.environment is required — set it per environment (dev/staging/prod)
```

It failed on the *required* value from Module 4 — even though the running release clearly has an environment set. Here's why, and it's the single most important fact about upgrades:

> **`helm upgrade` does not remember the values from your last install.** By default it starts fresh from the chart's `values.yaml` defaults, plus whatever `-f` and `--set` you pass *this time*. Anything you set previously is gone unless you pass it again.

So you must re-supply your values file on every upgrade. Do it properly:

```bash
helm upgrade dev ./flask -f values-dev.yaml --set replicaCount=3
```

```
Release "dev" has been upgraded. Happy Helming!
NAME: dev
NAMESPACE: demo
STATUS: deployed
REVISION: 2
```

`REVISION: 2` — the change landed as a new revision. Confirm three pods:

```bash
kubectl get pods -l app.kubernetes.io/name=flask,app.kubernetes.io/instance=dev
```

(If you ever *do* want to keep the last install's values and only change one thing, there's `--reuse-values`. But being explicit and re-passing your files is the safer habit, especially in scripts.)

---

## Chunk 2 — Shipping a new version of the app

Now the payoff we set up back in Module 3. The app's `/version` endpoint reads its version from `APP_VERSION`, which the chart wires to `appVersion`, which also drives the image tag. So shipping "version 2.0" is: build a 2.0 image, bump `appVersion`, upgrade.

Build the new image (same code, new tag — that's all we need to see the version change):

```bash
docker build -t flask-app:2.0 .
```

Bump the versions in `flask/Chart.yaml`. Bump `appVersion` because the *app* changed, and `version` because the *chart* changed:

```yaml
version: 0.2.0
appVersion: "2.0"
```

> **Predict before you run:** after this upgrade, `helm list` will show a new revision. What will the `APP VERSION` column say, and what will `curl .../version` return?

```bash
helm upgrade dev ./flask -f values-dev.yaml --set replicaCount=3
```

```
STATUS: deployed
REVISION: 3
```

```bash
kubectl port-forward svc/dev-flask 8080:8080
# second terminal:
curl -s localhost:8080/version ; echo
```

```json
{"version":"2.0"}
```

There it is — the running app flipped from 1.0 to 2.0, because the upgrade rolled out pods running `flask-app:2.0` with `APP_VERSION=2.0`. One number in `Chart.yaml` drove the image tag, the environment variable, and the reported version, exactly as designed. Stop the port-forward.

**One more upgrade flavor worth knowing:** `helm upgrade --install dev ./flask -f values-dev.yaml`. That installs the release if it doesn't exist yet, and upgrades it if it does. It's the command you put in CI pipelines, because it works whether it's the first deploy or the hundredth — no "does this release already exist?" branching.

---

## Chunk 3 — Revisions and history

Every install and upgrade is a numbered revision. See them all:

```bash
helm history dev
```

```
REVISION	STATUS    	CHART      	APP VERSION	DESCRIPTION
1       	superseded	flask-0.1.0	1.0        	Install complete
2       	superseded	flask-0.1.0	1.0        	Upgrade complete
3       	deployed  	flask-0.2.0	2.0        	Upgrade complete
```

Three revisions. Only one is `deployed` (the live one); the earlier ones are `superseded` but *kept*, which is what makes rollback possible. Notice revision 3 jumped to `flask-0.2.0` / `2.0` — that's the chart-version and app-version bump you just made, recorded in the history. This column is genuinely useful in a real incident: "when did the app version change, and which chart version did it?"

---

## Chunk 4 — Where Helm actually keeps all this

Helm 3 has no server. So where does this history live? **Inside the cluster, as Secrets** — one per revision. Go look:

```bash
kubectl get secret -l owner=helm,name=dev
```

```
NAME                        TYPE                 DATA   AGE
sh.helm.release.v1.dev.v1   helm.sh/release.v1   1      12m
sh.helm.release.v1.dev.v2   helm.sh/release.v1   1      6m
sh.helm.release.v1.dev.v3   helm.sh/release.v1   1      1m
```

There's your history: one Secret per revision, named `sh.helm.release.v1.<release>.v<N>`. Each holds the complete state of that revision — the rendered manifests, the values, the chart metadata — compressed. `helm history` and `helm rollback` are just reading and writing these. If you're curious what's inside one:

```bash
kubectl get secret sh.helm.release.v1.dev.v3 -o jsonpath='{.data.release}' \
  | base64 -d | base64 -d | gunzip | head -c 300
```

You'll see the start of a big JSON blob describing the release. You'll rarely need to do this, but it's worth seeing once so "where is the state?" is never a mystery. Two practical consequences: don't delete these Secrets by hand (you'll corrupt the release's history), and a release lives in *one namespace* because that's where its Secrets are.

---

## Chunk 5 — Rolling back

Something's wrong with revision 3 and you want the previous state back. That's `helm rollback`:

```bash
helm rollback dev 2
```

```
Rollback was a success! Happy Helming!
```

```bash
helm history dev
```

```
REVISION	STATUS    	CHART      	APP VERSION	DESCRIPTION
1       	superseded	flask-0.1.0	1.0        	Install complete
2       	superseded	flask-0.1.0	1.0        	Upgrade complete
3       	superseded	flask-0.2.0	2.0        	Upgrade complete
4       	deployed  	flask-0.1.0	1.0        	Rollback to 2
```

Rollback didn't erase revision 3 — it created a **new** revision 4 that's a copy of revision 2, and made it live. Everything moves forward, even going back. The app is now serving 1.0 again (`curl .../version` confirms). Two important details:

- **Rollback restores the *stored* manifests from that revision, not your current chart files.** Even if you've edited the chart on disk since, `helm rollback dev 2` puts back exactly what was deployed at revision 2. (`helm upgrade`, by contrast, re-renders from the chart on disk.)
- Run `helm rollback dev` with no number to go to the immediately previous revision.

> **A caveat that matters in the real world:** rollback reverts *Kubernetes objects* — Deployments, Services, ConfigMaps. It does **not** revert *data*. If an upgrade ran a database migration that added a column, rolling back the chart does not undo that migration; your old app version may now be pointing at a database schema it doesn't understand. Handling that safely is exactly what Module 9's migration hooks are about. Rollback is not a time machine for your database.

Roll forward to 2.0 again so we're on the latest for the rest of the module:

```bash
helm upgrade dev ./flask -f values-dev.yaml --set replicaCount=3
```

---

## Chunk 6 — Inspecting a live release

When you're debugging a release, you want to see exactly what's deployed, not what you *think* is deployed. The `helm get` family answers that:

```bash
helm get values dev          # values you supplied (from Module 4)
helm get values dev --all    # full computed values, defaults included
helm get manifest dev        # the actual rendered YAML currently in the cluster
helm get notes dev           # the post-install notes (empty for now — Module 9)
helm get hooks dev           # lifecycle hooks (none yet — Module 9)
helm get all dev             # everything above, in one dump
```

The most useful for "what actually got deployed?" is `helm get manifest dev`. And you can ask for a *specific* revision, which is how you answer "what changed between then and now?":

```bash
helm get manifest dev --revision 2 > /tmp/rev2.yaml
helm get manifest dev --revision 3 > /tmp/rev3.yaml
diff /tmp/rev2.yaml /tmp/rev3.yaml
```

That diff shows the image tag and version label changing from 1.0 to 2.0 — the exact effect of your upgrade, straight from what Helm stored.

---

## Chunk 7 — Preview before you ship: the `helm diff` plugin

Diffing stored revisions tells you what already happened. Before an upgrade, you want to know what *will* happen. Core Helm can't do that, but a hugely popular community plugin can. Helm supports plugins — small add-on commands — and this is the one nearly everyone installs first:

```bash
helm plugin install https://github.com/databus23/helm-diff
```

Now, before running an upgrade, preview it:

```bash
helm diff upgrade dev ./flask -f values-dev.yaml --set replicaCount=6
```

```
demo, dev-flask, Deployment (apps) has changed:
  ...
-   replicas: 3
+   replicas: 6
  ...
```

It renders the new state, compares it to what's live, and shows you a colored diff — no changes applied. This is what you run in a pull request or right before a production upgrade to catch "wait, why is it also changing *that*?" Nothing about it is required, but in practice it's part of a safe upgrade workflow everywhere.

---

## Chunk 8 — Manufactured failure: the broken upgrade Helm calls a success

Here's the lesson that separates people who've been burned from people who are about to be. Ship an upgrade with an image tag that doesn't exist:

```bash
helm upgrade dev ./flask -f values-dev.yaml --set image.tag=9.9-broken
```

> **Predict before you run:** the image `flask-app:9.9-broken` was never built. Does Helm report failure, or success?

```
Release "dev" has been upgraded. Happy Helming!
STATUS: deployed
REVISION: 6
```

**Helm says `deployed`.** It thinks the upgrade succeeded. Now look at reality:

```bash
kubectl get pods -l app.kubernetes.io/name=flask,app.kubernetes.io/instance=dev
```

```
NAME                          READY   STATUS             RESTARTS   AGE
dev-flask-<old>-...           1/1     Running            0          8m
dev-flask-<old>-...           1/1     Running            0          8m
dev-flask-<new>-...           0/1     ImagePullBackOff   0          30s
```

The new pod is stuck in `ImagePullBackOff` (the same failure you saw in Kubernetes) — Helm's "success" is nothing of the sort. Why did Helm lie?

> **By default, `helm upgrade` only checks that the API server *accepted* the manifests. It does not wait to see whether the pods actually become healthy.** The Deployment YAML was perfectly valid, the API accepted it, so Helm declared victory and returned. It never watched the rollout.

Your app is still up only because Kubernetes' rollout strategy won't kill the healthy old pods until a new one is ready — and a new one never will be. You're in a stuck, half-broken state that Helm believes is fine. Recover by rolling back to the last good revision:

```bash
helm rollback dev
kubectl get pods -l app.kubernetes.io/name=flask,app.kubernetes.io/instance=dev
```

The bad pod is gone and you're healthy again. But relying on *noticing* the problem yourself is no way to run production. Let's make Helm catch it.

---

## Chunk 9 — Making upgrades safe: `--wait` and `--atomic`

A few flags change Helm from "fire and forget" into "watch and verify":

- **`--wait`** — after applying, wait until the resources actually report ready. If they don't within the timeout, mark the release **failed** (instead of "deployed").
- **`--timeout 90s`** — how long to wait before giving up (default is 5 minutes).
- **`--atomic`** — implies `--wait`, and if it fails, **automatically rolls back** to the last good revision.
- **`--cleanup-on-fail`** — also delete any brand-new resources the failed upgrade created.

Re-run the exact same broken upgrade, but this time with `--atomic`:

```bash
helm upgrade dev ./flask -f values-dev.yaml --set image.tag=9.9-broken --atomic --timeout 90s
```

> **Predict before you run:** the image still doesn't exist. What will Helm do differently this time?

```
Error: UPGRADE FAILED: release dev failed, and has been rolled back due to atomic being set:
timed out waiting for the condition
```

This time Helm *waited*, saw the new pod never became ready, gave up after 90 seconds, and **rolled the release back for you**. It also exited with an error, so a CI pipeline would correctly fail the deploy. Check the record:

```bash
helm history dev
```

```
REVISION	STATUS    	CHART      	APP VERSION	DESCRIPTION
...
8       	failed    	flask-0.2.0	2.0        	Upgrade "dev" failed: timed out ...
9       	deployed  	flask-0.2.0	2.0        	Rollback to 7
```

The failed attempt is recorded as `failed`, and Helm's automatic rollback is the new live revision. `helm list` shows `deployed`, and the app kept serving the whole time.

> **The takeaway:** for anything that matters, upgrade with `--atomic --timeout <sensible>`. It turns "Helm said it worked but the site is down" into "Helm noticed, put it back, and told me." The plain `helm upgrade` is fine for local tinkering; `--atomic` is for real deploys.

---

## Chunk 10 — Cheat sheet

| Goal | Command |
|---|---|
| Apply changes to a release | `helm upgrade <r> ./flask -f values-<env>.yaml` |
| Install if missing, else upgrade (CI) | `helm upgrade --install <r> ./flask -f values-<env>.yaml` |
| Keep last install's values | add `--reuse-values` |
| List a release's revisions | `helm history <r>` |
| Roll back to a revision | `helm rollback <r> <revision>` |
| Roll back one step | `helm rollback <r>` |
| See the live rendered manifest | `helm get manifest <r>` |
| See a specific revision's manifest | `helm get manifest <r> --revision <n>` |
| See supplied / full values | `helm get values <r>` · `helm get values <r> --all` |
| Everything about a release | `helm get all <r>` |
| Find release state in the cluster | `kubectl get secret -l owner=helm,name=<r>` |
| Preview an upgrade (plugin) | `helm diff upgrade <r> ./flask -f ...` |
| Wait for health, else fail | add `--wait --timeout 90s` |
| Wait, and auto-roll-back on failure | add `--atomic --timeout 90s` |

**Two facts to burn in:** `helm upgrade` forgets your previous values — re-pass them. And plain `helm upgrade` doesn't wait for pods to be healthy — use `--atomic` when it matters.

---

## Chunk 11 — Checkpoint challenges

Do these from memory — no scrolling up.

**Challenge A — the vanishing config.** A teammate runs `helm upgrade dev ./flask --set replicaCount=4` and the upgrade fails complaining that `config.environment` is required, even though `dev` has been running with `environment: dev` for a week. Explain what happened in one sentence, and give the corrected command.

**Challenge B — history reading.** Given this `helm history`:
```
1  superseded  Install complete
2  superseded  Upgrade complete
3  deployed    Rollback to 1
```
Explain what the operator did, and what the *live* app configuration matches — revision 1, 2, or 3's contents? Then write the command to see the exact manifest currently deployed.

**Challenge C — the false success.** You upgrade with a typo'd image tag, Helm prints `STATUS: deployed`, but the site is (eventually) serving errors. Explain why Helm reported success, what protected you from an immediate outage, and the one flag you should have used so Helm would have caught it and undone it.

**Challenge D — the rollback that isn't enough.** An upgrade shipped a new app version *and* ran a migration that renamed a database column. The new version has a bug, so you `helm rollback` to the previous version. The app is still broken. Explain why, and name the Module-9 tool designed to handle this properly.

**Bonus question (mental model).** Helm stores each revision as a Secret in the namespace. Walk through what actually happens, in terms of those Secrets, when you run `helm rollback dev 2`: which Secret does it read, what new Secret does it create, and why does the *old* revision 3 Secret still exist afterward? Use that to explain why "rolling back" always moves the revision number *up*, never down.

---

*End of Module 8. You can now change a running app confidently — ship it, watch it, and undo it, with Helm doing the watching and undoing for you. Next: Module 9 — Hooks and Tests, where we solve the database-migration problem this module exposed: run a migration Job *before* the app rolls out using a pre-upgrade hook, add a `helm test` smoke check that runs after, and finally write a real `NOTES.txt` so the release tells its user how to reach it.*
