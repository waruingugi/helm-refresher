# Module 1 — Why Helm Exists: From `kubectl apply` to Releases

> **Hands-on rule:** type every command. Reading is not learning here; your fingers need to learn the verbs. Every code block shows the command *and* what to expect, so you always know whether you're on track. (Version numbers and IDs in the expected output will differ from yours — that's fine. You're matching the *shape*, not the digits.)
>
> **Environment:** macOS + Docker Desktop with Kubernetes enabled (the single-node kubeadm cluster). Where the Mac changes things, it's called out.
>
> **What this module is:** the first half builds a small stage for Helm to perform on — a Flask + Redis + Postgres stack on raw Kubernetes manifests. We move *fast* through it and assume your Kubernetes from the prior course; we are not here to teach Kubernetes again. The second half is the real subject: what Helm is, why it exists, and your first releases.

---

## Chunk 1 — Building the stage: a tiny app on raw manifests

We need something real for Helm to manage. The smallest thing that still exercises everything Helm is good at is a **three-tier app**: a web service that talks to a cache and a database. That shape — web + cache + db — is the only reason later modules on dependencies and migrations have anything real to bite on. So we build it once, here, and then never touch the application code again. The app is a *vehicle, not a subject*.

Make a working directory and drop in three files.

**`app.py`** — about forty lines. One page that bumps a Redis counter and records a row in Postgres, plus a health endpoint and a version endpoint (that last one will matter a lot in Module 8, when we want upgrades and rollbacks to *visibly* change behavior).

```python
import os
from flask import Flask, jsonify
import redis
import psycopg2

app = Flask(__name__)
VERSION = os.environ.get("APP_VERSION", "1.0")
WELCOME = os.environ.get("WELCOME_MESSAGE", "Hello from Flask")

def redis_client():
    return redis.Redis(host=os.environ.get("REDIS_HOST", "redis"), port=6379, decode_responses=True)

def db_conn():
    return psycopg2.connect(
        host=os.environ.get("POSTGRES_HOST", "postgres"),
        dbname=os.environ.get("POSTGRES_DB", "appdb"),
        user=os.environ.get("POSTGRES_USER", "appuser"),
        password=os.environ.get("POSTGRES_PASSWORD", ""),
    )

@app.route("/")
def index():
    hits = redis_client().incr("hits")
    conn = db_conn()
    cur = conn.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS visits (id SERIAL PRIMARY KEY)")
    cur.execute("INSERT INTO visits DEFAULT VALUES")
    cur.execute("SELECT count(*) FROM visits")
    visits = cur.fetchone()[0]
    conn.commit(); cur.close(); conn.close()
    return jsonify(message=WELCOME, version=VERSION, redis_hits=hits, db_visits=visits)

@app.route("/healthz")
def healthz():
    return jsonify(status="ok")

@app.route("/version")
def version():
    return jsonify(version=VERSION)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
```

> One smell to name out loud: creating the table inside the request handler is a hack. Schema setup belongs in a **migration that runs before the app**, and that's exactly the story of Module 9's `pre-upgrade` hook. For now it keeps setup to one file.

**`requirements.txt`**

```
flask==3.0.3
redis==5.0.8
psycopg2-binary==2.9.9
```

**`Dockerfile`**

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
EXPOSE 5000
CMD ["python", "app.py"]
```

(The Flask dev server is fine for a demo; in production you'd front it with gunicorn. Not our concern today.)

Build the image:

```bash
docker build -t flask-app:1.0 .
```

```
 => => naming to docker.io/library/flask-app:1.0
```

**The macOS detail that saves you a registry round-trip:** Docker Desktop's Kubernetes shares Docker's image store, so an image you just built locally is *immediately* usable by the cluster — no push, no pull — as long as you don't force a pull. That's why the Deployment below sets `imagePullPolicy: IfNotPresent`. On a real remote cluster you'd push `flask-app:1.0` to a registry first; we'll do exactly that for *charts* in Module 11.

---

## Chunk 2 — The raw manifests

Make a `k8s/` subfolder. Five resources across four files. Read them once — you've seen all of this before — then we apply and move on.

**`k8s/config.yaml`** — the configuration, split the way Kubernetes wants it: non-secret values in a ConfigMap, the password in a Secret.

```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: app-config
data:
  WELCOME_MESSAGE: "Hello from the raw-manifest stack"
  POSTGRES_DB: appdb
  POSTGRES_USER: appuser
---
apiVersion: v1
kind: Secret
metadata:
  name: app-secret
type: Opaque
stringData:
  POSTGRES_PASSWORD: supersecret
```

**`k8s/postgres.yaml`**

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: postgres
spec:
  replicas: 1
  selector:
    matchLabels:
      app: postgres
  template:
    metadata:
      labels:
        app: postgres
    spec:
      containers:
        - name: postgres
          image: postgres:16-alpine
          ports:
            - containerPort: 5432
          env:
            - name: POSTGRES_DB
              valueFrom:
                configMapKeyRef: { name: app-config, key: POSTGRES_DB }
            - name: POSTGRES_USER
              valueFrom:
                configMapKeyRef: { name: app-config, key: POSTGRES_USER }
            - name: POSTGRES_PASSWORD
              valueFrom:
                secretKeyRef: { name: app-secret, key: POSTGRES_PASSWORD }
---
apiVersion: v1
kind: Service
metadata:
  name: postgres
spec:
  selector:
    app: postgres
  ports:
    - port: 5432
      targetPort: 5432
```

**`k8s/redis.yaml`**

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: redis
spec:
  replicas: 1
  selector:
    matchLabels:
      app: redis
  template:
    metadata:
      labels:
        app: redis
    spec:
      containers:
        - name: redis
          image: redis:7-alpine
          ports:
            - containerPort: 6379
---
apiVersion: v1
kind: Service
metadata:
  name: redis
spec:
  selector:
    app: redis
  ports:
    - port: 6379
      targetPort: 6379
```

**`k8s/flask.yaml`**

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: flask
spec:
  replicas: 2
  selector:
    matchLabels:
      app: flask
  template:
    metadata:
      labels:
        app: flask
    spec:
      containers:
        - name: flask
          image: flask-app:1.0
          imagePullPolicy: IfNotPresent
          ports:
            - containerPort: 5000
          env:
            - name: APP_VERSION
              value: "1.0"
            - name: WELCOME_MESSAGE
              valueFrom:
                configMapKeyRef: { name: app-config, key: WELCOME_MESSAGE }
            - name: REDIS_HOST
              value: redis
            - name: POSTGRES_HOST
              value: postgres
            - name: POSTGRES_DB
              valueFrom:
                configMapKeyRef: { name: app-config, key: POSTGRES_DB }
            - name: POSTGRES_USER
              valueFrom:
                configMapKeyRef: { name: app-config, key: POSTGRES_USER }
            - name: POSTGRES_PASSWORD
              valueFrom:
                secretKeyRef: { name: app-secret, key: POSTGRES_PASSWORD }
          readinessProbe:
            httpGet: { path: /healthz, port: 5000 }
            initialDelaySeconds: 5
            periodSeconds: 5
---
apiVersion: v1
kind: Service
metadata:
  name: flask
spec:
  selector:
    app: flask
  ports:
    - port: 8080
      targetPort: 5000
```

Now stand it up. We'll keep everything in a dedicated namespace so cleanup is trivial later, and set that namespace as our context default so we don't type `-n demo` on every command for the rest of the module:

```bash
kubectl create namespace demo
kubectl config set-context --current --namespace=demo
kubectl apply -f k8s/
```

```
configmap/app-config created
secret/app-secret created
deployment.apps/flask created
service/flask created
deployment.apps/postgres created
service/postgres created
deployment.apps/redis created
service/redis created
```

Watch it come alive (give Postgres a few seconds on first boot):

```bash
kubectl get pods
```

```
NAME                        READY   STATUS    RESTARTS   AGE
flask-7c9d8f6b5-2xkpz       1/1     Running   0          25s
flask-7c9d8f6b5-q4m7n       1/1     Running   0          25s
postgres-6b4c5d7f8-h9wzt    1/1     Running   0          25s
redis-5f8b9c6d4-tk2pl       1/1     Running   0          25s
```

Prove the whole chain works — port-forward the Flask service and hit it:

```bash
kubectl port-forward svc/flask 8080:8080
```

In a second terminal:

```bash
curl localhost:8080/
```

```json
{"db_visits":1,"message":"Hello from the raw-manifest stack","redis_hits":1,"version":"1.0"}
```

Curl it a few more times and watch `redis_hits` and `db_visits` climb — the cache and the database are both wired in. `Ctrl+C` the port-forward when you're done. **The stage is built.** Everything from here is about how we *manage* this thing.

---

## Chunk 3 — Feeling the pain: where `kubectl apply -f .` stops scaling

Right now you manage this app with `kubectl apply -f k8s/`. For one stack on one cluster, honestly, that's fine. The trouble starts the moment reality shows up. Let's provoke it.

### Pain 1 — the stack has no identity

Ask Kubernetes a simple question: *"what applications are installed here, and what version?"*

```bash
kubectl get all
```

You get a list of **resources** — deployments, pods, services, replicasets. Nothing in that output says *"these belong to one application called the demo stack, and it's version 1.0."* Kubernetes sees four Deployments and four Services; it has no concept that they're one shippable unit. There's no `kubectl list-apps`, no `kubectl uninstall demo`. The "application" exists only in your head and in a folder of files.

### Pain 2 — configuration is hardcoded and scattered

Suppose you now need a **second copy** for staging, with a different welcome message, one Flask replica instead of two, and a different database name. Where do those values live?

- welcome message and DB name → `config.yaml`
- replica count and image tag → `flask.yaml`
- the names `flask`, `postgres`, `redis` → repeated across *every* file as resource names, selector labels, and service names

To make a staging copy you'd duplicate the whole folder and hand-edit names and values across five files, praying you don't miss one. There is no knob to turn. The configuration is *baked into the manifests.*

### Pain 3 — no undo for the whole stack

Let's ship a bad change, the way you really would: a typo in the image tag. Edit `k8s/flask.yaml` and change the image line to a tag that doesn't exist:

```yaml
          image: flask-app:2.0      # <-- this image was never built
```

> **Predict before you run:** you're about to re-apply. What happens to the two currently-running Flask pods — do they die immediately, or keep serving while the new ones fail?

```bash
kubectl apply -f k8s/
kubectl get pods
```

```
NAME                        READY   STATUS             RESTARTS   AGE
flask-7c9d8f6b5-2xkpz       1/1     Running            0          6m
flask-6d5f9988c7-bb4ld      0/1     ImagePullBackOff   0          20s
postgres-6b4c5d7f8-h9wzt    1/1     Running            0          6m
redis-5f8b9c6d4-tk2pl       1/1     Running            0          6m
```

A new pod is stuck in `ImagePullBackOff` (you met this in the Kubernetes course — Kubernetes can't pull `flask-app:2.0` because it doesn't exist). The Deployment's rollout strategy is protecting you: it won't kill the healthy old pod until a new one is ready, so the app still serves. But the *desired state is now broken*, and you want to get back to the last good state. How?

Your options, honestly:

- Edit `flask.yaml` back to `:1.0` and re-apply. (Works — but you have to *remember* what the good value was, and find it.)
- `kubectl rollout undo deployment/flask`. This genuinely exists and works — **for that one Deployment.** It knows nothing about your ConfigMap, your Secret, or the other two Deployments.

And that's the heart of it: Kubernetes can roll back a *single Deployment*, but it has no memory that these five resources are **one application with a history of versions**. There's no "put the whole stack back the way it was at 2pm." Fix the file back to `:1.0` now and re-apply to get clean:

```bash
# (set the image back to flask-app:1.0 in k8s/flask.yaml first)
kubectl apply -f k8s/
```

So we have three missing verbs: a stack has no **identity**, no **knobs**, and no **stack-level history/rollback**. Hold those three thoughts. Helm is, almost exactly, the tool that supplies them.

---

## Chunk 4 — What Helm actually is

> **Mental model (the one that powers the whole course):**
> A **chart** is a packaged, parameterized template of Kubernetes manifests — frozen, shareable, versioned. A **release** is one *installed instance* of a chart in a cluster, with a name and a revision history. **One chart, many releases. Uninstall a release, the chart is untouched.**
>
> If Docker taught you "image is the class, container is the instance" — this is the same shape one level up. **Chart is to image as release is to container.**

Helm is the **package manager for Kubernetes**. Four words of vocabulary carry the rest of the course:

**Chart — *what it is:*** a folder (or a `.tgz` of one) containing templated manifests, some metadata, and a file of default values. ***Why it exists:*** it solves Pain 1 and Pain 2 at once — the chart gives your stack a single identity (a name and a version) and replaces hardcoded values with knobs. ***When you reach for it:*** any time "an application" is really several manifests that ship and change together.

**Release — *what it is:*** the result of installing a chart into a cluster. It has a name you choose (e.g. `demo`), and every change you make creates a new numbered **revision**. ***Why:*** this is Pain 3 solved — Helm remembers every version of the installed stack, so rolling the whole thing back is one command. ***When:*** every install, every upgrade, every "put it back."

**Repository — *what it is:*** a place charts are published and pulled from, exactly like a registry is for images. ***Why:*** so you can `helm install` someone's battle-tested Postgres instead of writing your own. ***When:*** consuming third-party software (this module) and, later, publishing your own (Module 11).

**Values — *what it is:*** the knobs. A chart ships sensible defaults; you override them per environment. ***Why:*** one chart, many environments, zero copy-paste. ***When:*** every install where dev and prod differ — which is always (the whole of Module 4).

---

## Chunk 5 — The architecture that matters (and the Tiller ghost)

You will, very soon, read a blog post that tells you to run `helm init` and "install Tiller into your cluster." **Close that tab.** That's Helm 2, and it's gone.

Here's the only architecture you need to hold:

**Helm 3 is a client-only command-line tool.** There is no Helm server component running in your cluster. When you run `helm install`, the `helm` binary on your Mac reads your chart, renders the templates into plain Kubernetes YAML, and sends that YAML to the Kubernetes API server using the *same kubeconfig credentials `kubectl` uses.* Helm can do nothing you couldn't do with `kubectl` — it just does it as a coordinated, named, versioned unit.

**Where does a release "live," then?** Helm needs to remember what it installed and the history of revisions. It stores that record **inside the cluster, as a Secret**, in the release's namespace. We'll actually find and read that Secret in Module 8 — it's how `helm history` and `helm rollback` work with no server involved.

***Why this matters now:*** Helm 2's Tiller was a privileged in-cluster service that, misconfigured, handed cluster-admin to anyone who could reach it — a notorious security headache. Helm 3 deleting it is why setup is just "install a CLI." If a tutorial mentions Tiller, `helm init`, or "the Tiller pod," it predates Helm 3 and its advice is stale.

---

## Chunk 6 — Install Helm, and meet it as a consumer

```bash
brew install helm
helm version
```

```
version.BuildInfo{Version:"v3.x.x", GitCommit:"...", GitTreeState:"clean", GoVersion:"go1.x"}
```

One block, client only — no `Server:` half, because there is no server. (Contrast `docker version` from the Docker course, which always showed two halves. The absence here *is* the lesson from Chunk 5.)

The fastest way to internalize charts/releases/repos is to be a *user* before you're an author — the same way you ran other people's Docker images long before you wrote a Dockerfile. So let's install something real.

A repository is a URL Helm can pull charts from. Add one and refresh its index:

```bash
helm repo add podinfo https://stefanprodan.github.io/podinfo
helm repo update
```

```
"podinfo" has been added to your repositories
...
Update Complete. ⎈Happy Helming!⎈
```

> **Why podinfo and not, say, a Redis chart?** Charts absolutely exist for every piece of our stack — try `helm search hub redis` in a moment and you'll see dozens. But for a *first* hands-on install we want something tiny, with a web UI you can see in a browser, that won't get tangled in any vendor's shifting distribution terms. `podinfo` is the de-facto standard Helm demo app for exactly this. The **verbs you're about to learn are identical for every chart on earth** — that's the whole point of a package manager.

Two flavours of search. The first looks inside repos you've added; the second searches Artifact Hub, the public index of *thousands* of published charts:

```bash
helm search repo podinfo
```

```
NAME            	CHART VERSION	APP VERSION	DESCRIPTION
podinfo/podinfo 	6.x.x        	6.x.x      	Podinfo Helm chart for Kubernetes
```

```bash
helm search hub redis --max-col-width 60
```

```
URL                                              	CHART VERSION	APP VERSION	DESCRIPTION
https://artifacthub.io/packages/helm/.../redis   	...          	...        	...
... (many results)
```

Notice the chart already has **two** version numbers: a `CHART VERSION` and an `APP VERSION`. They're different things — the version of the *packaging* versus the version of the *software inside*. That distinction trips people up; we'll pin it down properly in Module 11. File it away.

Before installing anything, *look at what you're about to get.* This is a habit worth building from day one — never guess a chart's knobs, read them:

```bash
helm show chart podinfo/podinfo      # the metadata: name, version, description
helm show values podinfo/podinfo     # the knobs and their defaults — the source of truth
```

`helm show values` is the answer to "what can I configure?" for *any* chart. Skim the output; spot `replicaCount` and a `ui:` block with a `message:`. We're about to turn both of those knobs.

---

## Chunk 7 — Your first release

> **Predict before you run:** you're about to `helm install` a chart named `podinfo` under the release name `demo-web`. After it finishes, what will `kubectl get pods` show that wasn't there before — and will it land in the `demo` namespace alongside your Flask stack, or somewhere else?

```bash
helm install demo-web podinfo/podinfo
```

```
NAME: demo-web
LAST DEPLOYED: Tue Jun 23 ...
NAMESPACE: demo
STATUS: deployed
REVISION: 1
NOTES:
1. Get the application URL by running these commands:
   kubectl port-forward svc/demo-web-podinfo 8080:9898
```

A lot just happened in one command. `demo-web` is the **release name** you chose (your handle on this install — the parallel to `--name` on `docker run`). `REVISION: 1` is the start of its history. And those `NOTES:` at the bottom didn't come from Helm — they're rendered from a template *inside the chart*, the author's way of telling you how to use what you just installed. (You'll write your own NOTES in Module 9.)

See it as Helm sees it, then as Kubernetes sees it:

```bash
helm list
```

```
NAME    	NAMESPACE	REVISION	UPDATED	STATUS  	CHART        	APP VERSION
demo-web	demo     	1       	...    	deployed	podinfo-6.x.x	6.x.x
```

```bash
kubectl get pods,svc
```

```
NAME                                READY   STATUS    RESTARTS   AGE
pod/demo-web-podinfo-...            1/1     Running   0          30s
pod/flask-...                       1/1     Running   0          15m
... (your flask/redis/postgres pods are still here, untouched)
```

There's the contrast that makes the whole tool click. `helm list` answers the exact question Kubernetes couldn't in Chunk 3: *what applications are installed here, and what version?* One row, one name, one version — **identity** (Pain 1, solved). Meanwhile `kubectl get pods` shows the podinfo pod living happily next to your hand-rolled Flask stack; Helm-managed and hand-managed resources coexist in the same namespace.

Get the full status of just this release any time:

```bash
helm status demo-web
```

See it run — follow the chart's own instructions:

```bash
kubectl port-forward svc/demo-web-podinfo 9898:9898
# then in another terminal:
curl localhost:9898
```

```json
{ "message": "greetings from podinfo v6.x.x", ... }
```

Now turn a **knob**. This is Pain 2 dissolving. Uninstall and reinstall with two values overridden — a custom message and three replicas instead of one — using `--set`:

```bash
helm uninstall demo-web
helm install demo-web podinfo/podinfo \
  --set replicaCount=3 \
  --set ui.message="this came from a Helm value"
```

```bash
kubectl get pods -l app.kubernetes.io/name=podinfo
```

```
NAME                                READY   STATUS    RESTARTS   AGE
demo-web-podinfo-...                1/1     Running   0          20s
demo-web-podinfo-...                1/1     Running   0          20s
demo-web-podinfo-...                1/1     Running   0          20s
```

Three replicas, because you *asked* — no file editing, no folder duplication. The same chart produced a different deployment because you fed it different values. Port-forward again and you'll see your custom message in the response. (`--set` is the quick-and-dirty way in; for real configuration you'll use values *files*, which is the whole of Module 4. Don't worry that `--set` feels clumsy — it's meant to.)

---

## Chunk 8 — One chart, many releases

The mental model from Chunk 4 said *one chart, many releases.* Don't take my word for it — make it true. Install the **same chart again** under a **different name**:

> **Predict before you run:** after the next command, how many rows will `helm list` show, and will the new release disturb the `demo-web` one that's already running?

```bash
helm install demo-web-blue podinfo/podinfo --set ui.message="I am the blue release"
helm list
```

```
NAME         	NAMESPACE	REVISION	STATUS  	CHART        	APP VERSION
demo-web     	demo     	1       	deployed	podinfo-6.x.x	6.x.x
demo-web-blue	demo     	1       	deployed	podinfo-6.x.x	6.x.x
```

Two independent releases, stamped from one chart, each with its own name, its own values, its own pods, its own revision history — exactly like running `docker run` twice from one image gives you two independent containers. The chart is a template; each release is a living instance of it.

Now tear down. `kubectl delete -f k8s/` only works for the raw stack because you still happen to hold the exact files that created it. A release needs none of that — Helm knows precisely what it created:

```bash
helm uninstall demo-web
helm uninstall demo-web-blue
helm list
```

```
NAME	NAMESPACE	REVISION	UPDATED	STATUS	CHART	APP VERSION
```

Empty. Both releases and every resource they created — gone, cleanly, by name. That clean **uninstall-by-identity** is the third missing verb from Chunk 3 (well, the first — identity — and it makes history and rollback in Module 8 possible).

Your Flask stack is still running through all of this (`kubectl get pods` to confirm). Leave it up — Module 2 takes it apart and rebuilds it *as a chart*, and you'll want it there to compare against.

---

## Chunk 9 — Command cheat sheet

| Goal | Command |
|---|---|
| Check Helm (client only — no server) | `helm version` |
| Add a chart repository | `helm repo add <name> <url>` |
| Refresh repo indexes | `helm repo update` |
| List added repos | `helm repo list` |
| Search added repos | `helm search repo <term>` |
| Search Artifact Hub (the whole ecosystem) | `helm search hub <term>` |
| Read a chart's metadata | `helm show chart <repo>/<chart>` |
| Read a chart's knobs + defaults | `helm show values <repo>/<chart>` |
| Install a release | `helm install <release> <repo>/<chart>` |
| Install with overridden values | `helm install <release> <chart> --set key=val` |
| List installed releases (this namespace) | `helm list` |
| List releases across all namespaces | `helm list -A` |
| Full status of a release | `helm status <release>` |
| Remove a release (clean, by name) | `helm uninstall <release>` |
| *(spiral)* See what Helm created | `kubectl get pods,svc` |
| *(spiral)* Reach a Service locally | `kubectl port-forward svc/<name> <local>:<svc>` |

---

## Chunk 10 — Checkpoint challenges

Do these from memory — no scrolling up.

**Challenge A — the consumer loop.** A teammate says "just install podinfo, I need three of them with the message `staging`."
1. Make sure the `podinfo` repo is present and its index is fresh.
2. Before installing, print the chart's available knobs and confirm the names for replica count and UI message.
3. Install a release named `staging-web` with three replicas and the message `staging`.
4. In one command each: confirm the release exists (Helm's view) and that three pods are running (Kubernetes' view).
5. Read the release's full status.
6. Uninstall it and prove it's gone.

**Challenge B — one chart, two releases.**
1. From the single `podinfo` chart, install two releases — `app-a` and `app-b` — each with a *different* UI message.
2. Show both in one `helm list`.
3. Prove they're independent: change nothing about `app-a` while you `helm uninstall app-b`, then list again and confirm `app-a` is untouched.
4. Clean up.

**Bonus question (mental model).** You can `helm uninstall demo-web` and every resource that release created vanishes cleanly, by name. But to remove your raw Flask stack you must run `kubectl delete -f k8s/` and *still have the original folder of files.* In terms of this module's vocabulary — chart, release, and where release state is stored — what does Helm know about the podinfo install that Kubernetes does not know about your Flask stack? And which of the three "missing verbs" from Chunk 3 does that knowledge unlock?

---

*End of Module 1. Your raw Flask + Redis + Postgres stack is still running — that's deliberate. Next: Module 2 — Anatomy of a Chart, where we run `helm create`, take apart every file it generates, and meet `helm template`, the single most useful command in the entire course.*
