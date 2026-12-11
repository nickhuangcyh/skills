# What X itself says about how posts are recommended

X has no single "how to make your posts go further" article. What it has is better in one
way and worse in another: the actual For You ranking code, published by xAI, with the
production weights in it. It is precise about *what is predicted and how much it counts*,
and silent about *how to write*. Writing advice in this skill is inferred from it, and
labelled as such.

## Contents
1. Sources and labels
2. Where a post can show up
3. How a post is scored
4. The weights
5. Adjustments after scoring
6. Filters that remove a post before it is ranked
7. Visibility labels (separate from ranking)
8. How replies are ranked
9. Help Center and executive statements
10. Format facts
11. What the sources do not say
12. Reasonable inferences (ours, label them as such)

## 1. Sources and labels

| Label | Source | How it was read |
| --- | --- | --- |
| `[code]` | xai-org/x-algorithm, "X For You Feed Algorithm", https://github.com/xai-org/x-algorithm, commit `0045f53` (2026-12-11). README, `vm-ranker/params.rs`, `home-mixer/params/param.rs`, `home-mixer/scorers/author_cold_start.rs`, `docs/BIDIRECTIONAL_BOOST_CHANGE.md`, `grox/flows/reply_spam/*` | Read in full |
| `[counting]` | twitter/twitter-text `config/v3.json`, the official character-counting library | Read in full |
| `[help]` | X Help Center pages (help.x.com) | **Search extracts only**: the site refuses automated fetches. Wording is near-verbatim, not checked against the live page |
| `[exec]` | Posts by X executives (Nikita Bier, Elon Musk), as quoted in news coverage | Secondhand |
| `[inference]` | This skill's reasoning from the above | Ours |

The README says production defaults are written into the repo by cron, and that experiments
at about 10%+ of traffic should be visible in it. Weights can still change. When a number
matters to the user, say it is "as of commit 0045f53, December 2026".

## 2. Where a post can show up `[code]`

- "The For You feed is assembled per request. Posts come from two places:"
  - "**In-Network** — `thunder/` keeps recent posts from the accounts a viewer follows in memory"
  - "**Out-of-Network** — `phoenix/` retrieval and `simclusters/` find posts from accounts the
    viewer does not follow. `popular_posts_source` adds a shared list of popular recent posts."
- SimClusters "Clusters accounts and posts by who engages with what, then uses the clusters to
  find candidates." Phoenix retrieval "Embeds the viewer and each post as vectors, and returns
  the posts nearest the viewer."
- "Both are ranked together by the same model. **Phoenix** reads the viewer's recent engagement
  history and predicts, for each post, how likely the viewer is to take each action on it."
- The Following tab is a separate, reverse-chronological feed `[help]`.

## 3. How a post is scored `[code]`

Phoenix predicts a probability for each action:

```
Engagement    favorite · reply · repost · quote · share · share via DM · share via copy link
Clicks        post · profile · link · photo expand · video open · quoted post
Attention     video quality view · dwell · dwell time · click dwell time · video continuation seconds · profile visit seconds
Author        follow author
Negative      not interested · mute author · block author · report · not dwelled
```

"Final Score = Σ (weight_i × P(action_i))". "Positive actions carry positive weights, negative
actions negative ones."

**How to read the weights.** The README warns against reading them as counts: "it'd be
incorrect to see that a report has 468 times higher weight than a like and conclude that e.g.
'1 report cancels out 468 likes'. The weights are a multiple on your own predicted probability
of Liking, Reporting, etc, which is substantially driven by your own behavior." A code comment
adds: "These weights reflect a combination of how much an action is valued in ranking and
typical propensities of these actions across the X network (e.g. negative feedback is overall
rare)", and "the baseline probability of a Report is more than 1000x lower than a Like, so it's
weighted more to allow the prediction to affect the final ranking at all."

Also in that comment: "Directly navigating to a post (i.e., coordinating via groupchat) has no
ranking impact." Engagement only counts when it happens on a post served in Home Timeline.

Dated updates in the README:
- Oct 8, 2026: "Ranking predicts time spent much better."
- Oct 13, 2026: "Retrieval trained to surface posts people read all the way through."

## 4. The weights `[code]` (`vm-ranker/params.rs`, commit 0045f53)

| Predicted action | Weight |
| --- | --- |
| share via copy link | 20.0 |
| reply | 5.0 |
| quote | 5.0 |
| share via DM | 5.0 |
| follow author | 4.0 |
| share | 2.118 |
| repost | 1.0 |
| favorite (like) | 0.708 |
| continuous click-dwell time | 0.385 |
| click | 0.274 |
| open link | 0.2 |
| dwell, photo expand, quoted click | 0.05 |
| profile visit seconds | 0.01 |
| continuous dwell time | 0.0075 |
| video quality view, video open, profile click, Grok analyze | 0.0 |
| not dwelled | −0.02 |
| block author | −31.2 |
| not interested | −55.72 |
| mute author | −58.8 |
| report | −234.0 |

Mutual follows: `BidirectionalFollowReplyWeightBoost` = 15.0. In the words of
`docs/BIDIRECTIONAL_BOOST_CHANGE.md`, it "boosts original posts from people you mutually follow
by increasing the weight on the predicted probability that you'll reply to a post from one of
those authors who you mutually follow". It shipped at 20 on July 13, 2026 and was set to 15 on
July 24, 2026.

## 5. Adjustments after scoring `[code]`

- "**Author Diversity**: each post after an author's first is multiplied by a decaying factor,
  down to a floor." (decay 0.5, floor 0.25)
- "**Out-of-Network Discount**: posts from accounts the viewer does not follow are multiplied by
  a factor below 1, as are replies and reposts from accounts the viewer does follow." (0.75)
- "**New-Author Boost**: posts from authors whose impressions are below a threshold are lifted
  toward a target position." Parameters: impression threshold 200, post age at most 7,200 s
  (2 h), follower cap 50,000. The code also checks the viewer's languages and has
  treatment/control arms per author, so **it looks experiment-gated. Don't promise it applies
  to the user.**
- vm-ranker also "reorders candidates with DPP over their embeddings" (a diversity step).

## 6. Filters that remove a post before it is ranked `[code]`

From the README's pre-scoring filter table, the ones that matter to an author:
- "Posts older than 48 hours" (`AgeFilter`)
- "Reposts and replies from accounts the viewer does not follow, and replies whose parent is
  missing" (`OONRetweetReplyFilter`). **A reply does not reach strangers' For You feeds.** It
  is seen in the conversation and by the replier's own followers.
- "Posts matching the viewer's muted keywords"
- "Posts from accounts the viewer blocks or mutes"
- "For new accounts, out-of-network posts below an engagement threshold" (the *viewer* is new)
- "A percentage of posts set by each post's like count" (`FavHoldoutFilter`)
- Post-selection: "Additional branches of the same conversation" are collapsed.

## 7. Visibility labels (separate from ranking) `[code]`

"Ranking decides the order. Visibility filtering decides whether a post can be shown at all."
- `grox/` "Runs as posts are published. Classifiers for categories such as spam, adult content
  and violent media".
- `agatha/` labels an account "from how others respond to its posts: blocks, reports and spam
  reports relative to favorites".
- `bdsm/` "Reads the sequence of actions an account takes over time to identify signs of
  inauthentic or abusive behavior."
- `user-cred-v2/` "Runs PageRank over the follow graph and engagement edges, and turns the
  resulting mass into a per-account score."
- Some rules apply "only when the post is a recommendation from an account the viewer does not
  follow … spam caught at high recall, for instance. The same post is allowed to a follower."
- **Under the Hood** (https://x.com/i/jf/under_the_hood) shows "the visibility-impacting labels
  that have been applied to their account and posts". If a user says reach collapsed suddenly,
  point them there first.

## 8. How replies are ranked `[code]`

`grox/flows/reply_spam/` scores replies with a Grok model. The input is the thread rendered with
signals and the follower count, the output is a score bucketed 0–3, and there is a "large account"
threshold of 100,000 followers. The prompt is deliberately unpublished: "prompts are excluded to
reduce gameability of the system." Separate classifiers look for coordinated spam and multi-step
reply spam.

What this does and doesn't tell you: replies under a post are ranked by a model that reads them,
and spammy or coordinated replies are detected. It does **not** say what earns a high score.
Don't claim specific criteria.

## 9. Help Center and executive statements

These are secondhand. Use them, but say where they came from.
- `[help]` "About your For you timeline": For You shows "posts from accounts and Topics you
  follow as well as recommended posts".
- `[help]` "Our approach to recommendations": content can stay on X but "may not be eligible for
  amplification", e.g. in recommendations from accounts you don't follow.
- `[help]` "How to use hashtags": "We recommend using no more than 2 hashtags per post."
- `[help]` Authenticity / platform manipulation: "We prohibit inauthentic use of X engagement
  features to artificially impact traffic or disrupt people's experience." The examples include
  coordinated likes, replies, reposts and follows, repeatedly engaging the same posts or
  accounts, and bulk or duplicative posting.
- `[help]` X Premium: longer posts "up to 25,000 characters"; "everyone will be able to read
  longer posts, but only Premium subscribers can create them." Premium includes "reply
  prioritization", but how it works is not described in anything we could read.
- `[help]` Original Content Rewards: qualifying content "reflects the creator's own voice,
  perspective, expertise, reporting, or creativity". The eligibility thresholds are reported
  only by third parties, so don't quote them.
- `[exec]` Nikita Bier on links (2026): links "were never 'deboosted'"; they got lower engagement
  because the in-app browser covered the engagement buttons. "Just post the link in the body of
  the post and provide sufficient context about what the user will see before they click it."
  A post "should stand on its own even without a link".
- `[exec]` Elon Musk on the goal: "unregretted user-seconds" (2023 onwards, repeated in 2025).

## 10. Format facts

- `[counting]` "maxWeightedTweetLength": 280. Most Latin characters weigh 1. **CJK characters
  (Chinese, Japanese, Korean) and emoji default to weight 2**, so a free account's Chinese post
  holds about 140 characters. A URL always counts as 23.
- `[help]` Premium: up to 25,000 characters per post.
- `[help]` No more than 2 hashtags recommended.
- `[code]` Video: `MinVideoDurationMs` = 10,000. How it is used was not checked; don't build advice on it.
- Communities on X: reported in 2026 as being wound down (third-party only). Don't recommend
  them without the user confirming they still exist.

## 11. What the sources do not say

Don't present any of these as X's guidance:
- the best time of day or week to post
- the ideal length, or whether threads beat long posts
- whether images or video get more reach (the media weights are small or zero, and that is all
  we know)
- any Premium or verified boost in For You. None was found in the 2026 parameters, and the 2023
  "2x–4x" claims are third-party
- what the Grok reply scorer rewards
- how long the "early" window is. The only time limits in the code are the 48 h filter and the
  2 h new-author window
- anything about hashtags affecting ranking

## 12. Reasonable inferences (ours, label them as such)

- **Write for replies, quotes and sends, not likes.** Reply, quote and DM-share are each 5,
  copy-link share is 20, a like is 0.708. A post people want to answer, argue with, or send to
  a friend is predicted to be worth far more than one they merely like.
- **Avoid anything that makes people mute, hit Not interested, block or report.** Those are the
  heaviest weights. Rage bait, bait-and-switch hooks and repetitive self-promotion invite them,
  and blocks and reports also feed account-level labels (`agatha`).
- **Pay off the hook and keep people reading.** Time spent and read-through were the two
  2026 model updates. Padding, vague teasers and threads that trail off work against both.
- **The opening has to make the topic obvious.** Retrieval embeds the post and finds nearby
  viewers. A clear subject helps it land near the right ones.
- **Space your posts out.** Within one feed load, each further post from the same author is
  discounted (decay 0.5, floor 0.25). Five posts in a row compete with each other for the same
  reader.
- **Your timeliness window is two days at most.** After 48 hours a post is out of For You
  entirely.
- **Replies build relationships, not reach to strangers.** On X a reply isn't recommended to
  people who don't follow the replier. It works in the conversation itself and with your own
  followers. Talk with your mutuals, since replies on their posts carry the extra boost.
- **Pods and DM-shared links to "go like this" don't help.** Engagement from direct navigation
  has no ranking impact, and coordinated engagement breaks the authenticity rules.
- **Bare links underperform for a reason you can fix.** Give the context in the post itself, so
  the post earns replies and dwell without the click.
