**The plan is proved never to remove your last copy. The code that moves files is tested, not proved.**

This is the first version, and an experiment. It finds files with identical bytes, moves the extra copies into a
quarantine folder if you ask, and puts them back if you change your mind. It never deletes a file.

## What you can rely on

- **Proved:** for every file that the plan removes, a different file with identical bytes is kept. Only files that the
  plan marked `Remove` are passed to the function that moves them.
- **Tested in CI on real files, not proved:** reading, moving and restoring. The program is stopped before every system
  call of a small quarantine and of a restore, and everything comes back. The tests also cover files that change at the
  worst moment, taken names, a full disk, missing permissions, a disk copied in the middle of a run, and many runs on the
  same folders, one after another and at the same time.

## Before you use it

- Keep a backup. The proof checker is a research preview with known holes, and the compiler is an unofficial build.
- Quarantining frees no space until you delete the quarantine folder yourself. Check the kept files first.
- Another program can still change a file between the last check and the move. The next check is meant to notice and put
  the file back, but that is not a guarantee.
- Never delete, rename or edit the file `manifest` in a quarantine folder. Later scans know the folder by it. Without it,
  they may count a file in there as the kept copy, and move your original.
- The proof is about one scan. That several runs together are safe is tested, not proved. Don't scan trash folders.
- You can't choose which copy is kept.
- It runs on x86-64 Linux only. It isn't tested on network file systems, or on folders with many thousands of files.

[CLAIM.md](https://github.com/moelsaka01/lastcopy/blob/v0.1.0/CLAIM.md) has the details, and the
[README](https://github.com/moelsaka01/lastcopy/blob/v0.1.0/README.md#download) says how to check the download.
