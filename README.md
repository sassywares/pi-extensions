# Pi Extensions

Each Pi extension lives in its own repository. This workspace mirror
(`sassywares/pi-extensions`) catalogs the products and will host shared
instructions and a reusable release workflow.

## Extensions

- [Scoop](https://github.com/sassywares/pi-scoop) — Web search and page reading
  for Pi with `web_search` and `web_fetch`. Not yet available to install.

## Releases

Release automation is not wired up yet. The plan is to include the version
bump in the product’s reviewed pull request. Once all required checks pass and
approvals are in, the PR will auto-merge. A qualifying merge will release only
that product.

## Migration

Copy first. Keep existing clones, legacy Pi configuration, and active historical
packages in place until the replacement is fully verified.
