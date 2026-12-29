"""Put the server package on sys.path so `import app` / `import database` still work."""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
SERVER = os.path.join(ROOT, 'server')
CLIENT = os.path.join(ROOT, 'client')
DOCS = os.path.join(ROOT, 'docs')

if SERVER not in sys.path:
    sys.path.insert(0, SERVER)
if os.path.dirname(__file__) not in sys.path:
    sys.path.insert(0, os.path.dirname(__file__))
