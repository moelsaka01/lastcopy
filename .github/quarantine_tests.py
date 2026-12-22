"""Tests of quarantine and restore, for CI only.   quarantine_tests.py PROGRAM WORK_FOLDER"""
import concurrent.futures, errno, fcntl, hashlib, json, os, random, re, shutil, stat, subprocess, sys, time

from scan_tests import PROGRAM, check_claim, path_of, run, run_all, snapshot, write

TESTS = []
HEADER_LINES = 4


def test(function):
    TESTS.append(function)
    return function


# ---- Looking at folders without the program's help

def digest(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def tree(folder):
    """Every path below, with what restoring has to bring back: which file it is, its bytes, permissions, links and
    modification time. Folders' times are left out, since moving a file changes them."""
    found = {}
    top = os.fsencode(folder)
    for at, folders, files in os.walk(top):
        for name in folders + files:
            path = os.path.join(at, name)
            it = os.lstat(path)
            facts = [stat.S_IFMT(it.st_mode), it.st_ino, stat.S_IMODE(it.st_mode), it.st_uid]
            if stat.S_ISREG(it.st_mode):
                facts += [it.st_size, it.st_mtime_ns, it.st_nlink, digest(path)]
            elif stat.S_ISLNK(it.st_mode):
                facts += [os.readlink(path)]
            found[os.path.relpath(path, top)] = tuple(facts)
    return found


def manifest(quarantine):
    """{number: absolute path}, from whole lines only. This is written apart from the program's own reader."""
    try:
        data = open(f"{quarantine}/manifest", "rb").read()
    except FileNotFoundError:
        return {}
    found = {}
    for line in data.split(b"\n")[HEADER_LINES:-1]:
        kind, number, inode, size, modified, path, end = line.split(b"\t")
        assert (kind, end) == (b"file", b"end"), line
        path = re.sub(rb"\\(\\|x[0-9a-f]{2})", lambda m: b"\\" if m[1] == b"\\" else bytes([int(m[1][1:], 16)]), path)
        found[int(number)] = path
    return found


def check_nothing_lost(before, folder, quarantine):
    """Each file is at its place, or in quarantine under a number whose line has that place. Nothing else changed, and
    each file in quarantine still has a copy in place. It gives how many files are in quarantine."""
    now, lines = tree(folder), manifest(quarantine)
    top = os.fsencode(os.path.realpath(folder))
    inside = {}
    if os.path.isdir(quarantine):
        for name in os.listdir(quarantine):
            if name != "manifest":
                path = os.path.relpath(lines[int(name)], top)
                assert path not in inside
                inside[path] = os.path.join(quarantine, name)
    for path, facts in before.items():
        if path in now:
            assert now[path] == facts and path not in inside, path
        else:
            it = os.lstat(inside[path])
            assert (it.st_ino, stat.S_IMODE(it.st_mode), it.st_uid, it.st_size, it.st_mtime_ns, it.st_nlink,
                    digest(inside[path])) == facts[1:], path
            assert any(other[-1] == facts[-1] and other[1] != facts[1] for other in now.values()
                       if other[0] == stat.S_IFREG), f"no copy of {path} is left in place"
    assert set(now) <= set(before) and set(inside) <= set(before)
    return len(inside)


# ---- Running the program

def quarantine(d, *options, roots=None, status=0, before=()):
    done = run("--json", *options, "--quarantine", f"{d}/q", *(roots or [f"{d}/in"]), status=status, before=before)
    report = json.loads(done.stdout)
    assert report["nothing_was_deleted"] is True and report["quarantine"]["frees_now"] == 0
    assert report["complete"] is (status == 0), report
    return report


def restore(d, status=0, before=()):
    report = json.loads(run("--json", "--restore", f"{d}/q", status=status, before=before).stdout)
    assert report["nothing_was_deleted"] is True and report["complete"] is (status == 0)
    return report


def restore_and_check(d, before):
    """Restores twice. The second time changes nothing at all."""
    first = restore(d)
    assert tree(f"{d}/in") == before, "NOT EVERYTHING IS BACK"
    assert sorted(os.listdir(f"{d}/q")) in (["manifest"], []) if os.path.isdir(f"{d}/q") else True
    everything = snapshot(d)
    second = restore(d)
    assert second["restored"] == [] and snapshot(d) == everything
    return first


def names(items, d):
    return sorted(os.path.relpath(path_of(it), os.fsencode(f"{d}/in")) for it in items)


def make_sample(d):
    """Copies of several sizes, hard links, odd names, and things to skip."""
    for name in ("x/one", "x/two", "y/three"):
        write(f"{d}/in/{name}", b"large" * 20000)
    last = max(("x/one", "x/two", "y/three"), key=lambda it: os.stat(f"{d}/in/{it}").st_ino)
    os.link(f"{d}/in/{last}", f"{d}/in/y/link")
    for name in (b"tab\tnew\nline\\back", b"not\xffutf8", "caf\u00e9 \u202e".encode(), b" "):
        write(os.path.join(os.fsencode(d), b"in", name), b"odd")
    write(f"{d}/in/alone", b"alone")
    write(f"{d}/in/empty", b"")
    os.symlink("alone", f"{d}/in/symlink")
    os.chmod(f"{d}/in/x/one", 0o640)
    os.utime(f"{d}/in/x/two", ns=(10**18 + 1, 10**18 + 123456789))
    return tree(f"{d}/in")


def make_small(d):
    """Three moves: a file with two names, and another."""
    for name in ("a", "b"):
        write(f"{d}/in/{name}", b"same" * 1000)
    os.link(f"{d}/in/" + max("ab", key=lambda it: os.stat(f"{d}/in/{it}").st_ino), f"{d}/in/link")
    write(f"{d}/in/sub/c", b"other")
    write(f"{d}/in/d", b"other")
    return tree(f"{d}/in")


# ---- When all goes well

@test
def there_and_back(d):
    before = make_sample(d)
    report = quarantine(d)
    check = [it for s in report["sets"] for v in s["could_remove"] for it in v["names"]]
    moved = report["quarantine"]["moved"]
    assert names(moved, d) == names(check, d) and len(moved) == 6, report
    assert report["quarantine"]["not_moved"] == [] and report["quarantine"]["stopped"] is None
    assert report["quarantine"]["frees_when_you_delete_it"] == 2 * 100000 + 3 * 3 == report["would_free"]
    assert check_nothing_lost(before, f"{d}/in", f"{d}/q") == 6
    assert stat.S_IMODE(os.stat(f"{d}/q").st_mode) == 0o700
    back = restore_and_check(d, before)
    assert names(back["restored"], d) == names(check, d) and not any(it["changed"] for it in back["restored"])


@test
def there_and_back_as_text(d):
    before = make_sample(d)
    os.mkdir(f"{d}/q")  # an empty folder will do
    text = run("--quarantine", f"{d}/q", f"{d}/in").stdout.decode()
    assert "6 file(s) were moved. Nothing was deleted, and no space is free yet." in text, text
    assert f"To put everything back, run lastcopy --restore {os.path.realpath(d)}/q" in text
    assert check_nothing_lost(before, f"{d}/in", f"{d}/q") == 6
    text = run("--restore", f"{d}/q").stdout.decode()
    assert "6 file(s) were moved back, 0 were in place already, and 0 had a problem. Nothing was deleted." in text
    assert tree(f"{d}/in") == before


@test
def relative_paths(d):
    before = make_small(d)
    done = subprocess.run([PROGRAM, "--quarantine", "../q", "."], cwd=f"{d}/in", capture_output=True)
    assert done.returncode == 0, done
    assert check_nothing_lost(before, f"{d}/in", f"{d}/q") == 3 or len(manifest(f"{d}/q")) == 2
    restore_and_check(d, before)


@test
def nothing_to_move(d):
    write(f"{d}/in/a", b"alone")
    before = snapshot(d)
    assert quarantine(d)["quarantine"]["moved"] == []
    assert snapshot(d) == before  # not even the folder was made


@test
def many_random_files(d):
    chance = random.Random(11)
    pool = [bytes(chance.choices(b"ab", k=chance.randrange(1, 6))) * chance.choice([1, 1, 700]) for _ in range(50)]
    paths = []
    for i in range(300):
        path = f"{d}/in/{chance.randrange(7)}/{chance.randrange(3)}/{i}"
        if paths and chance.random() < 0.2:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            os.link(chance.choice(paths), path)
        else:
            write(path, chance.choice(pool))
        paths.append(path)
    before = tree(f"{d}/in")
    report = quarantine(d)
    count = check_nothing_lost(before, f"{d}/in", f"{d}/q")
    now = [it for it in tree(f"{d}/in").values() if it[0] == stat.S_IFREG]
    # One file is left for each content, under all of its names.
    assert len({it[1] for it in now}) == len({it[-1] for it in now})
    assert {it[-1] for it in now} == {it[-1] for it in before.values() if it[0] == stat.S_IFREG}
    freed = {it[1]: it[4] for it in before.values() if it[0] == stat.S_IFREG}
    for it in now:
        freed.pop(it[1], None)
    assert sum(freed.values()) == report["quarantine"]["frees_when_you_delete_it"]
    restore_and_check(d, before)
    print(f"    {count} of {len(paths)} files were moved and put back")


# ---- Several runs. If every quarantine folder is deleted, a copy of everything has to be left.

def contents_outside(top, quarantines):
    """The digests of all files below `top` that aren't in one of these folders."""
    found = set()
    for at, folders, files in os.walk(top):
        folders[:] = [it for it in folders if os.path.join(at, it) not in quarantines]
        found |= {digest(os.path.join(at, it)) for it in files if not os.path.islink(os.path.join(at, it))}
    return found


def new_file_with_a_larger_inode(path, than):
    """Puts a new copy of a file in its place, as an editor or a backup does."""
    extra = []
    while True:
        copy = f"{path}.{len(extra)}"
        shutil.copyfile(path, copy)
        if os.stat(copy).st_ino > than:
            os.rename(copy, path)
            break
        extra.append(copy)
        assert len(extra) < 5000
    for it in extra:
        os.remove(it)


def an_old_quarantine(d, quarantined_is_smaller):
    for it in "ab":
        write(f"{d}/all/photos/{it}", b"the only picture")
    run("--quarantine", f"{d}/all/old", f"{d}/all/photos")
    [kept] = os.listdir(f"{d}/all/photos")
    kept, inside = f"{d}/all/photos/{kept}", f"{d}/all/old/1"
    if quarantined_is_smaller:
        new_file_with_a_larger_inode(kept, os.stat(inside).st_ino)
    assert (os.stat(inside).st_ino < os.stat(kept).st_ino) is quarantined_is_smaller
    before = tree(f"{d}/all")
    done = subprocess.run([PROGRAM, "--json", "--quarantine", f"{d}/new", f"{d}/all"], capture_output=True)
    left = contents_outside(d, {f"{d}/all/old", f"{d}/new"})
    assert digest(kept) in left if os.path.exists(kept) else False, \
        f"THE LAST COPY IS IN QUARANTINE: photos has {os.listdir(f'{d}/all/photos')}, new has {os.listdir(f'{d}/new')}"
    assert tree(f"{d}/all") == before, f"THE OLD QUARANTINE CHANGED: it has {os.listdir(f'{d}/all/old')}"
    return json.loads(done.stdout)


@test
def an_old_quarantine_with_a_larger_id(d):
    an_old_quarantine(d, False)


@test
def an_old_quarantine_with_a_smaller_id(d):
    an_old_quarantine(d, True)


# ---- Hard links

@test
def a_hard_link_outside_the_scan(d):
    write(f"{d}/in/a", b"linked")
    write(f"{d}/in/b", b"linked")
    victim = max("ab", key=lambda it: os.stat(f"{d}/in/{it}").st_ino)
    os.link(f"{d}/in/{victim}", f"{d}/outside")
    before = snapshot(d)
    report = quarantine(d, status=1)
    [it] = report["quarantine"]["not_moved"]
    assert it["path"].endswith(f"/{victim}") and "1 more hard link(s)" in it["why"], report
    assert snapshot(d) == before


# ---- Folders that are refused, before anything is changed

@test
def refused_folders(d):
    make_small(d)
    write(f"{d}/full/file", b"x")
    write(f"{d}/file", b"x")
    os.mkdir(f"{d}/empty")
    os.symlink("empty", f"{d}/to_empty")
    os.symlink("in/sub", f"{d}/to_inside")
    os.mkdir(f"{d}/in/empty")
    os.mkdir(f"{d}/locked")
    os.chmod(f"{d}/locked", 0o555)
    os.mkdir(f"{d}/mounted")
    subprocess.run(["sudo", "mount", "-t", "tmpfs", "-o", f"uid={os.getuid()}", "none", f"{d}/mounted"], check=True)
    try:
        write(f"{d}/mounted/there", b"x")
        before = snapshot(d)
        for folder, roots, why in [
            (f"{d}/in/q", [f"{d}/in"], "it is inside"),
            (f"{d}/in/sub/q", [f"{d}/in"], "it is inside"),
            (f"{d}/in/empty", [f"{d}/in"], "it is inside"),
            (f"{d}/in/empty/", [f"{d}/in"], "it is inside"),
            (f"{d}/empty/../in/q", [f"{d}/in"], "it is inside"),
            (f"{d}/to_inside/q", [f"{d}/in"], "it is inside"),
            (f"{d}/q", [f"{d}/in", d], "it is inside"),
            (f"{d}/in/empty", [f"{d}/in/empty"], "it is inside"),
            (f"{d}/full", [f"{d}/in"], "it isn't empty"),
            (f"{d}/file", [f"{d}/in"], "it is a file"),
            (f"{d}/to_empty", [f"{d}/in"], "it is a symbolic link"),
            (f"{d}/mounted/q", [f"{d}/in"], "the same file system"),
            (f"{d}/mounted", [f"{d}/in"], "isn't empty"),
            (f"{d}/q", [f"{d}/in", f"{d}/mounted"], "the same file system"),
            (f"{d}/none/q", [f"{d}/in"], "No such file"),
            (f"{d}/q", [f"{d}/in", f"{d}/none"], "can't be checked"),
            (f"{d}/locked/q", [f"{d}/in"], "ermission denied"),
        ]:
            done = run("--quarantine", folder, *roots, status=2)
            assert why in done.stderr.decode() and b"Nothing was moved" in done.stderr, (folder, done)
            assert done.stdout == b"" and snapshot(d) == before, folder
        for words in (["--quarantine"], ["--quarantine", "", f"{d}/in"], ["--quarantine", "--json", f"{d}/in"],
                      ["--quarantine", f"{d}/q"], ["--restore"], ["--restore", f"{d}/empty", f"{d}/in"],
                      ["--quarantine", f"{d}/q", "--restore", f"{d}/q"],
                      ["--quarantine", f"{d}/q", "--quarantine", f"{d}/r", f"{d}/in"]):
            assert b"usage:" in run(*words, status=2).stderr
            assert snapshot(d) == before
    finally:
        subprocess.run(["sudo", "umount", f"{d}/mounted"], check=True)


# ---- Interruptions. A file only changes in a system call, so stopping the program before each one, and at the end,
# covers every state that an interrupted run can leave.

def calls_of(log, start):
    """(name, how many of that name came first) for each call from the first one named `start`."""
    seen, found, began = {}, [], False
    for line in open(log, errors="replace"):
        name = re.match(r"(\w+)\(", line)
        if not name:
            continue
        name = name[1]
        seen[name] = seen.get(name, 0) + 1
        began = began or name == start
        if began and name not in ("exit_group", "exit"):
            found.append((name, seen[name]))
    return found


def killed_before(name, count, *words):
    done = subprocess.run(
        ["strace", "-qq", "-o", "/dev/null", "-e", f"trace={name}", "-e", f"inject={name}:signal=KILL:when={count}",
         PROGRAM, *words], capture_output=True, timeout=60)
    assert done.returncode in (-9, 137), (name, count, done)


def stop_everywhere(d, calls, one):
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        return list(pool.map(lambda it: one(f"{d}/{it[0]}", *it[1]), enumerate(calls)))


@test
def killed_at_every_step_of_quarantine(d):
    make_small(f"{d}/all")
    run("--quarantine", f"{d}/all/q", f"{d}/all/in", before=["strace", "-qq", "-o", f"{d}/log"])
    calls = calls_of(f"{d}/log", "mkdir")
    assert [it for it, _ in calls].count("renameat2") == 3, calls

    def one(at, name, count):
        before = make_small(at)
        killed_before(name, count, "--quarantine", f"{at}/q", f"{at}/in")
        moved = check_nothing_lost(before, f"{at}/in", f"{at}/q")
        lines = len(manifest(f"{at}/q"))
        assert moved <= lines <= moved + 1, (moved, lines)
        if os.path.isdir(f"{at}/q"):
            restore_and_check(at, before)
        assert tree(f"{at}/in") == before
        return lines, moved
    states = stop_everywhere(d, calls, one)
    seen = {it: states.count(it) for it in sorted(set(states))}
    print(f"    killed before each of {len(calls)} system calls; (lines written, files moved): times seen:", seen)
    assert set(seen) == {(0, 0), (1, 0), (1, 1), (2, 1), (2, 2), (3, 2), (3, 3)}


@test
def killed_at_every_step_of_restore(d):
    make_small(f"{d}/all")
    run("--quarantine", f"{d}/all/q", f"{d}/all/in")
    run("--restore", f"{d}/all/q", before=["strace", "-qq", "-o", f"{d}/log"])
    calls = calls_of(f"{d}/log", "flock")
    assert [it for it, _ in calls].count("renameat2") == 3, calls

    def one(at, name, count):
        before = make_small(at)
        run("--quarantine", f"{at}/q", f"{at}/in")
        killed_before(name, count, "--restore", f"{at}/q")
        left = check_nothing_lost(before, f"{at}/in", f"{at}/q")
        restore_and_check(at, before)
        return left
    left = stop_everywhere(d, calls, one)
    print(f"    killed before each of {len(calls)} system calls, with", *sorted(set(left)), "files still in quarantine")
    assert set(left) == {0, 1, 2, 3}


@test
def power_cut_at_every_write_sync_and_move(d):
    """Stops the program on a small ext4 disk, copies the disk as it is, without what Linux still holds in memory, and
    goes on from the copy. This is close to a power cut, but no test of a real disk's own cache."""
    make_small(f"{d}/all")
    run("--quarantine", f"{d}/all/q", f"{d}/all/in", before=["strace", "-qq", "-o", f"{d}/log"])
    calls = [it for it in calls_of(f"{d}/log", "mkdir") if it[0] in ("mkdir", "write", "fsync", "renameat2")]
    subprocess.run(["truncate", "-s", "8M", f"{d}/empty.img"], check=True)
    owner = f"root_owner={os.getuid()}:{os.getgid()}"
    subprocess.run(["mkfs.ext4", "-q", "-F", "-E", owner, f"{d}/empty.img"], check=True)

    def mount(image, at):
        subprocess.run(["sudo", "mount", "-o", "loop", image, at], check=True)

    def one(at, name, count):
        os.makedirs(f"{at}/disk")
        shutil.copyfile(f"{d}/empty.img", f"{at}/image")
        mount(f"{at}/image", f"{at}/disk")
        try:
            before = make_small(f"{at}/disk")
            subprocess.run(["sync", "-f", f"{at}/disk"], check=True)
            killed_before(name, count, "--quarantine", f"{at}/disk/q", f"{at}/disk/in")
            shutil.copyfile(f"{at}/image", f"{at}/after")
        finally:
            subprocess.run(["sudo", "umount", f"{at}/disk"], check=True)
        mount(f"{at}/after", f"{at}/disk")
        try:
            moved = check_nothing_lost(before, f"{at}/disk/in", f"{at}/disk/q")
            lines = len(manifest(f"{at}/disk/q"))
            if os.path.isdir(f"{at}/disk/q"):
                restore_and_check(f"{at}/disk", before)
            assert tree(f"{at}/disk/in") == before
        finally:
            subprocess.run(["sudo", "umount", f"{at}/disk"], check=True)
        return lines, moved
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        states = list(pool.map(lambda it: one(f"{d}/{it[0]}", *it[1]), enumerate(calls)))
    seen = {it: states.count(it) for it in sorted(set(states))}
    print(f"    power cut before each of {len(calls)} calls; (lines on the disk, files moved): times seen:", seen)
    assert all(moved <= lines for lines, moved in seen) and any(moved for _, moved in seen)


@test
def a_last_line_that_is_cut_off(d):
    """What a power cut could leave of a line that was never synced, so its file was never moved."""
    before = make_small(d)
    quarantine(d)
    last = manifest(f"{d}/q")[3]
    os.rename(f"{d}/q/3", last)
    data = open(f"{d}/q/manifest", "rb").read()
    start = data.rindex(b"\n", 0, -1) + 1
    everything = tree(d)
    for end in [*range(start, len(data)), *range(0, data.index(b"file\t"), 37)]:
        shutil.copytree(d, f"{d}.cut", symlinks=True, copy_function=os.link)
        os.remove(f"{d}.cut/q/manifest")
        write(f"{d}.cut/q/manifest", data[:end])
        # Its lines have the paths of the first folder, so files come back there.
        report = json.loads(run("--json", "--restore", f"{d}.cut/q", status=0).stdout)
        assert report["last_line_is_cut"] is (end not in (0, start)), (end, report)
        assert len(report["restored"]) == (2 if end >= start else 0), (end, report)
        for it in report["restored"]:
            os.remove(it["path"])
        shutil.rmtree(f"{d}.cut")
    assert {k: v for k, v in tree(d).items() if k.startswith(b"q/")}.keys() == {
        k for k in everything if k.startswith(b"q/")}
    restore_and_check(d, before)


@test
def each_line_is_synced_before_its_move(d):
    before = make_small(d)
    run("--quarantine", f"{d}/q", f"{d}/in", before=["strace", "-qq", "-y", "-s", "4096", "-o", f"{d}/log"])
    place = re.escape(os.path.realpath(d))
    synced, written, moves = set(), set(), 0
    for line in open(f"{d}/log", errors="replace"):
        if found := re.match(rf'write\(\d+<{place}/q/manifest>, "file\\t(\d+)\\t.*\\tend\\n", (\d+)\) += (\d+)$', line):
            assert found[2] == found[3]
            written.add(int(found[1]))
        elif re.match(rf"fsync\(\d+<{place}/q/manifest>\) += 0$", line):
            synced |= written
        elif line.startswith("renameat2("):
            found = re.search(r'"(\d+)", RENAME_NOREPLACE\) += 0$', line)
            assert int(found[1]) in synced, line
            moves += 1
    assert moves == 3 and len(manifest(f"{d}/q")) == 3
    restore_and_check(d, before)


# ---- Changes by someone else, at the worst times

def pause(d, call, when, change, words, status):
    """Holds the program for 2 s just before its `when`th `call`, and makes the change meanwhile."""
    hold = f"inject={call}:delay_enter=2000000:when={when}"
    running = subprocess.Popen(["strace", "-qq", "-o", "/dev/null", "-e", f"trace={call}", "-e", hold, PROGRAM,
                                "--json", *words], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    time.sleep(1.2)
    assert running.poll() is None, running.communicate()
    change()
    out, error = running.communicate(timeout=60)
    assert running.returncode == status, (running.returncode, out, error)
    return json.loads(out)


def overwrite(path, data=b"X"):
    with open(path, "r+b") as f:
        f.write(data)


def replace(path, data):
    write(f"{path}.new", data)
    os.rename(f"{path}.new", path)


def append(path):
    with open(path, "ab") as f:
        f.write(b"more")


def swap_folder(d):
    os.rename(f"{d}/in/pair", f"{d}/in/pair_old")
    shutil.copytree(f"{d}/in/pair_old", f"{d}/in/pair")


CHANGES = {
    "extra_overwritten": lambda d, extra, keep: overwrite(extra),
    "extra_grown": lambda d, extra, keep: append(extra),
    "extra_replaced": lambda d, extra, keep: replace(extra, b"new" * 10),
    "extra_replaced_by_same_bytes": lambda d, extra, keep: replace(extra, b"same" * 5000),
    "extra_linked": lambda d, extra, keep: os.link(extra, f"{d}/another_name"),
    "extra_gone": lambda d, extra, keep: os.remove(extra),
    "extra_now_a_link": lambda d, extra, keep: (os.remove(extra), os.symlink(keep, extra)),
    "kept_overwritten": lambda d, extra, keep: overwrite(keep),
    "kept_shrunk": lambda d, extra, keep: os.truncate(keep, 10),
    "kept_gone": lambda d, extra, keep: os.remove(keep),
    "kept_moved_away": lambda d, extra, keep: os.rename(keep, f"{d}/in/elsewhere"),
    "kept_replaced": lambda d, extra, keep: replace(keep, b"same" * 5000),
    "folder_replaced": lambda d, extra, keep: swap_folder(d),
}
# Before the second check, while the line is synced (the first three syncs are of the empty quarantine), and after the
# last check, when the move itself has begun.
MOMENTS = {"before_the_check": ("mkdir", 1), "while_recording": ("fsync", 4), "after_the_last_check": ("renameat2", 1)}


def changed(moment, name):
    def body(d):
        for it in "ab":
            write(f"{d}/in/pair/{it}", b"same" * 5000)
            write(f"{d}/in/steady_{it}", b"steady")
        keep, extra = sorted((f"{d}/in/pair/{it}" for it in "ab"), key=lambda it: os.stat(it).st_ino)
        after = {}

        def change():
            CHANGES[name](d, extra, keep)
            after.update(tree(f"{d}/in"))
        report = pause(d, *MOMENTS[moment], change, ["--quarantine", f"{d}/q", f"{d}/in"], 1)
        moves = report["quarantine"]
        [it] = moves["not_moved"]
        assert it["path"] == extra and it["why"], report
        assert [os.path.basename(it["path"])[:6] for it in moves["moved"]] == ["steady"], report
        assert moves["frees_when_you_delete_it"] == 6
        # The other pair's file was moved, and all else is as the change left it.
        now = tree(f"{d}/in")
        missing = set(after) - set(now)
        assert len(missing) == 1 and b"steady" in next(iter(missing)), missing
        assert all(now[path] == after[path] for path in now), "SOMETHING CHANGED"
        # A file that was gone before its line was written has no line, so a restore doesn't miss it.
        is_missed = name == "extra_gone" and moment != "before_the_check"
        done = restore(d, status=1 if is_missed else 0)
        assert [os.path.realpath(it["path"]) for it in done["problems"]] == ([os.path.realpath(extra)] if is_missed else [])
        assert tree(f"{d}/in") == after and len(done["restored"]) == 1
        print(f"    {moment}, {name}: {it['why'].replace(d, '')}")
    body.__name__ = f"{name}_{moment}"
    test(body)


for moment in MOMENTS:
    for name in CHANGES:
        # A folder that is swapped after it was opened stays the one that the rename uses, so nothing is lost.
        if (moment, name) != ("after_the_last_check", "folder_replaced"):
            changed(moment, name)


@test
def folder_swapped_after_the_last_check(d):
    for it in "ab":
        write(f"{d}/in/pair/{it}", b"same" * 5000)
    before = tree(f"{d}/in/pair")
    report = pause(d, "renameat2", 1, lambda: swap_folder(d), ["--quarantine", f"{d}/q", f"{d}/in"], 1)
    assert report["quarantine"]["moved"] == [], report
    assert tree(f"{d}/in/pair_old") == before  # it was put back into the folder that it came from


@test
def a_move_that_cannot_be_undone(d):
    """The kept file goes in the last gap, and something takes the moved file's old name. The only copy left is in
    quarantine, so the program has to say so, and a restore has to bring it back."""
    for it in "ab":
        write(f"{d}/in/{it}", b"same" * 5000)
    keep, extra = sorted((f"{d}/in/{it}" for it in "ab"), key=lambda it: os.stat(it).st_ino)
    # It waits before each rename. The first is the move, and the second should undo it.
    running = subprocess.Popen(
        ["strace", "-qq", "-o", "/dev/null", "-e", "trace=renameat2", "-e",
         "inject=renameat2:delay_enter=2000000:when=1+", PROGRAM, "--quarantine", f"{d}/q", f"{d}/in"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    time.sleep(1.2)
    os.remove(keep)
    until = time.time() + 10
    while os.path.exists(extra) and time.time() < until:
        time.sleep(0.02)
    write(extra, b"a new file")
    out, error = running.communicate(timeout=60)
    out = out.decode()
    assert running.returncode == 1 and "It should have been put back, but that failed: File exists" in out, (out, error)
    assert "DON'T delete" in out and "Then delete" not in out, out
    assert open(extra, "rb").read() == b"a new file"
    assert len(restore(d, status=1)["problems"]) == 1 and open(extra, "rb").read() == b"a new file"
    os.remove(extra)
    restore(d)
    assert open(extra, "rb").read() == b"same" * 5000


# ---- Names that are taken

@test
def a_taken_name_in_quarantine(d):
    before = make_small(d)
    report = pause(d, "renameat2", 1, lambda: write(f"{d}/q/1", b"not yours"), ["--quarantine", f"{d}/q", f"{d}/in"], 1)
    [it] = report["quarantine"]["not_moved"]
    assert "File exists" in it["why"] and len(report["quarantine"]["moved"]) == 2, report
    assert open(f"{d}/q/1", "rb").read() == b"not yours"
    done = restore(d, status=1)
    assert len(done["problems"]) == 1 and tree(f"{d}/in") == before
    assert open(f"{d}/q/1", "rb").read() == b"not yours"


@test
def a_taken_name_on_the_way_back(d):
    before = make_small(d)
    moved = [it["path"] for it in quarantine(d)["quarantine"]["moved"]]
    write(moved[0], b"a new file")
    os.symlink("nowhere", moved[1])
    os.mkdir(moved[2])
    inside = {name: digest(f"{d}/q/{name}") for name in "123"}
    for _ in range(2):
        done = restore(d, status=1)
        assert len(done["problems"]) == 3 and all("something else has this name" in it["error"] for it in done["problems"])
        assert open(moved[0], "rb").read() == b"a new file" and os.readlink(moved[1]) == "nowhere"
        assert {name: digest(f"{d}/q/{name}") for name in "123"} == inside
    os.remove(moved[0])
    os.remove(moved[1])
    os.rmdir(moved[2])
    restore_and_check(d, before)


@test
def a_name_taken_during_a_restore(d):
    make_small(d)
    quarantine(d)
    first = os.fsdecode(manifest(f"{d}/q")[1])
    done = pause(d, "renameat2", 1, lambda: write(first, b"new"), ["--restore", f"{d}/q"], 1)
    assert len(done["problems"]) == 1 and len(done["restored"]) == 2
    assert open(first, "rb").read() == b"new" and os.path.exists(f"{d}/q/1")


# ---- When the disk or the system says no

@test
def a_full_disk(d):
    """On a real file system with no room: none at all, or only for the first lines."""
    os.makedirs(d)
    for room in (0, 1, 2):
        at = f"{d}/{room}"
        os.mkdir(at)
        subprocess.run(["sudo", "mount", "-t", "tmpfs", "-o", f"size=2M,uid={os.getuid()}", "none", at], check=True)
        try:
            for i in range(120):
                write(f"{at}/in/{i:03}", b"the same bytes")
            left = os.statvfs(at)
            write(f"{at}/filler", b"x" * (left.f_bavail - room) * left.f_bsize)
            before = tree(f"{at}/in")
            if room == 0:
                done = run("--quarantine", f"{at}/q", f"{at}/in", status=2)
                assert b"No space left" in done.stderr and tree(f"{at}/in") == before, done
                assert restore(at)["restored"] == []
                continue
            report = quarantine(at, status=1)["quarantine"]
            assert "No space left" in report["stopped"], report
            assert 10 < len(report["moved"]) < 119 and len(report["moved"]) + len(report["not_moved"]) == 119
            assert not open(f"{at}/q/manifest", "rb").read().endswith(b"\n")  # the last line was cut off
            assert check_nothing_lost(before, f"{at}/in", f"{at}/q") == len(report["moved"])
            print(f"    with {room} free page(s), {len(report['moved'])} files were moved before the disk was full")
            restore_and_check(at, before)
        finally:
            subprocess.run(["sudo", "umount", at], check=True)


def failing(d, inject, status):
    return quarantine(d, status=status, before=[
        "strace", "-qq", "-o", "/dev/null", "-e", f"trace={inject.split(':')[0]}", "-e", f"inject={inject}"])


@test
def a_rename_that_cannot_be_done_safely(d):
    """No fallback: if Linux won't do this rename, the files stay."""
    for code in ("EINVAL", "ENOSYS", "EXDEV", "EOPNOTSUPP", "EPERM", "ENOSPC", "EROFS"):
        at = f"{d}/{code}"
        before = make_small(at)
        report = failing(at, f"renameat2:error={code}", 1)["quarantine"]
        assert report["moved"] == [] and len(report["not_moved"]) == 3 and tree(f"{at}/in") == before, report
        assert sorted(os.listdir(f"{at}/q")) == ["manifest"]
        restore_and_check(at, before)


@test
def a_sync_or_write_that_fails(d):
    # The first three syncs are of the empty quarantine. Then each move has one before it and two after it.
    for inject, moved in [("fsync:error=EIO:when=4", 0), ("fsync:error=EIO:when=5", 1), ("fsync:error=EIO:when=7", 1),
                          ("write:error=EIO:when=2", 0), ("write:error=ENOSPC:when=3", 1)]:
        at = f"{d}/{inject.replace(':', '_')}"
        before = make_small(at)
        report = failing(at, inject, 1)["quarantine"]
        assert report["stopped"] and len(report["moved"]) == moved, report
        assert check_nothing_lost(before, f"{at}/in", f"{at}/q") == moved
        restore_and_check(at, before)
    for when in (1, 2, 3):
        at = f"{d}/start{when}"
        before = make_small(at)
        done = run("--quarantine", f"{at}/q", f"{at}/in", status=2, before=[
            "strace", "-qq", "-o", "/dev/null", "-e", "trace=fsync", "-e", f"inject=fsync:error=EIO:when={when}"])
        assert b"Nothing was moved" in done.stderr and tree(f"{at}/in") == before
        restore_and_check(at, before)


@test
def missing_permissions(d):
    before = make_small(d)
    os.chmod(f"{d}/in", 0o555)
    os.chmod(f"{d}/in/sub", 0o555)
    before = tree(f"{d}/in")
    report = quarantine(d, status=1)["quarantine"]
    assert report["moved"] == [] and all("ermission denied" in it["why"] for it in report["not_moved"]), report
    assert tree(f"{d}/in") == before
    os.chmod(f"{d}/in", 0o755)
    os.chmod(f"{d}/in/sub", 0o755)
    before = tree(f"{d}/in")
    os.rename(f"{d}/q", f"{d}/first")
    quarantine(d)
    os.chmod(f"{d}/in", 0o555)
    done = restore(d, status=1)
    assert done["problems"] and all("ermission denied" in it["error"] for it in done["problems"]), done
    os.chmod(f"{d}/in", 0o755)
    restore_and_check(d, before)


# ---- Restoring from a damaged or strange folder

@test
def a_folder_that_is_gone(d):
    for it in "ab":
        write(f"{d}/in/{it}/file", b"same")
    before = tree(f"{d}/in")
    [it] = quarantine(d)["quarantine"]["moved"]
    os.rmdir(os.path.dirname(it["path"]))
    done = restore(d, status=1)
    assert "its folder can't be opened" in done["problems"][0]["error"] and os.path.exists(f"{d}/q/1")
    os.mkdir(os.path.dirname(it["path"]))
    assert len(restore(d)["restored"]) == 1
    assert {k: v[-1] for k, v in tree(f"{d}/in").items() if v[0] == stat.S_IFREG} == {
        k: v[-1] for k, v in before.items() if v[0] == stat.S_IFREG}


@test
def a_file_deleted_from_quarantine(d):
    make_small(d)
    quarantine(d)
    os.remove(f"{d}/q/2")
    done = restore(d, status=1)
    assert len(done["restored"]) == 2 and "neither here nor in the quarantine" in done["problems"][0]["error"]


@test
def a_file_changed_in_quarantine(d):
    make_small(d)
    quarantine(d)
    append(f"{d}/q/3")
    done = restore(d)
    assert [it["changed"] for it in done["restored"]] == [False, False, True]


@test
def damaged_manifests(d):
    make_small(d)
    quarantine(d)
    data = open(f"{d}/q/manifest", "rb").read()
    lines = data.split(b"\n")
    victim = f"{d}/in/victim".encode()
    write(victim, b"do not touch")
    # A line that can't be understood is reported, and the others still work. None can name a file outside.
    for bad in (b"file\t../in/victim\t1\t1\t1.0\t/tmp/x\tend", b"file\t1/../../in/victim\t1\t1\t1.0\t/tmp/x\tend",
                b"file\t9\t1\t1\t1.0\trelative\tend", b"file\t9\t1\t1\t1.0\t/tmp/..\tend", b"file\t9\t1\t1\t1.0\t/tmp/\tend",
                b"file\t9\t1\t1\t1.0\t/a\\x\tend", b"file\t9\t1\t1\t1.0\t/a\\x00\tend", b"\0" * 50, b"", b"end"):
        write(f"{d}/q/manifest", b"\n".join([*lines[:HEADER_LINES], bad, lines[-1]]))
        done = restore(d, status=1)
        assert len(done["problems"]) == 1 and done["restored"] == [], (bad, done)
        assert open(victim, "rb").read() == b"do not touch" and sorted(os.listdir(f"{d}/q")) == ["1", "2", "3", "manifest"]
    write(f"{d}/q/manifest", b"\n".join([*lines[:HEADER_LINES + 1], b"broken", *lines[HEADER_LINES + 1:]]))
    done = restore(d, status=1)
    assert len(done["restored"]) == 3 and len(done["problems"]) == 1
    for strange in (b"something else\n" * 30, b"short"):
        write(f"{d}/q/manifest", strange)
        assert b"isn't one of lastcopy's" in run("--restore", f"{d}/q", status=2).stderr
    os.remove(f"{d}/q/manifest")
    write(f"{d}/q/1", b"x")
    assert b"its manifest" in run("--restore", f"{d}/q", status=2).stderr
    assert b"Nothing was moved" in run("--restore", f"{d}/none", status=2).stderr


@test
def in_use_by_another(d):
    make_small(d)
    quarantine(d)
    before = snapshot(d)
    with open(f"{d}/q/manifest", "rb") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        assert b"another lastcopy is using it" in run("--restore", f"{d}/q", status=2).stderr
    assert snapshot(d) == before


# ---- What it asks of Linux

@test
def only_safe_calls(d):
    """The system calls of a whole quarantine and restore."""
    make_sample(d)
    allowed = {
        "execve", "open", "openat", "read", "close", "write", "stat", "lstat", "fstat", "newfstatat", "statx",
        "getdents64", "lseek", "mmap", "munmap", "mremap", "madvise", "mprotect", "brk", "exit", "exit_group",
        "arch_prctl", "rt_sigaction", "rt_sigprocmask", "sigaltstack", "getrandom", "getrlimit", "prlimit64",
        "sysinfo", "poll", "set_tid_address", "sched_getaffinity", "readlink", "readlinkat", "getcwd", "flock"}
    place = re.escape(os.path.realpath(d))
    for words, more in ((["--quarantine", f"{d}/q", f"{d}/in"], {"mkdir", "fsync", "renameat2"}),
                        (["--restore", f"{d}/q"], {"fsync", "renameat2"})):
        run(*words, before=["strace", "-f", "-qq", "-y", "-o", f"{d}/log"])
        used = set()
        for line in open(f"{d}/log", errors="replace"):
            found = re.match(r"\d+ +(\w+)\((.*)", line)
            if not found:
                continue
            name, rest = found.groups()
            used.add(name)
            if name in ("open", "openat") and "O_RDONLY" not in rest:
                assert "--quarantine" in words and re.search(r'/q/manifest", O_WRONLY\|O_CREAT\|O_EXCL\|', rest), line
            if name in ("open", "openat") and "O_RDONLY" in rest:
                assert not re.search(r"O_(CREAT|TRUNC|APPEND|TMPFILE)", rest), line
            if name == "write":
                assert re.match(rf"[12]<|\d+<{place}/q/manifest>", rest), line
            if name == "renameat2":
                assert ", RENAME_NOREPLACE)" in rest, line
        print("    system calls:", *sorted(used))
        assert more <= used <= allowed | more, used - allowed - more


if __name__ == "__main__":
    run_all(TESTS)
