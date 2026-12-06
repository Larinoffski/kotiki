# Environments

All environments use the same `compose.yaml`, service definitions, and images.
`ENV` sets `APP_ENV` and selects `.env.<env>`. Use `ENV_FILE` to supply a
different path.

| Environment | Default file | Values |
| --- | --- | --- |
| Development | `.env.dev` | Copy the template and fill in development values. |
| Tests | `.env.test` | Test settings and fake credentials if needed. |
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
same fixture. Stop the running stack before switching environments on the same
host.
