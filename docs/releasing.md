# Releasing

Autonoma follows [Semantic Versioning](https://semver.org/). Work lands
under `## [Unreleased]` in `CHANGELOG.md`; a release moves it under a
version heading and tags the commit.

1. Pick the version. Before 1.0, a minor bump (`0.x.0`) may break config
   or the WebSocket event contract; a patch bump may not.
2. In `CHANGELOG.md`, rename `## [Unreleased]` to `## [X.Y.Z] - YYYY-MM-DD`
   and add a fresh empty `## [Unreleased]` above it.
3. Set `version = "X.Y.Z"` in `pyproject.toml`, then `uv lock`.
4. Check it: `python scripts/release_notes.py --check vX.Y.Z`.
5. Commit (`chore(release): vX.Y.Z`), merge to `main`, and tag that commit:

   ```bash
   git tag -a vX.Y.Z -m "vX.Y.Z"
   git push origin vX.Y.Z
   ```

The `Release` workflow re-runs the check, builds the sdist and wheel, and
publishes a GitHub release with the changelog section as its notes.
Deployment is separate: `deploy.yml` ships every push to `main`.
