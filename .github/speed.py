"""Times the program on generated folders of 1,000 files.   speed.py PROGRAM WORK_FOLDER"""
import json, os, random, re, statistics, subprocess, sys, time

PROGRAM, WORK = sys.argv[1], sys.argv[2]


def make(folder, sizes, copies):
    chance = random.Random(1)
    bodies = []
    for i in range(1000):
        data = chance.choice(bodies) if i >= 1000 - copies else chance.randbytes(sizes(chance))
        bodies.append(data)
        path = f"{folder}/{i % 20}/{i}"
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)


def measure(name, folder):
    total = sum(os.path.getsize(os.path.join(at, f)) for at, _, files in os.walk(folder) for f in files)
    times = []
    for _ in range(7):
        start = time.perf_counter()
        done = subprocess.run([PROGRAM, "--json", folder], capture_output=True)
        times.append(time.perf_counter() - start)
        assert done.returncode == 0, done
    report = json.loads(done.stdout)
    used = subprocess.run(["/usr/bin/time", "-v", PROGRAM, folder], capture_output=True, text=True).stderr
    peak = int(re.search(r"Maximum resident set size \(kbytes\): (\d+)", used)[1])
    print(f"{name}: 1000 files, {total / 1e6:.1f} MB; median {statistics.median(times) * 1000:.0f} ms, "
          f"from {min(times) * 1000:.0f} to {max(times) * 1000:.0f} ms over {len(times)} runs; "
          f"peak memory {peak / 1024:.0f} MiB; {report['could_be_removed']} could be removed, "
          f"which would free {report['would_free'] / 1e6:.1f} MB")


def measure_moves(name, folder):
    """Each time into a new quarantine, and back again."""
    out, back = [], []
    for i in range(3):
        for words, times in ((["--quarantine", f"{WORK}/q{i}", folder], out), (["--restore", f"{WORK}/q{i}"], back)):
            start = time.perf_counter()
            done = subprocess.run([PROGRAM, "--json", *words], capture_output=True)
            times.append(time.perf_counter() - start)
            assert done.returncode == 0, done
    print(f"{name}: scanning and moving 300 files, median {statistics.median(out) * 1000:.0f} ms; "
          f"putting them back, {statistics.median(back) * 1000:.0f} ms")


make(f"{WORK}/mixed", lambda chance: int(min(5e6, max(100, chance.lognormvariate(10.5, 1.5)))), 300)
measure("mixed sizes, 300 copies", f"{WORK}/mixed")
measure_moves("mixed sizes", f"{WORK}/mixed")
make(f"{WORK}/equal", lambda chance: 65536, 300)
measure("all of one size, 300 copies", f"{WORK}/equal")
