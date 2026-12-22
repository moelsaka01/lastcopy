# Changes

## 0.1.0 (22 December 2026)

- **Plan.** Finds files with identical bytes and says which could be removed. It is proved that each of those has a
  different, kept file with the same bytes, for the whole scan.
- **Quarantine.** `--quarantine FOLDER` moves the extra copies aside. It checks both files again before each move, never
  overwrites, and records each file's place before it moves it. It is proved that only files that the plan marked
  `Remove` are passed to the function that moves them. The rest of the moving code is tested, not proved.
- **Restore.** `--restore FOLDER` puts everything back. It never overwrites, and can be run again.
- **Several runs.** A scan skips old quarantine folders and refuses to start in one, so that a file that is about to be
  deleted never counts as the kept copy. Before this, two runs together could put the last copy in quarantine.
- **Output** as text or, with `--json`, as JSON.
- Nothing deletes a file.
