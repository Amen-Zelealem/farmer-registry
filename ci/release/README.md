# Farmer Registry release version

Staging promotes the current version without modifying its source tree. After
`Checks` passes on a staging push from a merged `develop → staging` pull
request, the version bot increments the patch version on `develop` for the
next promotion. This is independent of the Jenkins deployment outcome.

Set `FARMER_RELEASE_BOT_TOKEN` to a dedicated machine user's fine-grained
GitHub token restricted to this repository with Contents: read/write and
permission to push to `develop`. Do not use `GITHUB_TOKEN` for the write:
its push would not start the normal develop checks. Without the secret the
workflow logs a warning and does not write. Rerun the workflow after configuring
it or if `develop` moved while the workflow was committing. An already-advanced
version is left unchanged.
