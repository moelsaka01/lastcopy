# How to release

Nothing here has been done yet. No step publishes anything by itself, except the last.

1. Read the repository as a stranger would. When it goes public, so do its history and the logs of its CI runs.
2. Make it public. Then run the workflow `prove` on `main`. Its job `attest`, which is skipped while the repository is
   private, signs a build attestation for the archive.
3. Download the artifact `lastcopy-x86_64-linux` of that run, and check it:

   ```
   sha256sum -c SHA256SUMS
   gh attestation verify lastcopy-x86_64-linux.tar.gz --repo moelsaka01/lastcopy
   ```

4. In `README.md`, `CHANGELOG.md` and `RELEASE_NOTES.md`, replace what says that there is no release yet.
5. Publish it, from the commit of that run:

   ```
   gh release create v0.1.0 lastcopy-x86_64-linux.tar.gz SHA256SUMS --target COMMIT --title "lastcopy 0.1.0" --notes-file RELEASE_NOTES.md
   ```
