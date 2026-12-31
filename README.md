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
It takes the newest release that is at least seven days old, for the packages in `uv.lock`, for the hooks and for uv itself.
To update the dependencies and re-sync your local environment in one step, run `make update`, which runs `make update-deps` and then `make init`.

The packages that Rubin Observatory publishes are exempt from the seven-day wait, so the command takes their newest release.
They are listed in the `UV_COOLDOWN_EXEMPT` variable in the `Makefile`: documenteer, rubin-gafaelfawr, rubin-nublado-client, rubin-repertoire, safir, safir-arq, and safir-logging.
To exempt another package that Rubin Observatory publishes, add its name to that variable.
To exempt any other package for a short time, see [When the wait blocks a release you need](#when-the-wait-blocks-a-release-you-need).

The wait is set on the `uv lock --upgrade` command in the `Makefile`.
Don't set `exclude-newer` under `[tool.uv]` in `pyproject.toml` instead: it would also apply to every `uv sync` and to Dependabot's own uv runs.

For the hooks, `make update-deps` runs `prek autoupdate --freeze --cooldown-days 7`, which moves each hook to its newest tag that is at least seven days old and updates the commit and the comment together.
It also passes the tag patterns in the `PREK_EXCLUDE_TAGS` variable of the `Makefile` as `--exclude-tag` options, so that a hook doesn't move to a pre-release tag such as `v4.0.0-alpha.8` or `10.0.0b4`.
Don't run a plain `prek autoupdate`: it replaces the commits with tags, and it takes a pre-release when it is the newest tag.

The command also sets the uv version that the GitHub Actions workflows (`UV_VERSION`) and the `Dockerfile` install to the uv release that `uv.lock` pins.
Nothing else changes those two, so the workflows and the image build use a new uv release only after a pull request made with `make update-deps`.

The Periodic CI workflow runs `make update-deps` before its tests, so it tests the releases that are past the wait.

#### When the wait blocks a release you need

`make update-deps` cannot take a release that is less than seven days old unless the package is exempt.
You see that in two ways:

- `pyproject.toml` requires such a release, because you or a Dependabot security update raised a requirement.
  `make update-deps` stops with "No solution found", and the Periodic CI workflow fails at its "Update dependencies" step, until the release is seven days old.
- `uv.lock` holds such a release and `pyproject.toml` does not require it, for example after a Dependabot security update of a package that only the lock names.
  `make update-deps` moves the package back to an older release.
  `uv lock --upgrade-package <name>` after `make update-deps` takes the newest release of that package again, but only until the next `make update-deps`.

To keep the release, exempt the package for now and pin it, in one commit:

1. In the `Makefile`, below the `UV_COOLDOWN_EXEMPT` list:

   ```make
   # Temporary: example-package 1.2.3 (released 2027-01-05).
   # Remove with its constraint in pyproject.toml after 2027-01-12:
   # https://github.com/lsst-sqre/noteburst/issues/<number>
   UV_COOLDOWN_EXEMPT += example-package
   ```

2. In `pyproject.toml`, add a `[tool.uv]` table above the `[tool.uv.sources]` table:

   ```toml
   [tool.uv]
   # Temporary: see UV_COOLDOWN_EXEMPT in the Makefile.
   constraint-dependencies = ["example-package==1.2.3"]
   ```

   The pin is needed.
   An exempt package gets its newest release with no wait, so without the pin a later `make update-deps` could take a release that is newer than the one you checked.

3. Open an issue to remove both, and link it in the `Makefile` comment.

Then run `make update-deps`, or `uv lock` to change no other package, and commit `uv.lock` with the two files.
`uv.lock` records the constraint, and `uv lock --check` fails until it does.

When the release is seven days old, delete the `+=` line and the constraint, and run `make update-deps`.

### Dependabot

Dependabot opens a grouped pull request each month for each of:

- the GitHub Actions;
- the Docker base image;
- the dependencies that `pyproject.toml` names, which it updates together with `uv.lock` (the `uv` updates);
- the hooks in `.pre-commit-config.yaml`, where it updates the commit and the comment of each pin together (the `pre-commit` updates).

Each of these updates waits seven days before it takes a release, like `make update-deps`.
Dependabot security updates don't wait.

Dependabot doesn't update these:

- A package that is only in `uv.lock`, and not named in `pyproject.toml`.
  It changes with `make update-deps` or with a Dependabot security update.
- `UV_VERSION` in the workflows and the uv image in the `Dockerfile`.
  A Dependabot pull request can raise the `uv` pin in `uv.lock`, or the version of the `uv-lock` hook, past the uv version that the workflows install.
  Nothing compares these versions, and the next `make update-deps` updates all of them.
