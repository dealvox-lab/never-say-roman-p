#!/usr/bin/env python3
# never-say-it-twice CLI and hook entry point.
# This file stays syntax-safe for old Pythons, so the version guard always runs first.
import os
import sys

if sys.version_info < (3, 8):
    sys.stderr.write("never-say-it-twice needs Python 3.8 or later\n")
    sys.exit(0)

sys.dont_write_bytecode = True  # never write into the plugin folder
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from nsit.cli import main  # noqa: E402

sys.exit(main(sys.argv[1:]))
