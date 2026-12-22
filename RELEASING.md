# How to release

1. Update `CHANGELOG.md`, `RELEASE_NOTES.md` and anything in `README.md` that names a version. Do this first, since the
   archive has copies of the README and the changelog.
2. Push, and run the workflow `prove` on `main`. A push that only changes documents doesn't start it. Its job `attest`
   signs a build attestation for the archive.
3. Download the artifact `lastcopy-x86_64-linux` of that run, and check it:

   ```
   sha256sum -c SHA256SUMS
   gh attestation verify lastcopy-x86_64-linux.tar.gz --repo moelsaka01/lastcopy
   ```

4. Publish it, from the commit of that run:

   ```
   gh release create VERSION lastcopy-x86_64-linux.tar.gz SHA256SUMS --target COMMIT --title "lastcopy VERSION" --notes-file RELEASE_NOTES.md
   ```
