# lastcopy

An experiment: can [Rattle](https://github.com/anthropics/rattle) prove a duplicate-file planner safe?

It finds files with identical bytes and says which could be removed. It only reads. Nothing here deletes, moves or
renames a file, and no option does.

```
lastcopy [--json] [--memory-limit SIZE] FOLDER...
```

- The planner, [`main.rt`](planner/lastcopy/src/main.rt), is proved.
- The scanner, [`scan.rt`](planner/lastcopy/src/scan.rt), is **not** proved. It is tested in CI on real files.

It needs x86-64 Linux. It exits with 0 if it looked at everything, 1 if something was left out, and 2 if it failed.

Read [CLAIM.md](CLAIM.md) for what is proved and what isn't.
