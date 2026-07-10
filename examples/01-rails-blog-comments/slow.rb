# =============================================================================
# SLOW — a classic Rails N+1, plus an aggregate-per-row.
#
# Scenario: a blog index that lists the 100 most recent posts. For each post we
# render the AUTHOR's name and the NUMBER OF COMMENTS.
#
# Total query count for a 100-post page:  1 + 100 + 100 = ~201 queries.
#   - 1   : load the posts
#   - 100 : one `SELECT authors.* WHERE id = ?` per post   (classic N+1)
#   - 100 : one `SELECT COUNT(*) FROM comments` per post    (aggregate-per-row)
# =============================================================================

# --- Models -----------------------------------------------------------------
class Author < ApplicationRecord
  has_many :posts
end

class Post < ApplicationRecord
  belongs_to :author
  has_many   :comments
end

class Comment < ApplicationRecord
  belongs_to :post
end

# --- Controller -------------------------------------------------------------
class PostsController < ApplicationController
  def index
    # ONE query so far. Associations are lazy — nothing about `author` or
    # `comments` is loaded yet. The N+1 is created later, in the view, because
    # this query never told ActiveRecord we'd need those associations.
    @posts = Post.order(created_at: :desc).limit(100)
  end
end

# --- View: app/views/posts/index.html.erb -----------------------------------
# The loop that turns 1 query into ~201 lives HERE, not in the controller —
# a reviewer scanning only the controller would miss it (catalog pattern #2:
# "N+1 hidden in a view/serializer").
#
#   <% @posts.each do |post| %>
#     <article>
#       <h2><%= post.title %></h2>
#
#       <%# post.author was never eager-loaded → fires a fresh              %>
#       <%#   SELECT * FROM authors WHERE id = ? LIMIT 1                     %>
#       <%# on EVERY iteration. 100 posts → 100 author queries. (pattern 1) %>
#       <p>by <%= post.author.name %></p>
#
#       <%# `.count` ALWAYS issues SELECT COUNT(*) FROM comments WHERE       %>
#       <%#   post_id = ?  — once per post, regardless of eager loading.     %>
#       <%# 100 posts → 100 COUNT queries. (pattern 4: aggregate-per-row)   %>
#       <span><%= post.comments.count %> comments</span>
#     </article>
#   <% end %>

# --- Equivalent JSON serializer (same bug, API flavour) ---------------------
# If this were a JSON API instead of ERB, the identical N+1 hides in the
# serializer. The fix is the same and still belongs in the controller query.
class PostSerializer < ActiveModel::Serializer
  attributes :id, :title, :author_name, :comments_count

  def author_name
    object.author.name        # N+1: one author query per serialized post
  end

  def comments_count
    object.comments.count     # aggregate-per-row: one COUNT per post
  end
end
