"""Records the README's demo in CI.   demo.py PROGRAM OUTPUT.gif

It really runs each command in a new folder, and draws what the command printed. Nothing is typed in by hand.
"""
import os, subprocess, sys

from PIL import Image, ImageDraw, ImageFont

program, output = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
PLACE = "/tmp/demo"
COLUMNS, ROWS, SIZE = 94, 12, 15
BACK, TEXT, PROMPT, COMMAND, GOOD = "#11151c", "#c9d1d9", "#7ee787", "#ffffff", "#a5d6ff"

font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", SIZE)
wide = font.getlength("M")
high = SIZE + 5


def draw(lines, cursor=False):
    image = Image.new("RGB", (int(wide * COLUMNS) + 32, high * ROWS + 28), BACK)
    pen = ImageDraw.Draw(image)
    shown = lines[-ROWS:]
    for row, (kind, line) in enumerate(shown):
        y = 14 + row * high
        if kind == "command":
            pen.text((16, y), "$", font=font, fill=PROMPT)
            pen.text((16 + 2 * wide, y), line + ("\u2588" if cursor and row == len(shown) - 1 else ""), font=font, fill=COMMAND)
        else:
            pen.text((16, y), line, font=font, fill=GOOD if "Nothing was deleted" in line or line.endswith(": OK") else TEXT)
    return image.quantize(32, dither=Image.Dither.NONE)


os.makedirs(f"{PLACE}/bin")
os.symlink(program, f"{PLACE}/bin/lastcopy")
os.makedirs(f"{PLACE}/photos/backup")
for name, data in {"beach.jpg": b"b" * 41000, "backup/beach.jpg": b"b" * 41000, "backup/beach (1).jpg": b"b" * 41000,
                   "cat.jpg": b"c" * 23000}.items():
    with open(f"{PLACE}/photos/{name}", "wb") as f:
        f.write(data)
environment = {**os.environ, "PATH": f"{PLACE}/bin:{os.environ['PATH']}", "LC_ALL": "C.UTF-8"}

screen, frames, times = [], [], []


def frame(milliseconds, cursor=False):
    frames.append(draw(screen, cursor))
    times.append(milliseconds)


def say(command, pause, clear=False):
    if clear:
        screen.clear()
    screen.append(("command", ""))
    frame(300, True)
    for end in range(3, len(command) + 3, 3):
        screen[-1] = ("command", command[:end])
        frame(40, True)
    frame(200, True)
    done = subprocess.run(command, shell=True, cwd=PLACE, env=environment, capture_output=True, text=True, check=True)
    assert not done.stderr, done.stderr
    for line in done.stdout.expandtabs(3).splitlines():
        screen.append(("output", line if len(line) <= COLUMNS else line[:COLUMNS - 1] + "\u2026"))
    screen.append(("output", ""))
    frame(pause)


def sums():
    return {os.path.relpath(os.path.join(at, it), PLACE): open(os.path.join(at, it), "rb").read()
            for at, _, files in os.walk(f"{PLACE}/photos") for it in files}


before = sums()
say("lastcopy photos", 4300)
say("lastcopy --quarantine set-aside photos | tail -n 8", 5000, clear=True)
assert len(sums()) == 2
say("lastcopy --restore set-aside", 3300, clear=True)
assert sums() == before  # everything is back
assert sum(times) <= 16000, sum(times)
frames[0].save(output, save_all=True, append_images=frames[1:], duration=times, loop=0, optimize=True)
print(f"{len(frames)} frames, {sum(times) / 1000:.0f} s, {os.path.getsize(output) / 1000:.0f} kB")
frames[-1].save(output.replace(".gif", ".png"))
