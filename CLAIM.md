# What is proved, and what isn't

`lastcopy` finds files with identical bytes and says which could be removed. It has two parts:

- **The planner is proved.** It is [`main.rt`](planner/lastcopy/src/main.rt). Its main function, `plan`, takes a list
  of entries and gives back a decision for each: keep or remove. It never touches a file.
- **The scanner is not proved.** It is [`scan.rt`](planner/lastcopy/src/scan.rt) and
  [`scan/report.rt`](planner/lastcopy/src/scan/report.rt). It lists and reads files, hands them to the planner, and
  prints the plan. If it gets a file wrong, the proof is about the wrong list.

It only reads, and has no option to delete, move or rename anything. This is an experiment, so don't delete files on
its word alone.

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

### About the proof

The proof uses no axioms, no unproved planner functions, no `unsafe` code and no foreign code. The exact statements are
the `ensures` clauses of `plan`, `can_begin` and `plan_next`. The words that they use (`At`, `Safe`, `OneKept`,
`Contradictory`, `Planned`) are at the top of [`specs/Lib.antt`](planner/lastcopy/specs/Lib.antt). That is all you have
to read to check this page against the code. The files in `proofs/` are checked by the machine.

Rattle gives a verdict only for a whole program. So it also checked that the scanner has no undefined behavior, such as
reading outside an array. That says nothing about whether the scanner is right.

### How we know that the claim isn't empty

Each CI run also checks that these are refused:

- **A planner that removes every copy** ([patch](broken/remove-every-copy.patch)). The claim's text is unchanged. The
  run shows that it does remove both copies, the prover leaves exactly *Safe* and *Useful* open, and a separate
  proof shows that *Safe* is false for it, not only unproved.
- **A planner that removes nothing** ([patch](broken/keep-everything.patch)). *Safe* is still proved for it, as it
  should be, and exactly *Useful* is left open.
- **Groups whose sizes aren't checked** ([patch](broken/any-size.patch)). Without that check, the proof of
  `plan_next` no longer goes through.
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
  edited or deleted a moment later. **Compare the two files again before you remove one.**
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
- **Reading only.** This is checked, not proved. CI searches the source for anything that could change a file, records
  every system call of one run, and checks that each test folder is exactly as it was after each run. Access times are
  the exception: reading a file may update its access time.
- **Deleting.** No code here deletes, so nothing is claimed of it.

**Everything that makes two files different apart from their bytes.** Names, folders, dates, owners, permissions,
extended attributes and alternate streams are ignored. (`plan` treats two empty files as identical, but the scanner never gives it one.)
Which copy is kept is arbitrary to a person: it is the one with the smallest identity number.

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
