# Security

Report a vulnerability in this SDK or in the Click Ambassador API to **security@clickambassador.com**. Please do not
open a public issue for it.

Include what you found, how to reproduce it, and the version of the package (`clickambassador.__version__`). We
acknowledge reports within three working days and tell you when a fix is released.

Never include a real API token (`ca_org_...`, `ca_cre_...`, `cas_...`) in a report, an issue or a pull request. If
one was exposed, revoke it at https://clickambassador.com/developers (or with `client.tokens.revoke(id)`) first.

## Supported versions

The latest released version receives security fixes.

## Verifying a release

Every release artifact carries a build-provenance attestation made by this repository's release workflow:

```sh
gh attestation verify clickambassador-0.1.0-py3-none-any.whl --repo clickambassador/clickambassador-python
```
