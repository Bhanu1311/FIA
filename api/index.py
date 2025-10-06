import os, sys

# Ensure the app package path is available
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_DIR = os.path.join(BASE_DIR, 'uniform-shop')
if APP_DIR not in sys.path:
    sys.path.append(APP_DIR)

from app import app as application  # WSGI entrypoint for Vercel

