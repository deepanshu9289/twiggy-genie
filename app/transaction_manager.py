import logging

from contextlib import contextmanager

from app.database import get_connection


# Configure module logger

logger = logging.getLogger(__name__)


# Reusable database transaction manager

@contextmanager
def database_transaction(write=False):

    if type(write) is not bool:

        raise ValueError(
            "Transaction write mode must be a boolean."
        )

    conn = None

    try:

        # Open database connection

        conn = get_connection()


        # Start appropriate transaction

        if write:

            conn.execute("BEGIN IMMEDIATE")

        else:

            conn.execute("BEGIN")


        # Provide connection to service function

        yield conn


        # Commit successful transaction

        conn.commit()


    except BaseException:

        # Roll back unsuccessful transaction

        if conn is not None:

            try:

                conn.rollback()

            except Exception:

                logger.error(
                    "Database transaction rollback failed."
                )


        # Preserve original exception

        raise


    finally:

        # Always attempt connection cleanup

        if conn is not None:

            try:

                conn.close()

            except Exception:

                logger.error(
                    "Database connection cleanup failed."
                )