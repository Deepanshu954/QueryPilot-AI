"""The program: settings, then all parts, then the web around them. Start it with `uvicorn backend.main:app`."""

import logging
import sys

from .container import Container
from .settings import Settings
from .web.app import create_app

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)

# One visitor's forecast keeps Python busy. Switching threads more often (the default is 5 ms) lets the queries
# of all others go on beside it: 1,200 rows from SQLite took 3 seconds before, and less than 0.1 now.
sys.setswitchinterval(0.0001)

container = Container(Settings.load())
container.prepare()
app = create_app(container)
