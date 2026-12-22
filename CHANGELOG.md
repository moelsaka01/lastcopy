# Changes

## 0.1.0 (not released yet)

- **Plan.** Finds files with identical bytes and says which could be removed. It is proved that each of those has a
  different, kept file with the same bytes, for the whole scan.
- **Quarantine.** `--quarantine FOLDER` moves the extra copies aside. It checks both files again before each move, never
  overwrites, and records each file's place before it moves it. It is proved that only files that the plan marked
  `Remove` are passed to the function that moves them. The rest of the moving code is tested, not proved.
- **Restore.** `--restore FOLDER` puts everything back. It never overwrites, and can be run again.
- **Output** as text or, with `--json`, as JSON.
- Nothing deletes a file.
