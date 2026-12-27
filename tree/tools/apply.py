#!/usr/bin/env python3
"""Runs ON THE TREE. Adds one decoration to the live page.

Reads a JSON file: {"html": "...", "files": [{"path": "...", "content": "..."}], "shell": "..."}
- files are written inside the site folder
- html is inserted just before </body>; nothing is ever removed
- shell runs last, as the sprite user, and may do anything to this machine

This Sprite holds no keys, and the keeper can rewind it, so "anything" is safe.
"""
import json
import os
import subprocess
import sys

SITE = "/home/sprite/tree/site"


def main():
    deco = json.load(open(sys.argv[1], encoding="utf-8"))
    os.chdir(SITE)

    for f in deco.get("files") or []:
        path = os.path.normpath(os.path.join(SITE, f["path"]))
        if not path.startswith(SITE + os.sep):
            print("skipped file outside the site:", f["path"])
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as out:
            out.write(f["content"])
        print("wrote", f["path"])

    html = deco.get("html") or ""
    if html:
        page = open("index.html", encoding="utf-8").read()
        cut = page.rfind("</body>")
        if cut < 0:
            page = page + "\n" + html + "\n"
        else:
            page = page[:cut] + html + "\n" + page[cut:]
        with open("index.html", "w", encoding="utf-8") as out:
            out.write(page)
        print("inserted", len(html), "characters of html")

    shell = deco.get("shell") or ""
    if shell:
        try:
            r = subprocess.run(["bash", "-lc", shell], capture_output=True, text=True, timeout=90)
            print("shell exit", r.returncode)
            print((r.stdout or "")[-600:])
            print((r.stderr or "")[-600:])
        except subprocess.TimeoutExpired:
            print("shell timed out after 90 s")


if __name__ == "__main__":
    main()
