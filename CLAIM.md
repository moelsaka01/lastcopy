# What is proved, and what isn't

**The plan is proved never to remove your last copy. The code that moves files is tested, not proved.**

`lastcopy` finds files with identical bytes and says which could be removed. If you ask it to, it moves those into a
quarantine folder, and back. It has three parts:

- **The planner is proved.** It is [`main.rt`](planner/lastcopy/src/main.rt). Its main function, `plan`, takes a list
  of entries and gives back a decision for each: keep or remove. It never touches a file.
- **The scanner is not proved.** It is [`scan.rt`](planner/lastcopy/src/scan.rt) and
  [`scan/report.rt`](planner/lastcopy/src/scan/report.rt). It lists and reads files, hands them to the planner, and
  prints the plan. If it gets a file wrong, the proof is about the wrong list.
- **The mover is not proved.** It is [`quarantine.rt`](planner/lastcopy/src/quarantine.rt). One thing about it is: it is
  only ever asked to move a file that the plan marked `Remove`.

Without `--quarantine` or `--restore` it only reads. No option deletes, copies or overwrites a file. **Quarantining frees
no space until you empty the quarantine folder yourself**, and from then on nothing here can bring those files back. This
is an experiment, so don't empty that folder on its word alone.

An **entry** is one line of a scan: an *identity*, which is a number that names the file itself, and the file's
*contents*, byte for byte. Hard links to one file, and a path that is listed twice, are two entries with the
same identity. Below, "a different file" always means a different identity.

## What is proved

### For one list

For every list of entries, of any length and in any order, if `plan` returns a plan, then:

1. **Aligned.** The plan has exactly one decision for each entry.
2. **Safe.** For every entry that it removes, there is a different file with identical bytes that is kept.
   "Kept" is meant strictly: *no* entry for that other file is removed, under any of its names.
3. **Useful.** For every entry, exactly one file with its bytes is kept, and every entry for any other file with
   those bytes is removed. So when several separate files have identical bytes, all but one are removed.
   This is what rules out a planner that never removes anything.

And if `plan` returns no plan:

4. **Refuses only for a reason.** The list really does have one file twice with two different contents. That means
   the file changed while it was being scanned.

It is also proved that `plan` doesn't panic, always ends, and has no undefined behavior. (It can still run out of
memory or stack, as below.)

The comparison is of the bytes themselves. There is no hash, so no hash collision can matter.

### For a scan, one size at a time

A scan can't hold every file in memory, so the scanner calls `plan_next` for all the files of one size, then for the
next smaller size, and so on. `plan_next` runs `plan` on that group. It is proved that:

5. **Each group keeps the claim true for the whole list.** Take all the groups so far as one list, for which *Safe* and
   *Useful* hold. After `plan_next` plans one more group, they hold for the longer list too.
6. **So they hold for any number of groups.** This is the theorem `whole_list` in
   [`proofs/Grouping.antt`](planner/lastcopy/proofs/Grouping.antt).

This needs two facts, and the proved code checks both instead of trusting the scanner. If either check fails, it
refuses the group.

- **Each file has one size.** `can_begin` checks an index of the scan that has each identity once, with its size.
  `plan_next` checks that every entry is in that index, with the size that its contents have.
- **Sizes only go down.** So no later group can have a copy of, or a link to, a file in an earlier one.

"The whole list" means the entries that were planned. A group that was left out isn't in it, and nothing in that group
is offered for removal.

What is **not** proved here is that the scanner calls these functions as it should: `can_begin` first, then
`plan_next` with that same index and with the last planned size as the bound. That is a few lines in `plan_all` and
`plan_group` of `scan.rt`.

### For moving a file

The function that moves a scanned file, `move_out`, has two preconditions. Rattle makes every call in the program prove
them, also calls in unproved code:

7. **The plan marked this file `Remove`.** The entry at the given position of the group's plan is `Remove`.
8. **It is compared with a file that stays.** The entry that is given as its kept copy is marked `Keep` in the same plan.

There is one such call, in `move_marked` in `main.rt`. This says which *entries* are passed on. It is **not** proved that
the list of decisions is the one that `plan_next` gave for this group, that the path at that position belongs to that
entry, that `move_out` then moves the right file, or that the kept entry has the same bytes. The code compares the bytes
again before each move.

`move_out` isn't the only function that renames. `rename_new` does the rename, and it is also called to undo a move and to
restore. CI checks that no other place calls it.

### About the proof

The proof uses no axioms, no unproved planner functions, no `unsafe` code and no foreign code. The exact statements are
the `ensures` clauses of `plan`, `can_begin` and `plan_next`, and the `requires` clauses of `move_out`. The words that they
use (`At`, `Safe`, `OneKept`, `Contradictory`, `Planned`, `Marked`, `Stays`) are at the top of [`specs/Lib.antt`](planner/lastcopy/specs/Lib.antt). That is all you have
to read to check this page against the code. The files in `proofs/` are checked by the machine.

Rattle gives a verdict only for a whole program. So it also checked that the scanner and the mover have no undefined
behavior, such as reading outside an array. That says nothing about whether they are right.

### How we know that the claim isn't empty

Each CI run also checks that these are refused:

- **A planner that removes every copy** ([patch](broken/remove-every-copy.patch)). The claim's text is unchanged. The
  run shows that it does remove both copies, the prover leaves exactly *Safe* and *Useful* open, and a separate
  proof shows that *Safe* is false for it, not only unproved.
- **A planner that removes nothing** ([patch](broken/keep-everything.patch)). *Safe* is still proved for it, as it
  should be, and exactly *Useful* is left open.
- **Groups whose sizes aren't checked** ([patch](broken/any-size.patch)). Without that check, the proof of
  `plan_next` no longer goes through.
- **Moving files that the plan didn't mark** ([patch](broken/move-everything.patch)). Without the check of the plan's
  mark, the proof that `move_out` is called correctly no longer goes through.
- **A false lemma** that nothing uses, to show that every proof file is really checked.

[`proofs/Sanity.antt`](planner/lastcopy/proofs/Sanity.antt) also proves that, for two separate files with the same
bytes, a plan that removes both isn't *Safe* and a plan that removes neither isn't *Useful*, and that for one file
listed twice, removing the second listing isn't *Safe*.

## What isn't proved

**Anything about real files.** The proof is about lists in memory. The scanner that makes those lists is ordinary,
unproved code. It is tested in CI on real files, and the tests are only examples. This is what it tries to do, and what
can still go wrong:

- **Identities.** It uses the device and inode numbers together. Some network, overlay and FUSE file systems report
  numbers that aren't unique or stable. If two hard links got different identities, one file would count as two copies.
- **Contents.** It uses a file's bytes only if it read exactly as many as the file's size, and then found the end. A
  read error is reported, and that file isn't planned.
- **Files changing during a run.** It compares each file's identity, size, modification time and change time when it was
  found, when it is opened, after it is read, and again after its whole group is read. If any differs, the whole group is
  left out, with the reason. It can still miss a change that leaves all of these the same, such as a write through a
  memory map whose time isn't updated yet, or two writes within one tick of the file system's clock.
- **Files changing after a run.** The plan is about the bytes when they were read. Nothing stops a kept file from being
  edited or deleted a moment later. **Compare the two files again before you remove one yourself.**
- **Paths.** A path can point to another file by the time that you use it.
- **Files that it doesn't look at.** It skips symbolic links, empty files, special files, and other file systems that are
  mounted inside a folder that you name. It lists each one. A file with a size of its own isn't read, since it can't have
  a copy.
- **The memory limit.** It covers the contents of one group, and not the list of paths or the planner's own small lists. A
  group that needs more is left out and listed.
- **The space that would be freed.** This is the sum of file sizes. The disk may free less, as for sparse, compressed or
  reflinked files. If a file has a hard link that the scan didn't see, the plan says that removing it frees nothing.
- **Disk errors.** The kept file can be on a failing disk, or its bytes may have come from memory and never have
  reached the disk. Two "separate files" can also share the same blocks on disk (reflinks, deduplicating file
  systems), so one bad block can damage both.
- **The operating system.** That Linux, its file systems and the processor do what they should is assumed. Rattle's
  library claims nothing once a program opens files such as `/proc/self/mem`, so don't scan `/proc`, `/sys` or `/dev`.
- **Reading only, by default.** This is checked, not proved. CI searches the source for anything that could change a file, records
  every system call of one run, and checks that each test folder is exactly as it was after each run. Access times are
  the exception: reading a file may update its access time.
- **Deleting.** No code here deletes a file, so nothing is claimed of it.

**Anything about moving, except points 7 and 8.** This is what the mover tries to do. CI tests each part on real files.

- **Before each move** it opens the kept file and the extra copy again without following links. It checks that both are as
  they were in the scan and are different files, and compares all their bytes. Then it writes and syncs the file's line in
  the manifest, checks everything but the bytes once more, and renames.
- **The rename** is Linux's `renameat2` with `RENAME_NOREPLACE`, which fails if the new name is taken. If the file system
  can't do that, the file stays. Nothing falls back to copying and deleting.
- **Just after each move** it checks both files again. If either changed, it moves the file back in the same way.
- **To restore** it does the same rename in the other direction, for each line of the manifest. It never changes the
  manifest, so it can be stopped and run again.

What can still go wrong:

- **Between the last check and the move.** They are two steps, and Linux has no way to make them one. In that gap,
  which is short but never zero, another program can change, delete or replace either file.
  - If the *kept* file is deleted or changed then, the file that was just moved may be the last copy. The check after the
    move is meant to notice and put it back. If it can't, because the program was stopped or the name was taken, the file
    is still in quarantine and its line says where it came from.
  - If the *extra* copy is replaced by another file then, that other file is moved. The check after the move is meant to
    notice that too.
  - A change that keeps a file's size and both of its times isn't noticed, as with a write through a memory map.
- **After the check that follows the move.** Nobody watches the kept file any more. If it is lost later, the copy in
  quarantine is the last one. **Before you empty the quarantine, check that the kept files are still there and whole.**
- **Programs that have the file open** go on writing to it in quarantine. Programs that look for it by its name don't
  find it.
- **Restoring** puts back each file's bytes, permissions, owner and modification time, since it is the same file. It
  doesn't bring back its change time, or its folder's times. It doesn't make a folder that is gone: make it again, and
  run the restore again. If something else has the old name, the file stays in quarantine. If a file was changed while it
  was in quarantine, the changed file is what comes back, with a note.
- **The manifest is trusted by a restore.** Someone who can edit it can make a restore move the quarantined files to any new name that
  you could move them to. The folder is made so that only you can open it, unless you give an empty one of your own.
  If you lose the manifest, nothing here knows where the files came from.
- **Power cuts.** Each line is synced before its move. CI stops the program at every write, sync and move on a small
  ext4 disk, and restores from a copy of that disk. That isn't a real power cut: a disk that says it has saved something
  when it hasn't could still lose a line. Other file systems weren't tested in this way.
- **Several runs.** See the next part.
- **Hard links.** A file with a link outside the scan isn't moved. Two names of one file are two moves, so if the second
  fails, one name is in quarantine and one isn't. A restore puts that right.
- **Network and FUSE file systems** may answer that a rename failed when it was done, or the reverse. They weren't tested.

**Anything about two or more runs together.** The proof is about the list of one scan. It knows nothing of earlier runs,
or of folders that you are about to delete. An earlier version had a serious bug of this kind: a later scan could take a
file in an old quarantine for the kept copy, and move the original into a second one. If you then deleted both, the last
copy was gone. This is what the unproved code does about it now, and CI tests it:

- **A scan skips every quarantine folder that it meets,** with all that is in it, and reports it. It knows one by its file
  `manifest`: by how that starts, or by one whole line that is still like lastcopy's.
- **A scan can't start in a quarantine.** If a folder or file that you name is one or is in one, the whole run is refused.
- **If that can't be told, the folder is left out** and reported as a problem. That is so if `manifest` can't be opened or
  read, is a symbolic link or a special file, or is empty, zeros or cut off next to files with numbers for names.
- **A new quarantine can't be made in an old one,** or in a folder that got a file during the scan.
- **A restore doesn't put a file into a folder that has become a quarantine since.** The file stays where it is.
- **Runs at the same time** are safe by the order of the files' identity numbers: a file is only moved if a copy with a
  smaller number stays, so the copy with the smallest number is never moved. CI runs five at once, and also makes long
  random series of runs, restores, copies and renames, and checks after each step that every content has a copy outside
  all quarantine folders.

CI also runs these tests on a program that doesn't know quarantine folders
([patch](broken/blind-to-quarantines.patch)). The proof still accepts that program, since it is about one scan only. The
tests have to find the lost copies.

What can still lose the last copy:

- **A manifest that is deleted, renamed or moved away.** Then nothing shows that the folder is a quarantine. A later scan
  takes it for an ordinary folder, and may keep the copy in it and move your original. The same is true if damage leaves
  none of its lines whole and it isn't just empty or zeros. **Never delete, rename or edit a `manifest`. Restore or delete
  the whole folder.**
- **Other folders that get emptied.** The kept copy may be in a trash folder, a cache, a folder for temporary files, or
  what another cleaning program set aside. `lastcopy` doesn't know these. Don't scan them.
- **Plans that you carry out by hand.** Two plans made at different times can each remove the file that the other keeps,
  since a file gets a new identity number when a program saves it anew. Never act on an old plan. Make a new one after
  every change, and remove only what that one says.
- **A run that was stopped halfway.** If it was killed between a move and the check that follows it, nobody has looked
  whether the kept file was still there, and no report says so. Restore that quarantine before you do anything else.
- **Other ways into a quarantine.** The program looks at the folders above the ones that you name. If a folder inside a
  quarantine is also mounted somewhere else (a bind mount), it can't see from there that it is in one.
- **File systems with unstable identity numbers,** as some network and FUSE ones have. The order that makes runs at the
  same time safe doesn't hold there.

**Everything that makes two files different apart from their bytes.** Names, folders, dates, owners, permissions,
extended attributes and alternate streams are ignored. (`plan` treats two empty files as identical, but the scanner never gives it one.)
Which copy is kept is arbitrary to a person: it is the one with the smallest identity number. So the copy in your tidy
folder may be the one that is moved. Read the plan first.

**Speed and memory.** Within a group, each entry can be compared with every other, so very many files of one size are
slow. The program may run out of memory or stack, and is then stopped with no plan. The proof allows that, so it
doesn't show that a run on a large folder finishes. CI measures 1,000 files.

**Rattle's own holes.** Rattle is a research preview that isn't security audited, and its authors list known holes.
"Proved" here means "accepted by this version of Rattle", which trusts at least:

- **The proof checker, AnTT.** It is new, and has accepted false statements before because of stale files. Each CI
  run starts on a clean machine, but takes the recorded proofs of Rattle's own library as they come.
- **The front end.** The proof is of an intermediate form (MIR) that Rattle makes from the source. That step isn't
  verified, and is known to miscompile some programs silently. A bug there could mean that a slightly different
  program or claim was proved.
- **The definitions,** of the language, of the library's contracts, and of the models of the processor and Linux.
- **The compiler binary.** It isn't covered by its own proof. We use an *unofficial* prebuilt one from
  `mikamika06/rattleup`, not from Anthropic. The checksum shows that it is always the same file. It doesn't show that
  the file was honestly built from the published source, and we haven't rebuilt it (that takes hours).
  [`Decryptu/rattle-prebuilt`](https://github.com/Decryptu/rattle-prebuilt), which says that it built the same commit
  itself, publishes the same SHA-256 for the compiler (`f33002fb…47e0`). That is supporting evidence, not proof: we read
  the published number, but didn't check that download or that the two builds were independent.

See Rattle's [threat model](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md)
for the full list.
