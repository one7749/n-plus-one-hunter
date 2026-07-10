# =============================================================================
# FAST — the same blog index, N+1 eliminated.
#
# Two independent problems, two fixes:
#   (A) author-per-post N+1   → eager-load with `includes(:author)`
#   (B) COUNT-per-post        → a `comments_count` COUNTER CACHE column
#
# Query count for a 100-post page:  ~201  →  2 queries.
#   - 1 : load the posts (comments_count is just a column on this row)
#   - 1 : load ALL needed authors in one `WHERE id IN (...)` (the preload)
#
# If you can't add a schema column, see the migration-free variant at the
# bottom (grouped COUNT), which lands at ~3 queries.
# =============================================================================

# --- Migrations needed for the counter cache + the FK index -----------------
#
# db/migrate/XXXXXX_add_comments_count_to_posts.rb
#   class AddCommentsCountToPosts < ActiveRecord::Migration[7.1]
#     def change
#       add_column :posts, :comments_count, :integer, null: false, default: 0
#     end
#   end
#
#   # One-time backfill for existing rows (run after the column exists):
#   #   Post.find_each { |p| Post.reset_counters(p.id, :comments) }
#
# db/migrate/XXXXXX_add_index_to_comments_post_id.rb
#   class AddIndexToCommentsPostId < ActiveRecord::Migration[7.1]
#     def change
#       # Makes the preload's `WHERE post_id IN (...)` (and the counter-cache
#       # UPDATEs) fast. Rails does NOT add this for a plain integer column —
#       # only `t.references`/`t.belongs_to` add an index automatically.
#       add_index :comments, :post_id
#     end
#   end

# --- Models -----------------------------------------------------------------
class Author < ApplicationRecord
  has_many :posts
end

class Post < ApplicationRecord
  belongs_to :author
  has_many   :comments
  # `comments_count` is now a real column, kept up to date by the counter cache
  # declared on Comment below.
end

class Comment < ApplicationRecord
  # counter_cache: true tells Rails to INCREMENT/DECREMENT posts.comments_count
  # automatically on create/destroy. Reading post.comments_count is then a
  # plain column read — ZERO extra queries. (Fix B, catalog pattern #4.)
  belongs_to :post, counter_cache: true
end

# --- Controller -------------------------------------------------------------
class PostsController < ApplicationController
  def index
    # `includes(:author)` moves author loading to the boundary: ActiveRecord
    # collects every post's author_id and issues ONE
    #   SELECT * FROM authors WHERE id IN (1,2,3,...)
    # then wires each author back onto its post. 100 author queries → 1.
    # (Fix A, catalog pattern #1; here `includes` picks `preload` — two
    # separate queries, no JOIN, no row duplication.)
    #
    # eager-load BEFORE limit so only THIS page's authors are fetched
    # (catalog pattern #9: pagination × N+1).
    @posts = Post.includes(:author).order(created_at: :desc).limit(100)
  end
end

# --- View: app/views/posts/index.html.erb -----------------------------------
#   <% @posts.each do |post| %>
#     <article>
#       <h2><%= post.title %></h2>
#
#       <%# author was preloaded above → no query fires here.               %>
#       <p>by <%= post.author.name %></p>
#
#       <%# reads the counter-cache COLUMN, not a COUNT query.              %>
#       <%# NOTE: use post.comments_count (the column). Do NOT write        %>
#       <%# post.comments.count — that would still fire SELECT COUNT(*)     %>
#       <%# per post and re-introduce the aggregate N+1.                    %>
#       <span><%= post.comments_count %> comments</span>
#     </article>
#   <% end %>

# --- Serializer (JSON API flavour) ------------------------------------------
class PostSerializer < ActiveModel::Serializer
  attributes :id, :title, :author_name, :comments_count

  def author_name
    object.author.name          # preloaded — no query
  end

  def comments_count
    object.comments_count       # counter-cache column — no query
  end
end

# =============================================================================
# VARIANT — no schema change (grouped COUNT instead of a counter cache).
#
# When you can't (or don't want to) add a column, replace fix B with a single
# grouped aggregate. Result: ~3 queries (posts + authors + one grouped COUNT).
# =============================================================================
class PostsController
  def index_without_counter_cache
    @posts = Post.includes(:author).order(created_at: :desc).limit(100)

    # ONE query returns { post_id => count } for the whole page. `left_joins`
    # isn't even needed here — we query the comments table directly.
    @comment_counts = Comment
                        .where(post_id: @posts.map(&:id))
                        .group(:post_id)
                        .count
    # In the view:  <%= @comment_counts.fetch(post.id, 0) %> comments
  end
end
