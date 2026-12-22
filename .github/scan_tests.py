"""Tests of the unproved scanner, for CI only.   scan_tests.py PROGRAM WORK_FOLDER

Each test makes a folder, runs the program on it, and checks that the folder is exactly as it was: names, contents,
sizes, permissions, owners, inodes, link counts, and modification and change times to the nanosecond.
"""
import concurrent.futures, hashlib, json, os, random, re, shutil, socket, stat, subprocess, sys, time

PROGRAM, WORK = sys.argv[1], sys.argv[2]
TESTS = []


def test(function):
    TESTS.append(function)
    return function


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def snapshot(folder):
    """Everything but access times, which reading may change. Permissions are lifted by sudo, not by a chmod."""
    listing = subprocess.run(
        ["sudo", "find", folder, "-printf", r"%p|%y|%s|%m|%U|%G|%i|%n|%T@|%C@|%l\0"], capture_output=True, check=True)
    sums = subprocess.run(
        ["sudo", "find", folder, "-type", "f", "-exec", "sha256sum", "-z", "{}", "+"], capture_output=True, check=True)
    return sorted(listing.stdout.split(b"\0")), sorted(sums.stdout.split(b"\0"))


def run(*arguments, status=0, before=(), folder=None):
    found = snapshot(folder) if folder else None
    done = subprocess.run([*before, PROGRAM, *arguments], capture_output=True, timeout=60)
    assert done.returncode == status, (done.returncode, done.stdout, done.stderr)
    if folder:
        assert snapshot(folder) == found, "THE FOLDER CHANGED"
    return done


def scan(folder, *options, roots=None, status=0, before=()):
    """The JSON report, and a check that the text one says the same."""
    roots = roots or [folder]
    report = json.loads(run("--json", *options, *roots, status=status, before=before, folder=folder).stdout)
    assert report["nothing_was_deleted"] is True
    assert report["complete"] is (status == 0)
    if not before:
        text = run(*options, *roots, status=status, folder=folder).stdout.decode()
        assert text.startswith("This is only a plan. Nothing was deleted, moved or changed.\n")
        assert (f"{report['could_be_removed']} file(s) could be removed, which would free {report['would_free']} "
                "bytes. Nothing was deleted.\n") in text
        assert text.count("  keep             ") == sum(len(it["keep"]) for it in report["sets"])
        assert ("This plan is incomplete" in text) is (status == 1)
    return report


def path_of(it):
    return bytes.fromhex(it["path_hex"]) if "path_hex" in it else os.fsencode(it["path"])


def plan(report, folder):
    """{names of the kept file: [(names of a removable file, bytes freed)]}, relative to the folder."""
    def names(items):
        return tuple(sorted(os.path.relpath(os.fsdecode(path_of(it)), folder) for it in items))
    return {names(s["keep"]): sorted((names(v["names"]), v["would_free"]) for v in s["could_remove"])
            for s in report["sets"]}


def check_claim(report):
    """The claim itself, on the real files: each removable one has a different, kept file with its bytes."""
    kept, gone = set(), set()
    for s in report["sets"]:
        first = path_of(s["keep"][0])
        data = open(first, "rb").read()
        kept |= {os.stat(path_of(it)).st_ino for it in s["keep"]}
        assert len({os.stat(path_of(it)).st_ino for it in s["keep"]}) == 1
        for victim in s["could_remove"]:
            for it in victim["names"]:
                assert open(path_of(it), "rb").read() == data
                assert os.stat(path_of(it)).st_ino != os.stat(first).st_ino
                gone.add(os.stat(path_of(it)).st_ino)
    assert not kept & gone


def reasons(report):
    return {os.path.basename(it["path"]): it["reason"] for it in report["skipped"]}


# ---- What counts as a copy

@test
def copies(d):
    write(f"{d}/a", b"one" * 1000)
    write(f"{d}/deep/er/b", b"one" * 1000)
    write(f"{d}/deep/c", b"one" * 1000)
    write(f"{d}/x", b"two" * 7)
    write(f"{d}/y", b"two" * 7)
    write(f"{d}/alone", b"only")
    report = scan(d)
    check_claim(report)
    assert report["could_be_removed"] == 3 and report["would_free"] == 2 * 3000 + 21, report
    assert [s["size"] for s in report["sets"]] == [3000, 21]
    assert report["files_looked_at"] == 6


@test
def same_size_but_different_bytes(d):
    write(f"{d}/a", b"x" * 5000 + b"1")
    write(f"{d}/b", b"x" * 5000 + b"2")
    write(f"{d}/c", b"1" + b"x" * 5000)
    report = scan(d)
    assert report["sets"] == [] and report["would_free"] == 0 and report["files_looked_at"] == 3


@test
def hard_links_are_not_copies(d):
    write(f"{d}/a", b"linked")
    os.link(f"{d}/a", f"{d}/b")
    assert scan(d)["sets"] == []


@test
def hard_links_beside_a_copy(d):
    write(f"{d}/a", b"linked")
    os.link(f"{d}/a", f"{d}/b")
    write(f"{d}/c", b"linked")
    report = scan(d)
    check_claim(report)
    assert plan(report, d) in ({("a", "b"): [(("c",), 6)]}, {("c",): [(("a", "b"), 6)]}), report


@test
def a_link_outside_the_scan_means_nothing_is_freed(d):
    write(f"{d}/in/a", b"linked")
    write(f"{d}/in/b", b"linked")
    victim = max("ab", key=lambda it: os.stat(f"{d}/in/{it}").st_ino)
    os.link(f"{d}/in/{victim}", f"{d}/outside")
    report = scan(d, roots=[f"{d}/in"])
    [removed] = report["sets"][0]["could_remove"]
    assert removed["would_free"] == 0 and removed["unseen_links"] == 1, report


@test
def the_same_path_twice(d):
    write(f"{d}/one/a", b"alone")
    assert scan(d, roots=[f"{d}/one", f"{d}/one"])["sets"] == []
    assert scan(d, roots=[f"{d}/one/a", f"{d}/one/./a", f"{d}/one/"])["sets"] == []
    write(f"{d}/two/a", b"copied")
    write(f"{d}/two/b", b"copied")
    report = scan(d, roots=[f"{d}/two", f"{d}/two/.", f"{d}/two/b"])
    check_claim(report)
    assert report["could_be_removed"] == 1 and report["would_free"] == 6, report
    assert len(report["sets"][0]["keep"]) == 1 and len(report["sets"][0]["could_remove"][0]["names"]) == 1


# ---- What is skipped

@test
def symbolic_links(d):
    write(f"{d}/in/a", b"target")
    write(f"{d}/out/b", b"target")
    os.symlink(f"{d}/in/a", f"{d}/in/to_file")
    os.symlink(f"{d}/out", f"{d}/in/to_folder")
    os.symlink("nowhere", f"{d}/in/broken")
    report = scan(d, roots=[f"{d}/in"])
    assert report["sets"] == [] and report["files_looked_at"] == 1
    assert reasons(report) == dict.fromkeys(["to_file", "to_folder", "broken"], "symbolic link")
    for root in (f"{d}/in/to_folder", f"{d}/in/to_folder/"):
        report = scan(d, roots=[root])
        assert report["files_looked_at"] == 0 and reasons(report) == {"to_folder": "symbolic link"}


@test
def empty_and_special_files(d):
    write(f"{d}/empty1", b"")
    write(f"{d}/empty2", b"")
    os.mkfifo(f"{d}/pipe")
    here = os.getcwd()
    s = socket.socket(socket.AF_UNIX)
    os.chdir(d)
    s.bind("socket")
    os.chdir(here)
    report = scan(d)
    assert report["sets"] == [] and report["files_looked_at"] == 0
    assert reasons(report) == {"empty1": "empty file", "empty2": "empty file", "pipe": "special file",
                               "socket": "special file"}


@test
def other_file_systems(d):
    write(f"{d}/a", b"same bytes")
    os.mkdir(f"{d}/mounted")
    subprocess.run(["sudo", "mount", "-t", "tmpfs", "-o", f"uid={os.getuid()}", "none", f"{d}/mounted"], check=True)
    try:
        write(f"{d}/mounted/b", b"same bytes")
        report = scan(d)
        assert report["sets"] == [] and reasons(report) == {"mounted": "on another file system"}
        both = scan(d, roots=[d, f"{d}/mounted"])  # naming it asks for it
        check_claim(both)
        assert both["could_be_removed"] == 1
    finally:
        subprocess.run(["sudo", "umount", f"{d}/mounted"], check=True)


# ---- What goes wrong

@test
def unreadable_files_and_folders(d):
    for name in ("a", "b", "locked"):
        write(f"{d}/{name}", b"same bytes")
    write(f"{d}/closed/c", b"same bytes")
    os.chmod(f"{d}/locked", 0)
    os.chmod(f"{d}/closed", 0)
    report = scan(d, status=1)
    os.chmod(f"{d}/closed", 0o755)
    check_claim(report)
    assert {os.path.basename(it["path"]) for it in report["errors"]} == {"locked", "closed"}, report
    assert all("ermission denied" in it["error"] for it in report["errors"]), report
    assert report["could_be_removed"] == 1
    missing = scan(d, roots=[f"{d}/missing"], status=1)
    assert len(missing["errors"]) == 1


@test
def over_the_memory_limit(d):
    for name in "abc":
        write(f"{d}/big_{name}", b"b" * 1000)
        write(f"{d}/small_{name}", b"s" * 10)
    report = scan(d, "--memory-limit", "2999", status=1)
    check_claim(report)
    [group] = report["left_out"]
    assert group["reason"] == "over the memory limit" and group["size"] == 1000 and len(group["files"]) == 3
    assert report["could_be_removed"] == 2 and [s["size"] for s in report["sets"]] == [10]
    assert scan(d, "--memory-limit", "3000")["could_be_removed"] == 4
    assert scan(d, "--memory-limit", "3K")["could_be_removed"] == 4


@test
def memory_stays_near_the_limit(d):
    """Four groups of two 30 MB files, under a limit of 64 MB."""
    for size in range(4):
        for it in "ab":
            write(f"{d}/{size}{it}", bytes([size]) * (30_000_000 + size))
    log = f"{d}.time"
    done = run("--json", "--memory-limit", "64M", d, before=["/usr/bin/time", "-f", "%M", "-o", log], folder=d)
    assert json.loads(done.stdout)["could_be_removed"] == 4
    peak = int(open(log).read()) * 1024
    print(f"    peak memory {peak / 1e6:.0f} MB")
    assert 60e6 < peak < 64 * 2**20 + 8e6, peak


@test
def the_folder_check_notices_changes(d):
    """`snapshot` has to be able to fail."""
    write(f"{d}/a", b"abc")
    for change in (lambda: os.chmod(f"{d}/a", 0o600), lambda: os.utime(f"{d}/a", ns=(1, 1)),
                   lambda: overwrite(f"{d}/a", b"abd", True), lambda: os.link(f"{d}/a", f"{d}/b"),
                   lambda: os.rename(f"{d}/b", f"{d}/c"), lambda: os.remove(f"{d}/c")):
        before = snapshot(d)
        change()
        assert snapshot(d) != before
    before = snapshot(d)
    open(f"{d}/a", "rb").read()
    assert snapshot(d) == before


def while_paused(d, call, when, change, **more):
    """Stops the program for 1.5 s before its `when`th `call`, and makes the change meanwhile."""
    pause = f"inject={call}:delay_enter=1500000:when={when}"
    running = subprocess.Popen(
        ["strace", "-qq", "-o", "/dev/null", "-e", f"trace={call}", "-e", pause, PROGRAM, "--json", d],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    time.sleep(0.7)
    assert running.poll() is None
    change()
    changed = snapshot(d)
    out, error = running.communicate(timeout=60)
    assert running.returncode == 1, (running.returncode, out, error)
    assert snapshot(d) == changed, "THE FOLDER CHANGED"
    return json.loads(out)


def changes(name, change, why):
    def body(d):
        for it in "ab":
            write(f"{d}/{it}", b"same" * 5000)
            write(f"{d}/steady_{it}", b"steady")
        # The first `read` is of `a`, the largest file with the first path.
        report = while_paused(d, "read", 1, lambda: change(d))
        [group] = report["left_out"]
        assert group["reason"] == "changed" and why in group["why"] and len(group["files"]) == 2, group
        assert [s["size"] for s in report["sets"]] == [6], report  # the other group is still planned
        check_claim(report)
    body.__name__ = name
    test(body)


def overwrite(path, data, restore_time=False):
    status = os.stat(path)
    with open(path, "r+b") as f:
        f.write(data)
    if restore_time:
        os.utime(path, ns=(status.st_atime_ns, status.st_mtime_ns))


def replace_by_link(d):
    write(f"{d}_other", b"same" * 5000)
    os.remove(f"{d}/b")
    os.symlink(f"{d}_other", f"{d}/b")


changes("changed_while_being_read", lambda d: overwrite(f"{d}/a", b"X"), "/a: its modification time changed")
changes("grown_while_being_read", lambda d: write(f"{d}/a", b"same" * 5001), "/a: it got longer")
changes("shrunk_while_being_read", lambda d: os.truncate(f"{d}/a", 100), "/a: it got shorter")
changes("grown_before_being_read", lambda d: write(f"{d}/b", b"same" * 5001), "/b: its size changed")
changes("changed_with_its_time_restored", lambda d: overwrite(f"{d}/b", b"X", True), "/b: its contents, links or")
changes("replaced_by_a_link", replace_by_link, "/b: it was replaced by a symbolic link")
changes("removed_by_someone_else", lambda d: os.remove(f"{d}/b"), "/b: it is gone")


@test
def changed_after_being_read(d):
    for it in "ab":
        write(f"{d}/{it}", b"same" * 5000)
    # `a` takes two reads, the second of which finds its end. So the third is of `b`.
    [group] = while_paused(d, "read", 3, lambda: overwrite(f"{d}/a", b"X"))["left_out"]
    assert "/a: its modification time changed" in group["why"], group


@test
def one_file_with_two_sizes(d):
    # A file with a name in each of two folders grows after the first folder was listed.
    write(f"{d}/one/x", b"12345")
    os.mkdir(f"{d}/two")
    os.link(f"{d}/one/x", f"{d}/two/y")
    write(f"{d}/five", b"12345")
    write(f"{d}/six", b"123456")
    # Two calls list the folder itself, and two more the first folder in it.
    report = while_paused(d, "getdents64", 5, lambda: write(f"{d}/one/x", b"123456"))
    assert report["sets"] == [], report
    assert sorted(it["size"] for it in report["left_out"]) == [5, 6]
    assert all("was listed twice, and in between its size changed" in it["why"] for it in report["left_out"]), report


@test
def failed_and_partial_reads(d):
    for it in "abc":
        write(f"{d}/{it}", b"same" * 5000)

    def inject(what, status):
        return scan(d, status=status, before=[
            "strace", "-qq", "-o", "/dev/null", "-e", "trace=read", "-e", f"inject=read:{what}"])
    report = inject("error=EIO:when=1", 1)
    [error] = report["errors"]
    assert error["path"].endswith("/a") and "only part of it could be read" in error["error"], report
    assert report["could_be_removed"] == 1
    check_claim(report)
    report = inject("error=EIO:when=2", 1)  # all the bytes came, but not the end
    assert "its end could not be read" in report["errors"][0]["error"], report
    report = inject("retval=0:when=1", 1)  # an end that comes too early
    assert "it got shorter" in report["left_out"][0]["why"] and report["sets"] == [], report
    assert inject("error=EINTR:when=1+2", 0)["could_be_removed"] == 2  # an interruption is no error


# ---- The program itself

@test
def odd_names(d):
    odd = [b"new\nline", b'quote"\\', b"\x1b[31mred", b"not\xffutf8", "right\u202eleft".encode(), "caf\u00e9".encode()]
    for name in odd:
        write(os.path.join(os.fsencode(d), name), b"same bytes")
    report = scan(d)
    check_claim(report)
    assert report["could_be_removed"] == len(odd) - 1
    text = run(d).stdout
    assert b"\x1b" not in text and "\u202e".encode() not in text and b"new\\u{a}line" in text


@test
def wrong_usage(d):
    os.mkdir(d)
    for words in ([], ["--delete", d], ["--memory-limit", d], ["--memory-limit", "5X", d], ["--memory-limit"], [""]):
        done = run(*words, status=2)
        assert done.stdout == b"" and b"usage:" in done.stderr
    assert b"never deletes" in run("--help").stdout
    run("--self-test")


@test
def it_only_reads(d):
    """Every system call of a run that meets each kind of file."""
    for name in ("a", "b", "locked"):
        write(f"{d}/{name}", b"same bytes")
    write(f"{d}/deep/c", b"same bytes")
    write(f"{d}/empty", b"")
    os.link(f"{d}/a", f"{d}/link")
    os.symlink("a", f"{d}/symlink")
    os.mkfifo(f"{d}/pipe")
    os.chmod(f"{d}/locked", 0)
    log = f"{d}.strace"
    run(d, status=1, before=["strace", "-f", "-qq", "-o", log], folder=d)
    names = set()
    for line in open(log, errors="replace"):
        found = re.match(r"\d+ +(\w+)\((.*)", line)
        if not found:
            continue
        name, rest = found.groups()
        names.add(name)
        if name in ("open", "openat", "openat2"):
            assert "O_RDONLY" in rest and not re.search(r"O_(WRONLY|RDWR|CREAT|TRUNC|APPEND|TMPFILE)", rest), line
            assert "/pipe" not in rest and "/symlink" not in rest, line
        if name in ("write", "writev"):
            assert re.match(r"[12],", rest), line
    print("    system calls:", *sorted(names))
    allowed = {
        "execve", "open", "openat", "read", "readv", "pread64", "close", "write", "writev", "stat", "lstat", "fstat",
        "newfstatat", "statx", "getdents64", "lseek", "mmap", "munmap", "mremap", "madvise", "mprotect", "brk",
        "exit", "exit_group", "arch_prctl", "rt_sigaction", "rt_sigprocmask", "sigaltstack", "getrandom",
        "clock_gettime", "prlimit64", "poll", "set_tid_address", "sched_getaffinity",
        "getrlimit", "sysinfo"}  # these two only ask for the stack's limit and the size of the memory
    assert names <= allowed, names - allowed


@test
def the_same_answer_as_an_independent_check(d):
    """400 random files, against groups by SHA-256."""
    chance = random.Random(7)
    pool = [bytes(chance.choices(b"ab", k=chance.randrange(1, 6))) * chance.choice([1, 1, 700]) for _ in range(60)]
    paths = []
    for i in range(400):
        path = f"{d}/{chance.randrange(9)}/{chance.randrange(3)}/{i}"
        if paths and chance.random() < 0.2:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            os.link(chance.choice(paths), path)
        else:
            write(path, chance.choice(pool))
        paths.append(path)
    report = scan(d)
    check_claim(report)
    files, freed, removed = {}, 0, 0
    for path in paths:
        data = open(path, "rb").read()
        files.setdefault(hashlib.sha256(data).digest(), {}).setdefault(os.stat(path).st_ino, []).append(path)
    expected = set()
    for group in files.values():
        if len(group) > 1:
            victims = sorted(group)[1:]
            removed += len(victims)
            freed += len(victims) * os.path.getsize(group[victims[0]][0])
            expected.add(frozenset(path for names in group.values() for path in names))
    got = {frozenset([it["path"] for it in s["keep"]] + [it["path"] for v in s["could_remove"] for it in v["names"]])
           for s in report["sets"]}
    assert got == expected and report["could_be_removed"] == removed and report["would_free"] == freed
    print(f"    {len(expected)} sets, {removed} files could be removed")


def attempt(function):
    folder = os.path.join(WORK, function.__name__)
    try:
        function(folder)
        return function.__name__, None
    except BaseException as error:  # noqa: BLE001
        import traceback
        return function.__name__, "".join(traceback.format_exception(error))[-3000:]


def run_all(tests, workers=6):
    """Runs the tests at the same time, except that one which changes the working folder goes first."""
    os.makedirs(WORK)
    failures = 0
    first = [it for it in tests if it is empty_and_special_files]
    others = [it for it in tests if it is not empty_and_special_files]
    results = [attempt(it) for it in first]
    with concurrent.futures.ThreadPoolExecutor(workers) as pool:
        for name, problem in [*results, *pool.map(attempt, others)]:
            print("FAILED" if problem else "ok    ", name)
            if problem:
                failures += 1
                print(problem)
    print(f"{len(tests) - failures} of {len(tests)} passed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    run_all(TESTS)
