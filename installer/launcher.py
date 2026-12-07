"""Entry point of the installed program (PriceChangeExplainer.exe).

Starts the local web page on 127.0.0.1 (a free port if 8765 is busy) and opens the browser.
Closing this console window stops the program.
"""

import sys

from pce.app import serve

if __name__ == "__main__":
    try:
        serve()
    except KeyboardInterrupt:
        sys.exit(0)
