# Pi Extensions

Each Pi extension lives in its own repository. This workspace mirror
(`sassywares/pi-extensions`) catalogs the products and hosts shared
instructions and a reusable release workflow.

## Extensions

- [Scoop](https://github.com/sassywares/pi-scoop) — Web search and page reading
  for Pi with `web_search` and `web_fetch`. Available on npm as `@sassywares/pi-scoop`.

With Node.js 22.19+ and Pi installed, run:

```sh
pi install npm:@sassywares/pi-scoop
```

Use only one copy of the tools. The legacy Sassywares bundle already includes both.

## Releases

Scoop’s [release runbook](release/README.md) covers the versioned PR,
read-only pack checks, and the pinned reusable workflow that published
`0.1.3` automatically after merge.

## Migration

Copy first. Keep existing clones, legacy Pi configuration, and active historical
packages in place until the replacement is fully verified.
