from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row


@contextmanager
def connection(settings):
    with psycopg.connect(settings.database_url, row_factory=dict_row, connect_timeout=7,
                         prepare_threshold=None) as conn:
        yield conn
