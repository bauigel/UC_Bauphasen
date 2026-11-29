#!/usr/bin/env python3
"""Ausfuehrbarer Launcher fuer das bauablauf-Konsolen-Tool (ohne Installation).

Aufruf:  ./bauablauf.py DATEI1.ifc [DATEI2.ifc ...] [--out AUSGABE/] [--export all]
         python bauablauf.py DATEI1.ifc ...
Alternative nach Installation (pip install .):  bauablauf DATEI1.ifc ...
Oder als Modul:  python -m bauablauf DATEI1.ifc ...   (aus dem Ordner src/)
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from bauablauf.cli import main

if __name__ == "__main__":
    main()
