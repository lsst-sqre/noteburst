# Noteburst

Noteburst is a Rubin Science Platform service that coordinates running Jupyter Notebooks in a JupyterLab context.
Noteburst can be used by CI and monitoring services, as well as for applications that need to compute and render Jupyter Notebooks programatically.
[Times Square](https://times-square.lsst.io) uses Noteburst to render Jupyter Notebooks in the browser, for example.

## Links

- [User guide](https://noteburst.lsst.io)
- [SQR-065](https://sqr-065.lsst.io/) (design document)
- [Noteburst in Phalanx](https://phalanx.lsst.io/applications/noteburst/index.html)

## Development

`make init` installs the dependencies with uv and installs the Git hooks with prek.
prek runs the hooks in `.pre-commit-config.yaml`.
To run every hook on the whole tree, run `uv run --only-group=tox tox run -e lint`, which is what the `lint` job in CI runs.

### Hook pins

Each hook repository in `.pre-commit-config.yaml` is pinned to a commit, and a comment names the tag of that commit:

```yaml
rev: 3e8a8703264a2f4a69428a0aa4dcb512790b2c8c  # frozen: v6.0.0
```

The pin protects against a tag that is moved in the hook repository.
A pinned hook still installs its tool from PyPI.

### Updating dependencies and hooks

`make update-deps` updates `uv.lock`, the hooks, and the uv version in the workflows and the `Dockerfile`.
For the hooks it runs `prek autoupdate --freeze --cooldown-days 7`, which moves each hook to its newest tag that is at least seven days old and updates the commit and the comment together.
It also passes the tag patterns in the `PREK_EXCLUDE_TAGS` variable of the `Makefile` as `--exclude-tag` options, so that a hook doesn't move to a pre-release tag such as `v4.0.0-alpha.8` or `10.0.0b4`.
Don't run a plain `prek autoupdate`: it replaces the commits with tags, and it takes a pre-release when it is the newest tag.
The seven-day wait applies to the hooks only: `uv lock --upgrade` in the same target takes the newest release of every package in `uv.lock`.

Dependabot opens a grouped pull request each month for each of:

- the GitHub Actions;
- the Docker base image;
- the hooks in `.pre-commit-config.yaml`, where it updates the commit and the comment of each pin together (the `pre-commit` updates).

Each of these updates waits seven days before it takes a release.
Dependabot security updates don't wait.

`.github/dependabot.yml` has no entry for the Python dependencies in `uv.lock`, so `make update-deps` is what updates them.
A Dependabot update of the `uv-lock` hook can move that hook to a newer uv release than the one in `uv.lock`, in `UV_VERSION` in the workflows and in the `Dockerfile`.
Nothing compares these versions.
