// examples/03-prisma-users-posts/slow.ts
//
// A realistic "user dashboard" handler with a CLASSIC N+1 problem, plus a
// nested N+1 for comment counts. This file is intentionally slow — it exists
// so the fix in fast.ts has something to be compared against.
//
// Cost model, with:
//   U = number of users
//   P = average posts per user
// Total SQL queries = 1 + U + (U * P)
//                     ^   ^      ^
//                     |   |      +-- one comment-count query per post
//                     |   +--------- one posts query per user
//                     +------------- one query to load the users
//
// For 50 users with 20 posts each that is 1 + 50 + 1000 = 1051 queries for a
// single page load. Every one of them is a separate database round trip.

import { PrismaClient } from "@prisma/client";

// `log: ["query"]` prints every executed SQL statement to stdout. Run this
// file and watch the flood of SELECTs — that flood IS the N+1 problem made
// visible. See reference/prisma.md, "Detecting N+1 at runtime".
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

export async function getDashboardSlow(): Promise<UserView[]> {
  // Query #1: load all users. So far so good — one query.
  const users = await prisma.user.findMany();

  const result: UserView[] = [];

  // The loop is where it goes wrong. Each iteration awaits MORE queries, so
  // the query count scales with the number of rows, not with the number of
  // logical "things we want".
  for (const user of users) {
    // Query #2..#(U+1): one posts query PER USER.
    // This is the classic N+1: we already have the user, but we go back to
    // the database once for every single one of them.
    const posts = await prisma.post.findMany({
      where: { authorId: user.id },
    });

    const postViews: PostView[] = [];

    for (const post of posts) {
      // Query explosion: one comment-count query PER POST (U * P of them).
      //
      // Two things are wrong here at once:
      //   1. It runs inside a nested loop -> nested N+1.
      //   2. It fetches every comment ROW only to read `.length`, transferring
      //      data we throw away. `_count` would return just the number.
      // See reference/prisma.md patterns #3 (nested) and #4 (count per row).
      const comments = await prisma.comment.findMany({
        where: { postId: post.id },
      });

      postViews.push({
        id: post.id,
        title: post.title,
        commentCount: comments.length, // rows fetched purely to be counted
      });
    }

    result.push({
      id: user.id,
      name: user.name,
      posts: postViews,
    });
  }

  return result;
}

// Note: wrapping the per-user queries in `Promise.all` would make them run
// concurrently and hide the latency under light load, but it would NOT reduce
// the query count — it would still be 1 + U + U*P statements hammering the
// database. Concurrency is not a fix for N+1; a single query is.
