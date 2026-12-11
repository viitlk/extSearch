# Release checklist

Publishing requires the maintainer's decision and repository/PyPI access.
Do not interpret local build artifacts as a published release.

1. Run offline tests on supported Python versions, Ruff, and build distributions.
2. Install the built wheel into a fresh environment **outside the source tree**.
   Check `doctor`, CLI entry points, HTTP schema and MCP initialization.
3. Update the verification report with actual commands, counts, coverage and gaps.
   Keep live observations separate from synthetic fixtures.
4. Check README examples and the source-status table against the registry.
5. Review package metadata and dependency changes; bump `config.__version__`
   if preparing a new release.
6. Commit changes to the intended repository/branch and inspect the diff.
7. Push and wait for `.github/workflows/test.yml` to succeed on GitHub.
   Only then add a hosted CI status badge if desired.
8. Publish a GitHub Release/tag deliberately. The existing publish workflow
   listens to published releases or manual dispatch, not tags alone.
9. Verify the PyPI version and release assets; test installation from PyPI.
   Include checksums for attached distributions:

   ```bash
   sha256sum dist/*.whl dist/*.tar.gz > dist/SHA256SUMS
   ```

   Checksums detect file changes; they do not establish publisher authenticity.
10. Announce what changed and what remains limited. Never claim all sources
    work because unit tests passed. A useful announcement includes the quick
    start, a clearly labeled demo, and the source-status link.

For an unpublished source checkout, keep the README's distinction between
source features and the current PyPI release.
