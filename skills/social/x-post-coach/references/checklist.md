# Review checklist for X posts

Eight items. For each one, give ✅ / ⚠️ / ❌ and a one-line reason that names the signal it
affects: predicted reply / quote / share, dwell and read-through, follow, or a negative
(not interested, mute, block, report). Then pick the 2–3 that matter most. Not every ⚠️ is worth
fixing.

## 1. Own perspective
- ✅ Says something only this person could say: a firsthand result, a number from their own
  work, an opinion with a reason.
- ⚠️ Has a view, but it's generic ("AI 會改變一切") or hedged into nothing.
- ❌ A repost of news, a quote, or a mood with nothing personal.
- Fixes: ask "what happened to you?" and "what do you think others get wrong?". Lead with the
  most surprising concrete detail. Use placeholders when you don't know it.
- Why: Original Content Rewards pays for "the creator's own voice, perspective, expertise"
  `[help]`. A take is also what people reply to and quote `[inference]`.

## 2. Clear topic and audience in the first line
- ✅ From the first line you know what it's about and who it's for.
- ⚠️ Topic clear, audience "everyone".
- ❌ Diary-like, no subject, or several unrelated topics.
- Fixes: name the niche up front ("Swift 6 遷移第三週", "給剛開始投美股的人"). Cut sentences
  aimed at a different crowd. Split unrelated topics into separate posts.
- Why: retrieval embeds the post and returns it to viewers nearby `[code]`. A clear subject puts it
  near the right people `[inference]`.

## 3. A reason to reply or quote (reply 5, quote 5 vs like 0.708 `[code]`)
- ✅ Leaves room to add something: a claim people will confirm or push back on, a specific
  question the author wants answered, an unfinished list others can extend.
- ⚠️ Complete and closed. Likeable, but nothing to add.
- ❌ Asks for replies with no substance ("留言 +1", "RT if you agree").
- Fixes: state a position plainly. End with a narrow question ("你遷移時最痛的是哪個 warning?",
  not "你們覺得呢?").

## 4. Worth sending to someone (copy-link 20, DM 5 `[code]`)
- ✅ Contains something a reader would send to a specific friend or colleague: a checklist, a
  number, a sharp line, a story that's "so you".
- ⚠️ Useful, but the useful part is buried or vague.
- ❌ No takeaway.
- Fixes: move the takeaway up. Make it concrete enough to be useful out of context.

## 5. Read-through and time spent (Oct 2026 model updates `[code]`)
- ✅ Every line earns the next. The hook's promise is paid off, and a thread doesn't trail off.
- ⚠️ Padding, a slow first line, or a thread where the best part is post 7 of 9.
- ❌ A teaser or bait-and-switch: the hook promises something the post never delivers.
- Fixes: cut the preamble. Put the payoff where people will see it. Trim a thread to what holds
  up, or turn it into one long post if the user has Premium.

## 6. Negative-signal risk (not interested −55.72, mute −58.8, block −31.2, report −234 `[code]`)
- ✅ Nothing the target reader would find annoying.
- ⚠️ A snarky tone toward a group, too many emoji or hashtags, a second promo in a row.
- ❌ Engagement bait, rage bait, dunking on a named person, misleading claims, repetitive
  self-promotion, keyword-stuffing a trending term.
- Fixes: delete the bait. Disagree with the idea, not the person. Make sure claims are true.
- Why: these are the heaviest weights, and blocks and reports also feed account labels
  (`agatha`) `[code]`.

## 7. Links and hashtags
- ✅ If there's a link, the post says what the reader will get and stands on its own without
  the click `[exec]`. 0–2 hashtags that real readers search `[help]`.
- ⚠️ A link with a thin caption, or 3+ hashtags.
- ❌ A bare link, or a hashtag wall.
- Fixes: write the 2–3 sentences of value first, then the link. Keep at most two specific
  hashtags, or none.

## 8. Timing and cadence
- ✅ Tied to something happening now and posted soon, or evergreen. Not stacked on top of the
  user's other posts.
- ⚠️ Reacting to news that's a day or two old with no new angle.
- ❌ Planning to post 5 times in an hour, or reacting after the topic is over 48 h old.
- Fixes: post on a trend while it is live, with the angle only the user has. Space posts out:
  each extra post from the same author in one feed load is discounted `[code]`. After 48 h a post
  is out of For You `[code]`, so a late reaction should be reframed as a lesson or follow-up.
- Don't name a "best hour". X doesn't publish one. Saying "post when your own followers are
  online" is an inference, and should be labelled as one.

## Format facts (see `x-ranking.md` §10)

- Free accounts: **280 weighted characters**. Chinese, Japanese, Korean characters and emoji
  count **2** each, so about **140 Chinese characters**. A URL counts as 23 `[counting]`.
- Premium: up to 25,000 characters `[help]`.
- For a Chinese post on a free account, count it: if it's over about 140 characters, split
  it into a thread or cut it.
