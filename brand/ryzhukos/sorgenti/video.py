import os
import shutil
import subprocess

from playwright.sync_api import sync_playwright

BG = "radial-gradient(80% 100% at 30% 30%,#17293F 0%,#0A1220 55%,#03060B 100%)"
jobs = [
    (
        "out/animati/ryzhukos-logo-scuro-animato.svg",
        1920,
        1080,
        1500,
        "ryzhukos-logo-animato.mp4",
        BG,
        13,
    ),
    (
        "out/animati/ryzhukos-icona-app-animata.svg",
        1080,
        1080,
        900,
        "ryzhukos-icona-animata.mp4",
        "#03060B",
        11,
    ),
]
FPS = 30
with sync_playwright() as p:
    b = p.chromium.launch()
    for src, W, H, w_svg, out, bg, SECS in jobs:
        svg = (
            open(src, encoding="utf-8")
            .read()
            .replace(
                '<svg xmlns="http://www.w3.org/2000/svg"',
                f'<svg id="root" style="width:{w_svg}px;height:auto" xmlns="http://www.w3.org/2000/svg"',
                1,
            )
        )
        html = f'<html><body style="margin:0;width:{W}px;height:{H}px;background:{bg};display:flex;align-items:center;justify-content:center">{svg}</body></html>'
        open("_v.html", "w", encoding="utf-8").write(html)
        pg = b.new_page(viewport={"width": W, "height": H})
        pg.goto("file://" + os.getcwd() + "/_v.html")
        pg.wait_for_timeout(300)
        d = "/tmp/frames/" + out
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
        for i in range(FPS * SECS):
            t = i / FPS
            pg.evaluate(
                """t => { document.getAnimations().forEach(a => { a.pause(); a.currentTime = t*1000; });
                               const s = document.getElementById('root'); s.pauseAnimations(); s.setCurrentTime(t); }""",
                t,
            )
            pg.screenshot(path=f"{d}/f{i:04d}.png")
        pg.close()
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-framerate",
                str(FPS),
                "-i",
                f"{d}/f%04d.png",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-crf",
                "18",
                "-movflags",
                "+faststart",
                f"out/animati/{out}",
            ],
            check=True,
        )
        print("fatto", out, os.path.getsize(f"out/animati/{out}") // 1024, "kB")
    b.close()
os.remove("_v.html")
