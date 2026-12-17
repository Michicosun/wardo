import pytest

from wardo.clients import github
from wardo.config import config
from wardo.services import utils, watcher

CFG = config.Config(
    github=config.GithubConfig(token="x"),
    telegram=config.TelegramConfig(token="y"),
    wardo=config.WardoConfig(poll_interval=5, stall_interval=50, check_interval=5, ping_schedule="0 9 * * *", allowed_user_id=42,
                             repositories=[config.Repository(repo="x/y", components=[config.Component(name="core", paths=["src/"])],
                                                             title_filters=[], label_filters=[], merge_queue=True)]),
)


class FakeTG:
    def __init__(self):
        self.sent = []

    def send(self, chat_id, text):
        self.sent.append((chat_id, text))


def make_watcher(monkeypatch):
    monkeypatch.setattr(utils, "now", lambda: github._parse_ts("2026-07-10T01:00:00Z"))
    w = watcher.Watcher(CFG)
    w.tg = FakeTG()
    w.boot = github._parse_ts("2026-07-01T00:00:00Z")
    w.gh.open_prs = lambda repo, cutoff, **kwargs: []
    w.gh.queued_prs = lambda repo, cutoff, **kwargs: []
    w.gh.merged_prs = lambda repo, cutoff, **kwargs: []
    w.gh.closed_prs = lambda repo, cutoff, **kwargs: []
    return w


def test_is_pr_matched(node):
    repo = config.Repository(repo="x/y",
                             components=[config.Component(name="core", paths=["src/", "QueryPlan"]),
                                         config.Component(name="cpp", paths=[r"\.cpp$"])],
                             title_filters=["^Backport", "Sync"],
                             label_filters=["backport", r"^ci-"], merge_queue=True)

    assert utils.is_pr_matched(node(files=["src/a.py"]), repo)
    assert utils.is_pr_matched(node(files=["lib/QueryPlan/opt.h"]), repo)
    assert utils.is_pr_matched(node(files=["lib/Data.cpp"]), repo)
    assert not utils.is_pr_matched(node(files=["docs/readme.md"]), repo)

    assert not utils.is_pr_matched(node(title="Backport #1: Fix"), repo)
    assert not utils.is_pr_matched(node(title="Auto Sync files"), repo)
    assert utils.is_pr_matched(node(title="Fix Backport logic"), repo)

    assert not utils.is_pr_matched(node(labels=["pr-backport"]), repo)
    assert not utils.is_pr_matched(node(labels=["ci-fail"]), repo)
    assert utils.is_pr_matched(node(labels=["documentation"]), repo)

    bare = config.Repository(repo="x/y", components=[config.Component(name="core", paths=["src/"])],
                             title_filters=[], label_filters=[], merge_queue=True)
    assert utils.is_pr_matched(node(title="Backport", labels=["pr-backport"]), bare)

    # globs work for paths; title/label filters are regex-only, so glob-style ones are inert
    globs = config.Repository(repo="x/y", components=[config.Component(name="keeper", paths=["*Coordination*"])],
                              title_filters=["*WIP*"], label_filters=["pr-*-upstream"], merge_queue=True)
    assert utils.is_pr_matched(node(files=["src/Coordination/KeeperStorage.cpp"]), globs)
    assert utils.is_pr_matched(node(files=["src/Coordination/K.cpp"], title="Some WIP change"), globs)
    assert utils.is_pr_matched(node(files=["src/Coordination/K.cpp"], labels=["pr-sync-upstream"]), globs)


@pytest.mark.parametrize("eta, expected", [
    (7598, "~2h 7m"),
    (3600, "~1h 0m"),
    (1238, "~21m"),
    (20, "~1m"),
    (0, "~1m"),
    (None, "unknown"),
])
def test_queued_pr_message_shows_merge_eta(node, eta, expected):
    text = utils.queued_pr_message(node(queued="2026-07-10T00:30:00Z", eta=eta), "x/y", ["core"])
    assert text.endswith(f"<b>Components:</b> core\n<b>Merge ETA:</b> {expected}")


def test_pr_message_has_no_merge_eta(node):
    text = utils.pr_message(node(queued="2026-07-10T00:30:00Z", eta=600), "x/y", ["core"])
    assert "Merge ETA" not in text and text.endswith("<b>Components:</b> core")


def test_matched_components(node):
    components = [config.Component(name="core", paths=["src/"]),
                  config.Component(name="docs", paths=["docs/"]),
                  config.Component(name="keeper", paths=["*Coordination*"])]
    assert utils.matched_components(node(files=["src/a.py", "docs/readme.md"]), components) == ["core", "docs"]
    assert utils.matched_components(node(files=["src/Coordination/K.cpp"]), components) == ["core", "keeper"]
    assert utils.matched_components(node(files=["lib/x.h"]), components) == []


@pytest.mark.parametrize("method, extra, event", [
    ("open_prs", {}, "🔴 New"),
    ("queued_prs", {"queued": "2026-07-10T00:30:00Z", "eta": 600}, "🟡 Queued"),
    ("merged_prs", {"merged": "2026-07-10T00:30:00Z"}, "🟣 Merged"),
    ("closed_prs", {"closed": "2026-07-10T00:30:00Z"}, "🟢 Closed"),
])
def test_round_notifies_matched_pr_once(node, monkeypatch, method, extra, event):
    w = make_watcher(monkeypatch)
    prs = [node(number=7, **extra), node(number=8, files=["docs/x.md"], **extra)]
    setattr(w.gh, method, lambda repo, cutoff, **kwargs: prs)

    w._round()
    w._round()

    texts = [t for _, t in w.tg.sent]
    assert len(texts) == 1 and "pull/7" in texts[0] and texts[0].startswith(f"{event}\n")
    assert ("Merge ETA" in texts[0]) == (method == "queued_prs")


@pytest.mark.parametrize("method, field, event", [
    ("queued_prs", "queued", "🟡 Queued"),
    ("closed_prs", "closed", "🟢 Closed"),
])
def test_round_notifies_again_when_event_repeats(node, monkeypatch, method, field, event):
    w = make_watcher(monkeypatch)
    first = [node(number=7, **{field: "2026-07-10T00:30:00Z"})]
    second = [node(number=7, **{field: "2026-07-10T00:45:00Z"})]

    for prs in (first, first, second, second):
        setattr(w.gh, method, lambda repo, cutoff, **kwargs: prs)
        w._round()

    texts = [t for _, t in w.tg.sent]
    assert len(texts) == 2 and all("pull/7" in t and t.startswith(f"{event}\n") for t in texts)


def test_round_skips_merge_queue_when_disabled(node, monkeypatch):
    w = make_watcher(monkeypatch)
    monkeypatch.setattr(w.repos[0], "merge_queue", False)
    calls = []
    w.gh.queued_prs = lambda repo, cutoff, **kwargs: calls.append(repo) or [node(number=7, queued="2026-07-10T00:30:00Z")]

    w._round()

    assert calls == [] and w.tg.sent == []
    assert w.since["x/y"] == github._parse_ts("2026-07-10T01:00:00Z")


def test_round_pads_cutoff_and_advances_since(monkeypatch):
    w = make_watcher(monkeypatch)
    seen = {}
    w.gh.open_prs = lambda repo, cutoff, **kwargs: seen.setdefault("cutoff", cutoff) and []

    w._round()

    assert seen["cutoff"] == github._parse_ts("2026-07-10T00:00:00Z")
    assert w.since["x/y"] == github._parse_ts("2026-07-10T01:00:00Z")


def test_round_skips_prs_created_before_boot(node, monkeypatch):
    w = make_watcher(monkeypatch)
    w.boot = github._parse_ts("2026-07-10T01:00:00Z")
    w.gh.open_prs = lambda repo, cutoff, **kwargs: [node(number=7, created="2026-07-09T00:00:00Z")]

    w._round()

    assert w.tg.sent == []
