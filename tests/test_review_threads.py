"""Unit tests for scripts/ci/review_threads.py (#454): thread states, bot
counting, the plain-text snippet rule, and that the informational run never
fails unless --strict is given."""

import importlib.util
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "review_threads", ROOT / "scripts/ci/review_threads.py"
)
rt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rt)


@pytest.fixture(autouse=True)
def _no_network_for_reviews(monkeypatch):
    """The review-body section makes its own call; tests never reach GitHub."""
    monkeypatch.setattr(rt, "fetch_reviews", lambda *a: ("h", [], False))


# Section: builders


def thread(resolved=False, outdated=False, authors=("bot",), bot=True, body="x"):
    nodes = []
    for i, login in enumerate(authors):
        typename = "Bot" if (bot and i == 0) else "User"
        nodes.append({"author": {"login": login, "__typename": typename}, "body": body})
    return {
        "isResolved": resolved,
        "isOutdated": outdated,
        "path": "a/b.py",
        "comments": {"nodes": nodes},
    }


# Section: classification


def test_states_resolved_answered_unanswered():
    assert rt.classify(thread(resolved=True))[0] == "resolved"
    assert rt.classify(thread(authors=("bot", "owner")))[0] == "answered"
    assert rt.classify(thread(authors=("bot",)))[0] == "unanswered"


def test_a_reply_by_the_starter_does_not_count_as_an_answer():
    assert rt.classify(thread(authors=("bot", "bot")))[0] == "unanswered"


def test_missing_author_is_unknown_not_a_crash():
    t = {"isResolved": False, "comments": {"nodes": [{"author": None, "body": ""}]}}
    assert rt.classify(t) == ("unanswered", "unknown", False)


# Section: summary text


def test_summary_counts_and_flags_bot_unanswered():
    text, counts = rt.summarize(
        [thread(), thread(resolved=True), thread(authors=("u", "o"), bot=False)], 7
    )
    assert counts == {
        "resolved": 1,
        "answered": 1,
        "unanswered": 1,
        "bot-reply-only": 0,
        "incomplete": 0,
        "bot_unanswered": 1,
    }
    assert "#7" in text and "1 from a bot" in text


def test_empty_threads_say_so():
    text, counts = rt.summarize([], 3)
    assert "No review threads." in text and counts["unanswered"] == 0


def test_snippet_is_plain_truncated_and_drops_markup():
    body = "<!-- hidden -->**Bold** | pipe `code` <b>tag</b> " + "z" * 300
    snip = rt._snippet(body)
    assert len(snip) <= rt.SNIPPET_CHARS
    assert "<" not in snip and "|" not in snip and "`" not in snip
    assert "hidden" not in snip


def test_table_cell_cannot_break_the_row_with_a_pipe_or_newline():
    text, _ = rt.summarize([thread(body="a | b\nc")], 1)
    row = next(ln for ln in text.splitlines() if ln.startswith("| unanswered"))
    assert row.count("|") == 7 and "\n" not in row


def test_table_cell_escapes_markdown_but_keeps_visible_characters():
    cell = rt._cell("docs/x_[draft](v2).md `tick` 100%*done*")
    assert "\\[" in cell and "\\]" in cell and "\\`" in cell and "\\*" in cell
    for visible in ("draft", "v2", "tick", "done"):
        assert visible in cell
    assert "\n" not in cell and "|" not in cell


def test_main_survives_a_closed_stdout(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setattr(rt, "fetch", lambda *a, **k: ([], False))
    monkeypatch.setattr(rt, "fetch_reviews", lambda *a, **k: ("head", [], False))
    import builtins

    def closed_print(*a, **k):
        raise ValueError("I/O operation on closed file")

    monkeypatch.setattr(builtins, "print", closed_print)
    assert rt.main(["--repo", "a/b", "--pr", "1"]) == 0


# Section: exit codes


def test_main_is_informational_unless_strict(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(rt, "fetch", lambda repo, pr, token: ([thread()], False))
    assert rt.main(["--repo", "o/r", "--pr", "1"]) == 0
    assert rt.main(["--repo", "o/r", "--pr", "1", "--strict"]) == 1


def test_main_writes_the_step_summary(monkeypatch, tmp_path):
    out = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(out))
    monkeypatch.setattr(rt, "fetch", lambda repo, pr, token: ([], False))
    assert rt.main(["--repo", "o/r", "--pr", "2"]) == 0
    assert "No review threads." in out.read_text()


# Section: pagination, fail-open and rendering (review 6012414622)


def test_thread_with_more_than_20_comments_is_not_judged_unanswered():
    t = thread(authors=("bot",))
    t["comments"]["pageInfo"] = {"hasNextPage": True}
    assert rt.classify(t)[0] == "incomplete"
    text, counts = rt.summarize([t], 5)
    assert counts["incomplete"] == 1 and counts["unanswered"] == 0
    assert "1 not judged" in text


def test_more_than_100_threads_is_disclosed():
    text, _ = rt.summarize([thread()], 5, more_threads=True)
    assert "Only the first 100 threads were read." in text
    text, _ = rt.summarize([thread()], 5, more_threads=False)
    assert "first 100" not in text


def test_fetch_failure_fails_open_with_an_unavailable_summary(monkeypatch, tmp_path):
    out = tmp_path / "s.md"
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(out))

    def boom(repo, pr, token):
        raise RuntimeError("secret-looking detail must not be echoed")

    monkeypatch.setattr(rt, "fetch", boom)
    assert rt.main(["--repo", "o/r", "--pr", "1"]) == 0
    text = out.read_text()
    assert "Report unavailable (RuntimeError)" in text
    assert "secret-looking" not in text
    assert rt.main(["--repo", "o/r", "--pr", "1", "--strict"]) == 1


def test_missing_token_and_bad_shape_also_fail_open(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    assert rt.main(["--repo", "o/r", "--pr", "1"]) == 0
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setattr(rt, "fetch", lambda repo, pr, token: {"unexpected": 1})
    assert rt.main(["--repo", "o/r", "--pr", "1"]) == 0


def test_snippet_drops_markdown_formatting_and_bare_urls():
    snip = rt._snippet(
        "**bold** _it_ ~~x~~ # head > quote \\ ! see https://evil.example/a?b=c now"
    )
    for ch in "*_~#>\\!":
        assert ch not in snip
    assert "https://" not in snip and "evil.example" not in snip
    assert "(link)" in snip


# Section: observed markers, file cell, bot replies, output I/O (#454, #1127)


def test_file_path_keeps_underscores_and_dots_but_not_pipes():
    assert rt._cell("scripts/ci/review_threads.py") == "scripts/ci/review_threads.py"
    assert "|" not in rt._cell("a|b\nc") and "\n" not in rt._cell("a|b\nc")
    text, _ = rt.summarize([thread(authors=("u",), bot=False)], 1)
    assert "a/b.py" in text


def test_bot_replies_alone_are_not_a_human_answer():
    t = thread(authors=("bot", "other-bot"), bot=True)
    t["comments"]["nodes"][1]["author"]["__typename"] = "Bot"
    assert rt.classify(t)[0] == "bot-reply-only"
    assert rt.classify(thread(authors=("bot", "owner")))[0] == "answered"
    text, counts = rt.summarize([t], 1)
    assert counts["bot-reply-only"] == 1 and "bot replies only" in text


def test_marker_is_observed_text_not_verification():
    def with_reply(body):
        t = thread(authors=("bot", "owner"))
        t["comments"]["nodes"][1]["body"] = body
        return t

    assert rt.marker(with_reply("fixed in 3b760a9")) == "commit ref"
    assert rt.marker(with_reply("Rejected: the date is real")) == "rejection note"
    assert rt.marker(with_reply("ok")) == "-"
    assert rt.marker(thread(authors=("bot",))) == "-"
    text, _ = rt.summarize([with_reply("fixed in 3b760a9")], 1)
    assert "does not check that a fix or reason is real" in text


def test_unwritable_summary_file_does_not_fail_the_run(monkeypatch, tmp_path):
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "no" / "such" / "f.md"))
    monkeypatch.setattr(rt, "fetch", lambda *a: ([thread()], False))
    assert rt.main(["--repo", "o/r", "--pr", "1"]) == 0


# Section: review bodies (observed text, #454)


def rev(body, oid="aaa", state="COMMENTED", login="reihl"):
    return {
        "author": {"login": login, "__typename": "User"},
        "state": state,
        "commit": {"oid": oid},
        "body": body,
    }


def test_review_facts_read_verdict_and_skip_none_findings():
    body = "**Findings:**\n- P1: none. P2: none.\n- Minor (x.py:1): thing\n**Verdict: PASS with follow-ups.**"
    who, state, on_head, verdict, claimed = rt.review_facts(rev(body), "aaa")
    assert (who, state, on_head, verdict) == (
        "reihl",
        "COMMENTED",
        True,
        "PASS with follow-ups",
    )
    assert claimed == {"Minor": 1}


def test_review_facts_pally_style_and_older_head():
    body = "Verdict: FINDINGS (two).\nP2: a real one\nP3: another\nP3: third"
    _, _, on_head, verdict, claimed = rt.review_facts(rev(body, oid="old"), "new")
    assert not on_head and verdict == "FINDINGS"
    assert claimed == {"P2": 1, "P3": 2}


def test_review_without_verdict_or_findings_is_dashes_and_empty_bodies_skipped():
    text = rt.summarize_reviews("h", [rev("hello"), rev("  ")])
    assert "| reihl | COMMENTED | older head | - | - |" in text
    assert text.count("| reihl |") == 1
    assert rt.summarize_reviews("h", [rev("")]) == ""


def test_review_section_says_it_is_not_verification():
    text = rt.summarize_reviews("aaa", [rev("Verdict: PASS")], more=True)
    assert "not verified" in text and "current head" in text
    assert "Nothing here checks that a finding was fixed" in text
    assert "newest 50 reviews" in text


def test_main_appends_review_section_and_fails_open_for_it(monkeypatch, tmp_path):
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "s.md"))
    monkeypatch.setattr(rt, "fetch", lambda *a: ([thread()], False))
    monkeypatch.setattr(
        rt, "fetch_reviews", lambda *a: ("aaa", [rev("Verdict: PASS")], False)
    )
    assert rt.main(["--repo", "o/r", "--pr", "1"]) == 0
    assert "Review bodies (observed text" in (tmp_path / "s.md").read_text()

    def boom(*a):
        raise RuntimeError("x")

    monkeypatch.setattr(rt, "fetch_reviews", boom)
    (tmp_path / "s.md").unlink()
    assert rt.main(["--repo", "o/r", "--pr", "1"]) == 0
    out = (tmp_path / "s.md").read_text()
    assert "Review bodies unavailable (RuntimeError)" in out and "1 thread(s)" in out


def test_verdict_comes_from_the_verdict_line_not_from_prose():
    body = "Asked for a verdict on the delta.\n- reason\n**Verdict: PASS with follow-ups.**"
    assert rt._verdict_word(body) == "PASS with follow-ups"
    assert rt._verdict_word("Verdict \u2014 **PASS**") == "PASS"
    assert rt._verdict_word("Verdict: CHANGES REQUESTED") == "CHANGES REQUESTED"
    assert rt._verdict_word("Verdict: FINDINGS (two non-blocking P3s)") == "FINDINGS"
    assert rt._verdict_word("we want a verdict later") == "-"
    # the last verdict line wins
    assert rt._verdict_word("Verdict: PASS\nlater\nVerdict: FINDINGS") == "FINDINGS"


def test_outcome_words_never_suppress_a_finding_line():
    body = (
        "- **P1 (not fixed):** still bad\n- P2 (unresolved): open\n"
        "- P3 (fixed in abc): old\n- Minor: none"
    )
    _, _, _, _, claimed = rt.review_facts(rev(body), "aaa")
    assert claimed == {"P1": 1, "P2": 1, "P3": 1}


def test_reviews_are_read_newest_first_and_overflow_is_disclosed():
    assert "reviews(last:50)" in rt.REVIEWS_QUERY
    assert (
        "hasPreviousPage" in rt.REVIEWS_QUERY and "__typename" not in rt.REVIEWS_QUERY
    )


def test_verdict_negation_qualifier_and_punctuation():
    vw = rt._verdict_word
    assert vw("Verdict: PASS - no follow-ups") == "PASS"
    assert vw("Verdict: PASS without follow-ups") == "PASS"
    assert vw("Verdict: PASS, no follow-ups needed") == "PASS"
    assert vw("**Verdict: PASS with follow-ups.**") == "PASS with follow-ups"
    assert vw("**Verdict on the delta: PASS**") == "PASS"
    assert vw("Verdict (delta only): **PASS**") == "PASS"
    assert vw("Verdict \u2014 **CHANGES REQUESTED**") == "CHANGES REQUESTED"
    assert vw("Verdict: maybe later") == "-"


def test_long_verdict_line_later_prose_and_extra_words():
    vw = rt._verdict_word
    long_line = "**Verdict: PASS with follow-ups** - " + "x " * 100
    assert vw(long_line) == "PASS with follow-ups"
    assert vw("Verdict: PASS\n\nVerdict words are parsed from the last line.") == "PASS"
    assert vw("Verdict: APPROVE with follow-up") == "APPROVE with follow-ups"
    assert vw("Verdict: PASSED") == "PASS"
    assert vw("Verdict (delta, re: 9101be7): PASS") == "PASS"
    assert vw("Verdict: FINDINGS\nVerdict: PASS") == "PASS"
