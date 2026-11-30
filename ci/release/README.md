# Farmer Registry promotion version

Opening or reopening a same-repository `develop` to `staging` PR prepares the
version on `develop` once this workflow is present on `staging`. If the two
branches have the same version, the bot bumps the patch once. If `develop`
already has a different version, the bot leaves it alone.

Wait for the new PR head's checks and for Jenkins to publish a `develop` chart
from the exact tree the PR will merge. Then merge the promotion PR. Staging
inherits `init.yaml` and deploys `<version>-staging.<build>` using the existing
Jenkins promotion. The bot does not merge PRs or write to `staging`.

Set `FARMER_RELEASE_BOT_TOKEN` to a dedicated machine user's fine-grained
GitHub token restricted to this repository, with Contents: read/write and
permission to push to `develop`. The repository `GITHUB_TOKEN` is read-only
here and its pushes would not trigger normal develop checks.

For the first or an already-open promotion, dispatch **Prepare staging release
version** on `develop` with the PR number and exact current develop version
to increment. Rerunning with the same expected version does not increment twice.
