# Pi Extensions

Each Pi extension lives in its own repository. This workspace mirror
(`sassywares/pi-extensions`) catalogs the products and will host shared
instructions and a reusable release workflow.

## Extensions

- [Scoop](https://github.com/sassywares/pi-scoop) — Web search and page reading
  for Pi with `web_search` and `web_fetch`. Not yet available to install.

## Releases

Scoop’s [release runbook](release/README.md) covers the versioned PR,
read-only pack checks, and the pinned reusable workflow. Local dry runs are
not publication: public host delivery and npm activation are separate gates.

## Migration

Copy first. Keep existing clones, legacy Pi configuration, and active historical
packages in place until the replacement is fully verified.
