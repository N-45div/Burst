#!/usr/bin/env python3
"""Three lines the big screen says, made once with Deepgram, for the public page's "Hear the big screen" button.
The guests in them are made up. Run it by hand on the Keeper: python3 samples.py (add --again to make them anew).

After that the button only plays these files: a visitor to the public page never makes Deepgram work.
"""
import os
import sys

import voice

HERE = os.path.dirname(os.path.abspath(__file__))
FOLDER = os.path.join(HERE, "data", "samples")
LINES = [
    "Say hello to Ada, the granddaughter from Pune!",
    "Ben is back, the neighbour from Kochi! Last time, on 28 December, Ben brought a snowman.",
    "Boom! Ada's wish burst the page. Ada wins the round! The whole computer went back in time in 3 seconds. Ben, your turn!",
]


def path_of(n):
    return os.path.join(FOLDER, "%d.mp3" % n)


def ready():
    """True when every sample is there, so the button can be offered."""
    return all(os.path.isfile(path_of(n)) for n in range(1, len(LINES) + 1))


def main():
    os.makedirs(FOLDER, exist_ok=True)
    for n, text in enumerate(LINES, 1):
        if os.path.isfile(path_of(n)) and "--again" not in sys.argv:
            print("already made:", path_of(n))
            continue
        mp3 = voice.speak(text)
        with open(path_of(n) + ".tmp", "wb") as f:
            f.write(mp3)
        os.replace(path_of(n) + ".tmp", path_of(n))
        print("made %s: %d bytes" % (path_of(n), len(mp3)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
