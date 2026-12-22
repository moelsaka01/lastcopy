# lastcopy

**The plan is proved never to remove your last copy. The code that moves files is tested, not proved.**

It finds files with identical bytes and says which are extra. If you ask, it moves the extra ones into a quarantine
folder, and it can put them all back. It never deletes a file, and has no option that does.

![lastcopy finds three extra copies, moves them aside, and puts them back](docs/demo.gif)

```
lastcopy FOLDER...                              only shows the plan
lastcopy --quarantine NEW_FOLDER FOLDER...      moves the extra copies into NEW_FOLDER
lastcopy --restore NEW_FOLDER                   puts everything back
```

- **Quarantining frees no space** until you delete the quarantine folder yourself. First check that the kept files are
  still whole. After that, nothing here can bring the others back.
- **You don't choose which copy is kept.** Read the plan first.
- The quarantine folder has to be new or empty, on the same file system, and outside every folder that you scan.
- `--json` prints JSON, and `--memory-limit 500M` changes how much it reads at once (1G by default).
- It exits with 0 if it did everything, 1 if something was left out, and 2 if it failed.

## What "proved" means here

The proof is about lists in memory, checked by [Rattle](https://github.com/anthropics/rattle), a research preview with
known holes. It is not about your disk. [CLAIM.md](CLAIM.md) says exactly what is proved, what isn't, and what can still
go wrong. This is an experiment: keep a backup.

## Building it

It needs x86-64 Linux with AVX2. There is no download. With
[rattleup](https://github.com/mikamika06/rattleup), an unofficial build of the Rattle compiler:

```
rattle-run --proved --release --build-only -o lastcopy planner/lastcopy
```

[The workflow](.github/workflows/prove.yml) has the exact versions, and runs every proof and test.

Licensed under [Apache-2.0](LICENSE). See the [changes](CHANGELOG.md).
