# Environments

All environments use the same `compose.yaml`, service definitions, and images.
`ENV` sets `APP_ENV` and selects `.env.<env>`. Use `ENV_FILE` to supply a
different path. `make test` defaults to `ENV=test`. Other targets, including
`make lint`, default to `ENV=dev`. An explicit `ENV` takes precedence.

In `dev`, `make lint` runs inside the running `app` container and checks the
mounted sources and lint configuration. It uses the tools and dependencies
already installed in that container. Rebuild the development stack when the
tool or dependency versions change. `make lint ENV=test` builds and checks an
image from the current checkout, as in CI.

Local `make test` mounts the same sources, tests, migrations, and project
configuration into a one-off container. It reuses the development image and
still verifies the isolated test database before running tests. Rebuild the
image when dependencies or the Dockerfile change. In CI, `make test` builds
and tests the image from the current checkout.

For `make lint` and `make test` with `ENV=test`, Compose loads `.env.dev`
when present for the shared settings, followed by `.env.test` for test
overrides. An explicit `ENV_FILE` supplies the interpolation settings by
itself.

| Environment | Default file | Values |
| --- | --- | --- |
| Development | `.env.dev` | Copy the template and fill in development values. |
| Tests | `.env.test` | Test overrides and the dedicated `TEST_POSTGRES_*` settings for `pytest`. |
| Staging | `.env.staging` | Staging settings. Inject credentials at deployment. |
| Production | `.env.production` | Production settings. Inject credentials at deployment. |

Commit `.env.example` as the list of supported keys. Runtime files stay out of
Git. Development can keep all its values in one ignored file. For deployment
through GitHub Actions, use separate GitHub Environments and map ordinary
settings from Variables and credentials from Secrets. Exported variables take
precedence during Compose interpolation. Keep secret values blank in templates.

The Compose CI job validates the shared definition using
`make config ENV=test ENV_FILE=.env.example` (and the other environment
selectors) with a dummy `POSTGRES_PASSWORD`. The `lint` and `test` jobs use the
same application fixture. The test job also writes an isolated test connection
to `.env.test` and prepares the test database on its fresh PostgreSQL server.

## Test database isolation

`make test-db` uses the local Compose PostgreSQL server and creates a database
owned by the dedicated test role. The role has no elevated privileges or role
memberships. This command replaces the application database's default
`PUBLIC` connect grant with explicit access for the application role. Other
roles that already have explicit grants retain them.

`make test` loads `.env.test` into the test process via `compose.test.yaml`.
The app database identified by `POSTGRES_DB` is the one that the test role
must be unable to connect to. Use different values for all three
`TEST_POSTGRES_*` settings. Pytest verifies the effective role and database access, applies
migrations to the test database and disables the real metering and broadcast
clients before running tests.
