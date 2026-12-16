# Wardo

If you maintain a large project, you may have noticed that, for some time now, many AI slop PRs have been submitted by contributors. If another maintainer without deep knowledge of a component gets assigned to such a PR and merges it, something may break. This project lets you keep an eye on the components that matter to you.

Wardo is a stateless Telegram bot that watches configured paths in GitHub repositories and notifies the owner about newly opened, queued for merge, merged and closed PRs touching them.

## Quick start

```bash
# fill in deploy/config.yaml: tokens, repos, your user id
docker compose -f deploy/docker-compose.yml up -d --build
docker logs -f wardo
```

## Configuration (`deploy/config.yaml`)

```yaml
github:
  token: ghp_xxxxxxxxxxxx                       # personal access token, public_repo scope

telegram:
  token: "123456789:AA...."                     # from @BotFather

wardo:
  poll_interval: 60                             # seconds between polls
  stall_interval: 600                           # alert if a repo has not synced for this long (seconds)
  check_interval: 60                            # how often the sentinel checks for stalls (seconds)
  ping_schedule: "0 9 * * *"                    # cron, sends an "I'm alive" ping
  allowed_user_id: 123456789                    # your Telegram user id
  repositories:
    - repo: ClickHouse/ClickHouse
      components:                               # component name -> watched paths
        query-plan:
          - src/Processors/QueryPlan/           # each path is a substring, regex or glob
        mergetree:
          - ^src/Storages/MergeTree/.*\.cpp$
          - src/Storages/MergeTree/*Background*
      title_filters:                            # optional: hide PRs whose title matches
        - "^Backport"
      label_filters:                            # optional: hide PRs with a matching label
        - "pr-backport"
      merge_queue: false                        # optional: set to false to stop queued notifications (default true)
```

## Commands (owner only)

By default, Wardo will automatically notify you about new, queued (added to the merge queue), merged and closed PRs. These commands are just handy.

- `/open [days]` — PRs opened in the last `days` days (default 1) touching watched paths
- `/queued` — PRs currently in the merge queue touching watched paths
- `/merged [days]` — PRs merged in the last `days` days (default 1) touching watched paths
- `/closed [days]` — PRs closed without merge in the last `days` days (default 1) touching watched paths
- `/check [pr url]` — explain why a PR is shown or hidden
- `/info` — watched repositories and settings
- `/help` — command list

## Tests

```bash
pip install pytest
python -m pytest tests/
```
