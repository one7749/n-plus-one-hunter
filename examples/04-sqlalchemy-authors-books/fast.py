"""
FAST: the same report, N+1 eliminated.

Two fixes over slow.py:

  1. Eager-load the whole Author -> Book -> Review graph with chained
     `selectinload`. `selectinload` is the right loader for COLLECTIONS: it
     batches all children into a single `WHERE fk IN (...)` SELECT per level
     instead of one SELECT per parent, and (unlike joinedload) it does not
     multiply rows or break LIMIT/pagination.

  2. Compute the per-author book count in SQL with `func.count` + `group_by`
     instead of `len(author.books)`, so counting never has to materialize
     collections.

Query cost, independent of N and M:

    Graph load:  3 queries  (authors, all books, all reviews)
    Count:       1 query    (grouped COUNT)
    ----------------------------------------------------------
    Total:       4 queries, flat -- vs. 1 + N + N*M in slow.py.

Also note:
  * `author_id` / `book_id` carry `index=True`. `selectinload` filters children
    with `WHERE author_id IN (...)`; without the FK index that is a table scan.
  * `raiseload("*")` on the graph query turns any *unexpected* lazy access into
    an error, so a future edit that reintroduces an N+1 fails loudly instead of
    silently regressing. Great for tests/CI.
"""

from __future__ import annotations

from sqlalchemy import ForeignKey, create_engine, func, select
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    raiseload,
    relationship,
    selectinload,
)


class Base(DeclarativeBase):
    pass


class Author(Base):
    __tablename__ = "author"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    books: Mapped[list["Book"]] = relationship(back_populates="author")


class Book(Base):
    __tablename__ = "book"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str]
    # index=True: the FK selectinload/joins filter on. Not automatic.
    author_id: Mapped[int] = mapped_column(ForeignKey("author.id"), index=True)
    author: Mapped["Author"] = relationship(back_populates="books")
    reviews: Mapped[list["Review"]] = relationship(back_populates="book")


class Review(Base):
    __tablename__ = "review"

    id: Mapped[int] = mapped_column(primary_key=True)
    stars: Mapped[int]
    body: Mapped[str]
    book_id: Mapped[int] = mapped_column(ForeignKey("book.id"), index=True)
    book: Mapped["Book"] = relationship(back_populates="reviews")


def seed(session: Session) -> None:
    for a in range(3):
        author = Author(name=f"Author {a}")
        for b in range(2):
            book = Book(title=f"Book {a}.{b}", author=author)
            for r in range(2):
                book.reviews.append(Review(stars=(r + 3), body="x" * 200))
        session.add(author)
    session.commit()


def report(session: Session) -> None:
    # ONE query, in SQL, for the counts: SELECT author_id, COUNT(book.id)
    # ... GROUP BY author_id. No collections materialized.
    count_rows = session.execute(
        select(Author.id, func.count(Book.id))
        .join(Book, Book.author_id == Author.id, isouter=True)
        .group_by(Author.id)
    ).all()
    book_counts = {author_id: n for author_id, n in count_rows}

    # THREE queries for the whole graph:
    #   1) authors
    #   2) all books   WHERE author_id IN (...)
    #   3) all reviews WHERE book_id   IN (...)
    # raiseload("*") makes any OTHER lazy relationship access raise, so this
    # query's loader coverage is enforced.
    authors = session.scalars(
        select(Author).options(
            selectinload(Author.books).selectinload(Book.reviews),
            raiseload("*"),
        )
    ).all()

    for author in authors:
        print(f"{author.name}: {book_counts[author.id]} books")
        for book in author.books:  # preloaded, no SQL
            total_stars = sum(review.stars for review in book.reviews)  # preloaded
            print(f"  {book.title}: {total_stars} total stars")


def main() -> None:
    engine = create_engine("sqlite://", echo=True)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed(session)
        report(session)


if __name__ == "__main__":
    main()
