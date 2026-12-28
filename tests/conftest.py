"""Pregătirea testelor cu ferestre: fără ecran, dar cu fonturile reale ale sistemului."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform.startswith("win"):
    # fără ele, Qt desenează pătrate late în loc de litere și lățimile măsurate nu mai spun nimic
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
