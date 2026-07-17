# Module 11 — Packaging and Distribution: `helm package` and OCI Registries

> **Hands-on rule:** type every command. Each block shows the command and what to expect. Your paths, digests, and IDs will differ — match the shape.
>
> **What this module is:** A chart in a folder on your machine helps exactly one person: you. To share it — with a teammate, or with a CI pipeline that deploys it — you package it into a single file and publish it somewhere others can fetch it. This module covers all of that: turning the chart into a `.tgz`, finally pinning down the difference between chart version and app version, publishing to an OCI registry (the same kind of registry that holds your Docker images), and signing a chart so people can trust it hasn't been tampered with.
>
> **Starting point:** the `flask` chart from Module 10 (chart version `0.2.0`, appVersion `2.0`), Docker Desktop running.

---

## Chunk 1 — `helm package`: make the artifact

`helm package` bundles a chart directory into one compressed file. Because our chart has dependencies, we first make sure they're pulled into `charts/`, then package:

```bash
helm dependency update ./flask
helm package ./flask
```

```
Successfully packaged chart and saved it to: /Users/you/helm-refresher/flask-0.2.0.tgz
```

(There's a shortcut that does both in one step: `helm package --dependency-update ./flask`.)

Notice the filename: **`flask-0.2.0.tgz`** — the chart name plus the *chart version*. Look inside to see what shipped:

```bash
tar tzf flask-0.2.0.tgz
```

```
flask/Chart.yaml
flask/Chart.lock
flask/values.yaml
flask/values.schema.json
flask/templates/_helpers.tpl
flask/templates/deployment.yaml
flask/templates/service.yaml
flask/templates/migration-job.yaml
flask/templates/pdb.yaml
flask/templates/NOTES.txt
flask/templates/tests/test-connection.yaml
flask/charts/postgres-0.1.0.tgz
flask/charts/redis-0.1.0.tgz
```

Everything's in there — templates, the schema, and the two subcharts bundled as their own `.tgz` files. The package is self-contained; whoever installs it doesn't need your `subcharts/` folder. Anything matching `.helmignore` was left out.

You can even install straight from the file, no registry needed:

```bash
helm install localtest ./flask-0.2.0.tgz -f values-dev.yaml --dry-run > /dev/null && echo "installs from the tgz"
```

That proves the artifact is complete. Now let's make it shareable.

---

## Chunk 2 — Chart version vs app version, finally

We've mentioned this distinction since Module 2 and dodged the details. Here they are, because packaging is where it actually matters.

> **`version`** (in `Chart.yaml`) is the version of the *chart* — the packaging, the templates, the values structure. It names the `.tgz` and it's what people select when they install. Bump it whenever you change *the chart*.
>
> **`appVersion`** is the version of the *software the chart deploys*. Bump it whenever *the app* changes. It's informational (and, in our chart, we wired it to drive the image tag and the `/version` label).

They move **independently**. Three real cases make it click:

- You fix a typo in a template. The app didn't change. → bump `version` `0.2.0` → `0.2.1`, leave `appVersion` at `2.0`.
- The app team ships `2.1` (a new image), chart structure unchanged. → bump `appVersion` `2.0` → `2.1`, and bump `version` too, because you edited `Chart.yaml`.
- You add a whole new configurable feature to the chart for the same app version. → `version` jumps (maybe `0.2.0` → `0.3.0`), `appVersion` stays.

The consumer chooses a **chart version** when installing (`--version 0.2.1`) and gets whatever `appVersion` that chart happens to ship. So: chart version is the handle people grab; appVersion tells them what's inside. Follow semver for the chart version — patch for fixes, minor for added features, major for breaking value changes — and your users can upgrade with confidence.

You can also set versions at package time without editing the file, which is handy in CI:

```bash
helm package ./flask --version 0.2.1 --app-version 2.0
```

---

## Chunk 3 — The old way, in one minute: HTTP chart repositories

For years, a Helm "repository" was just a web server hosting `.tgz` files plus an `index.yaml` that lists them. You'd generate the index and serve the folder:

```bash
helm repo index .           # builds index.yaml from the .tgz files here
```

Consumers then did exactly what you did with podinfo in Module 1: `helm repo add myrepo https://example.com/charts`, `helm repo update`, `helm install myrepo/flask`. That podinfo repo back in Module 1 was precisely this — a static folder of charts served over HTTP (GitHub Pages, in its case).

It still works and you'll meet it, but it means running and maintaining a web server and index. The modern approach skips all that by reusing infrastructure you already have.

---

## Chunk 4 — The modern way: OCI registries

Here's the connection to your Docker course. The registries that store your container images — Docker Hub, GitHub Container Registry, ECR, and so on — can now also store Helm charts, using the same OCI standard. No `index.yaml`, no separate web server: a chart is just another artifact next to your images.

To try it without needing any account, run a throwaway registry locally — the same `registry:2` image you'd use for Docker images:

```bash
docker run -d -p 5000:5000 --name helm-registry registry:2
```

Now push the chart. Because this local registry speaks plain HTTP (not HTTPS), we add `--plain-http`:

```bash
helm push flask-0.2.0.tgz oci://localhost:5000/charts --plain-http
```

```
Pushed: localhost:5000/charts/flask:0.2.0
Digest: sha256:...
```

Read that reference: the chart landed at `localhost:5000/charts/flask`, tagged `0.2.0` (its chart version). You *push the `.tgz`*, and Helm figures out the name and tag from the chart itself.

Against a *real* registry you'd log in first and drop `--plain-http` (real registries use HTTPS):

```bash
# example only — needs a real account/token:
helm registry login ghcr.io -u YOUR_USER
helm push flask-0.2.0.tgz oci://ghcr.io/YOUR_USER
```

Same command, same idea — the only differences are the host and a login step.

---

## Chunk 5 — Pull and install from a registry

Now consume the chart the way a teammate would — by its OCI address, with no local copy. First peek at it without downloading the whole thing:

```bash
helm show chart oci://localhost:5000/charts/flask --version 0.2.0 --plain-http
```

```
apiVersion: v2
name: flask
version: 0.2.0
appVersion: "2.0"
...
```

Download the `.tgz` if you want it on disk:

```bash
helm pull oci://localhost:5000/charts/flask --version 0.2.0 --plain-http
```

Or install directly from the registry — no clone, no local folder:

```bash
helm install oci-test oci://localhost:5000/charts/flask --version 0.2.0 \
  -f values-dev.yaml --plain-http
```

```
NAME: oci-test
STATUS: deployed
REVISION: 1
```

```bash
helm list
```

You'll see `oci-test` alongside `dev` — a full Flask + Redis + Postgres release, installed straight from the registry. That's distribution working: the chart is now something anyone (or any pipeline) can `helm install` by address. Clean it up:

```bash
helm uninstall oci-test
```

---

## Chunk 6 — Depending on a chart from a registry

Dependencies (Module 7) can come from OCI too. Instead of a `file://` path, you point the dependency at the registry:

```yaml
dependencies:
  - name: postgres
    version: "0.1.0"
    repository: "oci://localhost:5000/charts"
```

Then `helm dependency update` pulls it from the registry into `charts/`, exactly like before. (For a plain-HTTP registry you'd need Helm configured to allow it; real HTTPS registries need nothing extra.) This is how teams share subcharts across many projects: publish the database chart once to a registry, and every app depends on it by version. Same `dependencies:` block, same `charts/` folder, same `Chart.lock` — only the `repository` changed.

---

## Chunk 7 — Provenance and signing (what, why, when)

Distribution raises a trust question: how does someone know the `.tgz` they pulled is really yours and hasn't been altered? That's what **provenance** solves. When you sign a chart, Helm writes a companion `.prov` file containing the chart's hash, signed with your GPG key.

- **What:** `helm package --sign` produces `flask-0.2.0.tgz` *and* `flask-0.2.0.tgz.prov`.
- **Why:** the `.prov` proves two things — the chart hasn't changed since signing (integrity), and it came from someone holding your private key (authorship).
- **When:** any chart you publish for others to depend on, especially anything security-sensitive.

The commands (this part needs a GPG key, and GPG setup is fiddly, so treat it as optional):

```bash
# one-time: make a key and export it in the legacy format Helm reads
gpg --quick-generate-key "Chart Signer <you@example.com>"
gpg --export-secret-keys > ~/.gnupg/secring.gpg

# sign at package time
helm package ./flask --sign --key 'Chart Signer' --keyring ~/.gnupg/secring.gpg
```

That yields the `.tgz` and a `.tgz.prov`. A consumer who has your *public* key can then check it:

```bash
helm verify flask-0.2.0.tgz --keyring ~/.gnupg/pubring.gpg
```

Verification with no output means it passed; a mismatch fails loudly. You can also verify at install time with `helm install --verify`. The key point to remember even if you skip the hands-on: a signed chart plus its `.prov` file lets anyone confirm they're installing exactly what you published.

---

## Chunk 8 — Cheat sheet

| Goal | Command |
|---|---|
| Package a chart to a `.tgz` | `helm package ./<chart>` |
| Package and refresh deps together | `helm package --dependency-update ./<chart>` |
| Override versions at package time | `helm package ./<chart> --version X --app-version Y` |
| See what's inside a package | `tar tzf <chart>-<ver>.tgz` |
| Install from a local `.tgz` | `helm install <r> ./<chart>-<ver>.tgz` |
| Build a classic HTTP repo index | `helm repo index .` |
| Run a local OCI registry | `docker run -d -p 5000:5000 registry:2` |
| Log in to a real registry | `helm registry login <host> -u <user>` |
| Push a chart (OCI) | `helm push <tgz> oci://<host>/<ns>` (`--plain-http` for local) |
| Inspect a chart in a registry | `helm show chart oci://<host>/<ns>/<chart> --version X` |
| Download a chart from a registry | `helm pull oci://<host>/<ns>/<chart> --version X` |
| Install straight from a registry | `helm install <r> oci://<host>/<ns>/<chart> --version X` |
| Sign a chart | `helm package ./<chart> --sign --key <name> --keyring <path>` |
| Verify a signed chart | `helm verify <tgz> --keyring <pubkeyring>` |

**Remember:** the `.tgz` is named and tagged by the *chart version*; `appVersion` rides along inside. OCI registries are the same registries that hold your images — one place for both.

---

## Chunk 9 — Checkpoint challenges

Do these from memory — no scrolling up.

**Challenge A — version bumps.** For each change, say which of `version` / `appVersion` you'd bump (one, the other, or both): (1) you rename a value from `config.welcomeMessage` to `config.banner`; (2) the app team ships a new image, `flask-app:2.1`, and you update `appVersion`; (3) you fix indentation in a template. What will the resulting `.tgz` filename look like in case (1) if you started at `0.3.0`?

**Challenge B — ship and consume.** Package the chart, push it to your local registry, and then install it *by its OCI address* (not from the folder) as a release called `ship-test`, into the `demo` namespace, using `values-dev.yaml`. Confirm it's running with `helm list`, then remove it.

**Challenge C — old vs new.** A teammate asks why you didn't set up a classic HTTP chart repo with an `index.yaml`. Give the two-sentence case for using an OCI registry instead, and name one thing the OCI approach lets you avoid running.

**Challenge D — trust.** You publish a chart and a colleague pulls it. Explain what the `.prov` file lets them check, which key they need to do it, and the one flag that makes `helm install` verify it automatically.

**Bonus question (mental model).** Your packaged `flask-0.2.0.tgz` bundled `postgres-0.1.0.tgz` and `redis-0.1.0.tgz` inside its `charts/` folder. Suppose you push `flask` to the registry, then a month later fix a bug in the Postgres subchart and bump it to `0.1.1`. Does the already-published `flask-0.2.0` change? What must you do so consumers get the fixed Postgres — and what does that tell you about why `Chart.lock` and re-packaging matter? Tie it back to how a `.tgz` is a *frozen snapshot*, not a live link.

---

*End of Module 11. Your chart is now a versioned, signable artifact living in a registry, installable by address the same way you pull a Docker image. Next: Module 12 — Helm in the Real World, where we look at how teams actually run this at scale: patching charts you don't own with post-rendering, managing many releases with helmfile, how GitOps tools like Argo CD and Flux consume charts, and the umbrella-vs-per-service decision.*
