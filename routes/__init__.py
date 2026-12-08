"""Flask route modules split out of app.py, one Blueprint per area.

``register_all(app)`` is called once by app.py. Add a new module to ``MODULES`` and give
it a ``register(app)`` function; see ``routes/bugs.py`` for the pattern.
"""

from routes import (activity, bugs, google_listing, help, ideas, media_ai,
                    search_presence, social)

MODULES = (activity, bugs, google_listing, help, ideas, media_ai, search_presence,
           social)


def register_all(app):
    for module in MODULES:
        module.register(app)
