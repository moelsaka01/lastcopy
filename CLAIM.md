# What is proved, and what isn't

`lastcopy` is one function, `plan`, in [`planner/lastcopy/src/main.rt`](planner/lastcopy/src/main.rt).
It takes a list of entries and gives back a decision for each: keep or remove. It never opens, changes or
deletes a file. This is a feasibility test, not a tool to run on your disk.

An **entry** is one line of a scan: an *identity*, which is a number that names the file itself, and the file's
*contents*, byte for byte. Hard links to one file, and a path that is listed twice, are two entries with the
same identity. Below, "a different file" always means a different identity.

## What is proved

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

The proof uses no axioms, no unproved functions, no `unsafe` code and no foreign code. The exact statements are
the four `ensures` clauses of `plan`, and the words that they use (`At`, `Safe`, `OneKept`, `Contradictory`) are at
the top of [`specs/Lib.antt`](planner/lastcopy/specs/Lib.antt). That is all you have to read to check this page
against the code. The files in `proofs/` are checked by the machine.

### How we know that the claim isn't empty

Each CI run also checks that these are refused:

- **A planner that removes every copy** ([patch](broken/remove-every-copy.patch)). The claim's text is unchanged. The
  run shows that it does remove both copies, the prover leaves exactly *Safe* and *Useful* open, and a separate
  proof shows that *Safe* is false for it, not only unproved.
- **A planner that removes nothing** ([patch](broken/keep-everything.patch)). *Safe* is still proved for it, as it
  should be, and exactly *Useful* is left open.
- **A false lemma** that nothing uses, to show that every proof file is really checked.

[`proofs/Sanity.antt`](planner/lastcopy/proofs/Sanity.antt) also proves that, for two separate files with the same
bytes, a plan that removes both isn't *Safe* and a plan that removes neither isn't *Useful*, and that for one file
listed twice, removing the second listing isn't *Safe*.

## What isn't proved

**Anything about real files.** The proof is about a list that is already in memory. No code here makes that list.
A real tool would have to, and all of the following would then matter:

- **Wrong identities.** `plan` trusts the identity numbers. On Linux they should be the device and inode numbers
  together. If a scanner gave two hard links different identities, `plan` could count one file as two copies, and
  the claim would be true and useless. Some network, overlay and FUSE file systems report numbers that aren't unique
  or stable.
- **Wrong contents.** If a read is cut short, or an error is ignored, the bytes in the list aren't the file's.
- **Files changing during a run.** The claim is about the bytes when they were read. If the kept file is edited,
  truncated or deleted after that, removing the other one can lose the last copy. `plan` notices only a file that
  is listed twice with different bytes.
- **Paths changing during a run.** A path can point to another file by the time that it is removed.
- **Disk errors.** The kept file can be on a failing disk, or its bytes may have come from memory and never have
  reached the disk. Two "separate files" can also share the same blocks on disk (reflinks, deduplicating file
  systems), so one bad block can damage both.
- **The operating system.** That Linux, its file systems and the processor do what they should is assumed.
- **Deleting.** No code here deletes, so nothing is claimed of it: not the order, not a crash halfway, and not
  permissions.

**Everything that makes two files different apart from their bytes.** Names, folders, dates, owners, permissions,
extended attributes and alternate streams are ignored. Two empty files are identical, so all but one are removed.
Which copy is kept is arbitrary to a person: it is the one with the smallest identity number.

**Speed and memory.** Every file's contents have to be in memory at once, and each entry can be compared with every
other. The program may run out of memory or stack, and is then stopped with no plan. The proof allows that, so it
doesn't show that a run on a large input finishes. CI runs the proved program on two tiny inputs only.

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

See Rattle's [threat model](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md)
for the full list.
