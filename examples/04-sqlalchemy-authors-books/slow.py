"""
SLOW: nested N+1 plus a per-row aggregate in SQLAlchemy 2.0.

Domain: Author 1--* Book 1--* Review.

This module is deliberately self-contained and runnable against an in-memory
SQLite database so it can double as a test corpus. Run it with SQL echo on to
watch the query storm:

    python slow.py

Query cost for N authors averaging M books each, and each book with R reviews:

    1              -- SELECT all authors
  + N              -- one lazy SELECT of `author.books` PER author
  + N * M          -- one lazy SELECT of `book.reviews` PER book
  --------------------------------------------------------------
  = 1 + N + N*M    queries.

`len(author.books)` does NOT save anything: to count the collection SQLAlchemy
must first load every Book row for that author. So the count and the loop share
the same N wasted queries; the reviews add the N*M term on top.
"""

from __future__ import annotations

from sqlalchemy import ForeignKey, create_engine, select
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    relationship,
)


class Base(DeclarativeBase):
    pass


class Author(Base):
    __tablename__ = "author"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    # Default lazy="select": touching `author.books` emits a fresh SELECT the
    # first time it is accessed, once per Author instance.
    books: Mapped[list["Book"]] = relationship(back_populates="author")


class Book(Base):
    __tablename__ = "book"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str]
    author_id: Mapped[int] = mapped_column(ForeignKey("author.id"))
    author: Mapped["Author"] = relationship(back_populates="books")
    # Also lazy: `book.reviews` is another SELECT per Book -> the N*M term.
    reviews: Mapped[list["Review"]] = relationship(back_populates="book")


class Review(Base):
    __tablename__ = "review"

    id: Mapped[int] = mapped_column(primary_key=True)
    stars: Mapped[int]
    body: Mapped[str]
    book_id: Mapped[int] = mapped_column(ForeignKey("book.id"))
    book: Mapped["Book"] = relationship(back_populates="reviews")


def seed(session: Session) -> None:
    """Create 3 authors x 2 books x 2 reviews so the N+1 is visible."""
    for a in range(3):
        author = Author(name=f"Author {a}")
        for b in range(2):
            book = Book(title=f"Book {a}.{b}", author=author)
            for r in range(2):
                book.reviews.append(Review(stars=(r + 3), body="x" * 200))
        session.add(author)
    session.commit()


def report(session: Session) -> None:
    # QUERY 1: load the authors.
    authors = session.scalars(select(Author)).all()

    for author in authors:
        # N+1 #1: `author.books` is lazy -> one SELECT per author.
        # `len(...)` still has to materialize the whole collection to count it.
        book_count = len(author.books)
        print(f"{author.name}: {book_count} books")

        for book in author.books:  # collection already loaded above this time
            # N+1 #2 (nested): `book.reviews` is lazy -> one SELECT per book.
            total_stars = sum(review.stars for review in book.reviews)
            print(f"  {book.title}: {total_stars} total stars")


def main() -> None:
    # echo=True prints every SQL statement so the 1 + N + N*M storm is visible.
    engine = create_engine("sqlite://", echo=True)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed(session)
        report(session)


if __name__ == "__main__":
    main()
