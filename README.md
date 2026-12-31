# Nick Huang's Agent Skills

Agent Skills for Claude Code, Codex, Gemini CLI and other agents that support the open [Agent Skills](https://github.com/vercel-labs/skills) format.

> 🎬 **Looking for the vlog editor?** It moved to its own repo: **[cutmatic](https://github.com/nickhuangcyh/cutmatic)**. You direct. Your agent edits.

## Skills

| Category | Skill | What it does |
| --- | --- | --- |
| 💬 Social | [`threads-post-coach`](skills/social/threads-post-coach) | Reviews, rewrites and drafts Threads posts and replies from Meta's own account of how Threads recommends posts. Never invents your experiences. |
| 💬 Social | [`x-post-coach`](skills/social/x-post-coach) | Reviews, rewrites and drafts X (Twitter) posts, threads, replies and quotes from X's open-source ranking code and Help Center. Checks the 280-character limit (Chinese counts double), links and hashtags. Never invents your experiences. |
| 💬 Social | [`reddit-post-coach`](skills/social/reddit-post-coach) | Picks the right subreddit, checks the post against its rules, and writes titles, posts and comments the community upvotes instead of removing, from Reddit's own Help Center, Reddiquette and Reddit Pro playbook. Handles self-promotion honestly. |

## Install

```bash
npx skills add nickhuangcyh/skills                              # pick from the list
npx skills add nickhuangcyh/skills --skill threads-post-coach   # install one skill
```

Or as a Claude Code plugin:

```text
/plugin marketplace add nickhuangcyh/skills
/plugin install social-skills@nickhuangcyh-skills
```

## Notes

- [Share buyback backtest](docs/buyback-backtest.md) (Chinese): why the Taiwan and US buyback trading skills were removed.

## License

[MIT](LICENSE) © 2026 Nick Huang
