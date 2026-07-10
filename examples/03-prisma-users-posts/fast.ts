// examples/03-prisma-users-posts/fast.ts
//
// The rewrite of slow.ts. Same output shape (users -> posts -> comment count),
// but a BOUNDED number of queries instead of 1 + U + U*P.
//
// The whole dashboard now loads in ONE database round trip:
//   - relationLoadStrategy "join" -> a single SQL statement (LATERAL JOIN)
//   - default strategy ("query") -> 3 statements total (users, posts, counts),
//     which is O(1) in the number of rows, NOT O(U) or O(U*P).
//
// Either way the query count no longer grows with the size of the result set.
// That is the definition of "N+1 fixed".

import { PrismaClient } from "@prisma/client";

const prisma = new PrismaClient({ log: ["query"] });

interface PostView {
  id: number;
  title: string;
  commentCount: number;
}

interface UserView {
  id: number;
  name: string;
  posts: PostView[];
}

export async function getDashboardFast(): Promise<UserView[]> {
  // ONE query does everything the loops in slow.ts did:
  //
  //   - `select` at the top level trims columns: we return only id/name for
  //     the user and id/title for each post, instead of every column (fixes
  //     over-fetching — reference/prisma.md patterns #6 and #7).
  //
  //   - the nested `posts` relation is loaded in the same statement, so there
  //     is no per-user query (fixes the classic + nested N+1, patterns #1/#3).
  //
  //   - `_count: { select: { comments: true } }` asks the database to COUNT
  //     comments per post. No comment rows cross the wire; we get back a plain
  //     number (fixes count-per-row, pattern #4).
  //
  //   - `relationLoadStrategy: "join"` collapses it into a single round trip.
  //     Remove this line to fall back to the default separate-query strategy;
  //     the query count stays bounded either way.
  const users = await prisma.user.findMany({
    relationLoadStrategy: "join",
    select: {
      id: true,
      name: true,
      posts: {
        select: {
          id: true,
          title: true,
          _count: { select: { comments: true } },
        },
      },
    },
  });

  // No further queries below this line — everything is already in memory. The
  // mapping is pure data reshaping to keep the public return type identical to
  // slow.ts.
  return users.map(
    (user): UserView => ({
      id: user.id,
      name: user.name,
      posts: user.posts.map(
        (post): PostView => ({
          id: post.id,
          title: post.title,
          commentCount: post._count.comments, // a number, computed in the DB
        }),
      ),
    }),
  );
}

// ---------------------------------------------------------------------------
// Schema requirement: index the foreign keys.
//
// A single join query is only fast if the relation scalar (FK) columns are
// indexed. Prisma does not add these for you — declare them in schema.prisma:
//
//   model Post {
//     id       Int    @id @default(autoincrement())
//     title    String
//     authorId Int
//     author   User   @relation(fields: [authorId], references: [id])
//     comments Comment[]
//
//     @@index([authorId]) // join User -> Post uses an index scan
//   }
//
//   model Comment {
//     id     Int  @id @default(autoincrement())
//     postId Int
//     post   Post @relation(fields: [postId], references: [id])
//
//     @@index([postId]) // COUNT(comments) per post uses an index scan
//   }
//
// Without these indexes the rewritten query is correct and O(1) in query
// count, but each join/aggregate degrades to a sequential scan. See
// reference/prisma.md pattern #8.
//
// ---------------------------------------------------------------------------
// GraphQL variant: if this data is served through resolvers, the same fix
// applies. Either load `posts` (with `_count`) via a single top-level
// `include`/`select` and have the `User.posts` field resolver just return
// `parent.posts`, or batch the per-user calls with a per-request DataLoader.
// See reference/prisma.md, "GraphQL resolvers & DataLoader".
