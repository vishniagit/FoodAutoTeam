"""Literal case-insensitive bounded search; SQLite casefold; PostgreSQL locale lower plus explicit Latin/Cyrillic mapping."""
from sqlalchemy import func, or_


def contains_text(db, columns, term):
    if db.get_bind().dialect.name == 'sqlite':
        # SQLite's built-in lower/LIKE only folds ASCII. Register on this connection,
        # without altering stored values or global SQLAlchemy engine behavior.
        connection=db.connection().connection.driver_connection
        connection.create_function('slim_casefold',1,lambda value: value.casefold() if value is not None else None,deterministic=True)
        return or_(*(func.slim_casefold(column).contains(term.casefold(),autoescape=True) for column in columns))
    # PostgreSQL lower follows database locale; C can leave Cyrillic uppercase.
    # Explicit Russian/ASCII mapping is portable across server locales, without
    # requiring ICU, CREATE COLLATION privileges or changes to stored text.
    # Basis: https://www.postgresql.org/docs/17/functions-string.html
    upper='ABCDEFGHIJKLMNOPQRSTUVWXYZАБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ'
    lower=upper.lower()
    return or_(*(func.translate(func.lower(column),upper,lower).contains(term.lower(),autoescape=True) for column in columns))
