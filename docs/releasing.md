# Releasing

Package versions are derived from Git tags with `versioningit` using tags like
`vX.Y.Z`. Pushing a matching tag triggers the PyPI release workflow, which
builds and checks the source distribution and wheel, then publishes through
PyPI trusted publishing using the `pypi` GitHub environment.

Configure the matching trusted publisher in the PyPI project settings before
the first release.
