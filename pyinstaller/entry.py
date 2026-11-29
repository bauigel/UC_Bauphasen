#!/usr/bin/env python3
"""PyInstaller-Einstiegspunkt (eigenes Unterverzeichnis, damit die Launcher-Datei
bauablauf.py im Projekt-Root das Paket src/bauablauf bei der Analyse nicht
ueberschattet).

Build:  pyinstaller bauablauf.spec --clean --noconfirm   -> dist/bauablauf[.exe]
"""
import os
import sys

# Nur im nicht-gefreezten Zustand (direkter Lauf zu Testzwecken) src/ aufloesen;
# PyInstaller findet das Paket ueber pathex in bauablauf.spec.
if not getattr(sys, "frozen", False):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from bauablauf.cli import main

if __name__ == "__main__":
    main()
