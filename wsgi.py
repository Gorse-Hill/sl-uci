"""WSGI entry point: `gunicorn wsgi:app`. Seeds synthetic data on first start when the database file is missing."""
import os

from sluci import config
from sluci.api import create_app
from sluci.seed import seed

if not os.path.exists(config.DB_PATH):
    seed(reset=True)
app = create_app()
