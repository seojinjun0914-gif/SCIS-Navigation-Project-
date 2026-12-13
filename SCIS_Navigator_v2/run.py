"""Run this file in PyCharm. Python 3.9 or later is enough, with no packages to install."""
import argparse
import base64
import html
from pathlib import Path
import re
import webbrowser

from routing import load_map, route_script

ROOT = Path(__file__).resolve().parent
SITE = ROOT / "website"


def uri(name, mime):
    raw = (SITE / name).read_bytes()
    return f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")


def single_page(script):
    """Inline every dependency so the resulting page also works from file://."""
    page = (SITE / "index.html").read_text(encoding="utf-8")
    css = (SITE / "style.css").read_text(encoding="utf-8")
    for filename in ("400Regular.woff", "700Bold.woff"):
        font_path = "assets/" + filename
        css = css.replace(font_path, uri(font_path, "font/woff"))
    page = page.replace('<link rel="stylesheet" href="style.css">', "<style>" + css + "</style>")
    page = page.replace('href="logo.svg"', 'href="' + uri("logo.svg", "image/svg+xml") + '"')
    scripts = re.findall(r'<script defer src="([\w.-]+\.js)"></script>', page)
    if not scripts:
        raise ValueError("Expected script elements in website/index.html")
    inline = []
    for name in scripts:
        source = script if name == "campus.js" else (SITE / name).read_text(encoding="utf-8")
        page = page.replace(f'<script defer src="{name}"></script>', "")
        inline.append("<script>\n" + source.replace("</script", r"<\/script") + "\n</script>")
    notices = [(SITE / "assets" / f).read_text(encoding="utf-8")
               for f in ("OFL.txt", "lucide-license.txt")]
    credit = "SCIS map data from https://github.com/danielpikachu/SCIS-3D-Dynamic-Navigation"
    inline.append('<template id="credits">' + html.escape("\n\n".join([credit] + notices)) + "</template>")
    return page.replace("</body>", "\n".join(inline) + "\n</body>")


def build():
    script = route_script(load_map())
    page = single_page(script)
    target = ROOT / "SCIS_Navigator.html"
    (SITE / "campus.js").write_text(script, encoding="utf-8")
    target.write_text(page, encoding="utf-8")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Rebuild the SCIS map and open it locally.")
    parser.add_argument("--build-only", action="store_true", help="just refresh the web files")
    args = parser.parse_args()
    output = build()
    print(f"Open {output}")
    if not args.build_only:
        webbrowser.open(output.as_uri())
