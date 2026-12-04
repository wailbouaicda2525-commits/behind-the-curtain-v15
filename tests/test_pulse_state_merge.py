"""Regression tests for the 2026-12-03 pulse outage: concurrent runs vs. one JSON file.

Two cron wakes overlapped. The first published its story and finalized its claim row
*inside* the array; the second had claimed its own story from a stale dispatch checkout.
Both commits touched the same lines, ``git pull --rebase`` wrote conflict markers into
``state/napoleon_vvs_publication_claims.json`` and the next read died with
``JSONDecodeError: Expecting property name enclosed in double quotes:
line 34 column 1 (char 1493)`` — the whole pulse failed, the publisher step was skipped,
and the durable claim was left unreadable.

These tests drive real git repositories through the same recovery the workflow runs.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pulse_state_merge as merge_tool

CLAIMS = "state/napoleon_vvs_publication_claims.json"
HISTORY = "state/napoleon_vvs_history.json"


def git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False)


def claim(slot: str, event_id: str, status: str) -> dict:
    return {"slot": slot, "event_id": event_id, "story_title": f"Story {event_id}",
            "status": status, "claimed_at_utc": "2026-12-03T21:55:59Z", "run_id": "1",
            "run_attempt": "1", "resolution_note": "note"}


def write_state(repo: Path, claims: list[dict], history: list[dict]) -> None:
    (repo / "state").mkdir(exist_ok=True)
    (repo / CLAIMS).write_text(json.dumps({"version": 1, "claims": claims}, indent=2) + "\n", encoding="utf-8")
    (repo / HISTORY).write_text(json.dumps(history, indent=2) + "\n", encoding="utf-8")


def commit(repo: Path, message: str) -> None:
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", message)


def setup_remote_and_worktree(tmp_path: Path, base_claims, base_history):
    """A bare origin plus a worktree, cloned the way actions/checkout would."""
    bare = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "--initial-branch=main", str(bare)], check=True)
    seed = tmp_path / "seed"
    seed.mkdir()
    subprocess.run(["git", "init", "-q", "--initial-branch=main", str(seed)], check=True)
    for key, value in (("user.email", "bot@behindthecurtain.local"), ("user.name", "Pulse Bot"),
                       ("commit.gpgsign", "false")):
        git(seed, "config", key, value)
    write_state(seed, base_claims, base_history)
    commit(seed, "base")
    git(seed, "branch", "-M", "main")
    git(seed, "remote", "add", "origin", str(bare))
    git(seed, "push", "-q", "origin", "main")
    return bare, seed


def overlapping_run(seed: Path, claims, history, message="theirs: persist pulse story"):
    """Publish the other run's state straight onto origin/main."""
    write_state(seed, claims, history)
    commit(seed, message)
    git(seed, "push", "-q", "origin", "main")


def dispatch_checkout(bare: Path, tmp_path: Path) -> Path:
    repo = tmp_path / "worktree"
    subprocess.run(["git", "clone", "-q", "--branch", "main", str(bare), str(repo)], check=True)
    git(repo, "config", "user.email", "bot@behindthecurtain.local")
    git(repo, "config", "user.name", "Pulse Bot")
    git(repo, "config", "commit.gpgsign", "false")
    return repo


def run_merge_tool(repo: Path, monkeypatch, ref="MERGE_HEAD") -> int:
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "argv", ["pulse_state_merge.py", "--ref", ref,
                                      "--claims", CLAIMS, "--history", HISTORY])
    return merge_tool.main()


def test_worst_case_recovery_keeps_every_claim_from_both_runs(tmp_path, monkeypatch):
    base_claims = [claim("pulse-a", "btc:a", "completed")]
    base_history = [{"id": "btc:a", "accepted_at_utc": "2026-12-03T10:00:00Z"}]
    bare, seed = setup_remote_and_worktree(tmp_path, base_claims, base_history)
    repo = dispatch_checkout(bare, tmp_path)

    # This run claims its own story (head of the stale dispatch checkout).
    write_state(repo, base_claims + [claim("pulse-c", "btc:c", "claimed")],
                base_history + [{"id": "btc:c", "accepted_at_utc": "2026-12-03T15:00:00Z"}])
    commit(repo, "chore(napoleon-vvs): claim pulse slot [skip ci]")

    # The overlapping run publishes meanwhile and pushes its own state.
    overlapping_run(seed, base_claims + [claim("pulse-b", "btc:b", "ambiguous")],
                    base_history + [{"id": "btc:b", "accepted_at_utc": "2026-12-03T14:00:00Z"}])

    # The old workflow's plain rebase conflicts and leaves markers in the JSON.
    conflicted = git(repo, "-c", "rebase.autoStash=true", "pull", "--rebase", "origin", "main")
    assert conflicted.returncode != 0
    assert "<<<<<<<" in (repo / CLAIMS).read_text(encoding="utf-8")
    git(repo, "rebase", "--abort")

    # The new workflow merges instead and resolves from the merge stages.
    merged = git(repo, "merge", "-m", "merge concurrent pulse state", "origin/main")
    assert merged.returncode != 0, "the two insertions must genuinely collide"
    assert run_merge_tool(repo, monkeypatch) == 0
    commit(repo, "chore(napoleon-vvs): merge concurrent pulse state [skip ci]")

    claims = json.loads((repo / CLAIMS).read_text())["claims"]
    history = json.loads((repo / HISTORY).read_text())
    assert {row["slot"] for row in claims} == {"pulse-a", "pulse-b", "pulse-c"}
    assert {row["id"] for row in history} == {"btc:a", "btc:b", "btc:c"}
    assert "<<<<<<<" not in (repo / CLAIMS).read_text()
    # No duplicate durable lock on the same (slot, story) pair.
    identities = [(row["slot"], row["event_id"]) for row in claims]
    assert len(identities) == len(set(identities))
    # The push must fast-forward origin/main.
    assert git(repo, "merge-base", "--is-ancestor", "origin/main", "HEAD").returncode == 0


def test_syncing_before_claiming_avoids_the_conflict_entirely(tmp_path, monkeypatch):
    """Adopting origin/main *before* writing the claim keeps the rebase clean.

    The claim step now starts by merging origin/main's state, so the run's claim
    commit is always a pure append on top of the newest file. (Appending to a stale
    copy and syncing afterwards still replays the stale commit and conflicts, which
    is exactly how the 2026-12-03 outage happened.)
    """
    base = [claim("pulse-a", "btc:a", "completed")]
    bare, seed = setup_remote_and_worktree(tmp_path, base, [])
    repo = dispatch_checkout(bare, tmp_path)
    overlapping_run(seed, base + [claim("pulse-b", "btc:b", "ambiguous")], [])

    # New order: fetch + structurally merge BEFORE appending the new claim.
    git(repo, "fetch", "-q", "origin", "main")
    assert run_merge_tool(repo, monkeypatch, ref="FETCH_HEAD") == 0
    commit(repo, "chore(napoleon-vvs): sync concurrent pulse state")
    claims_now = json.loads((repo / CLAIMS).read_text())["claims"]
    claims_now.append(claim("pulse-c", "btc:c", "claimed"))
    write_state(repo, claims_now, [])
    commit(repo, "chore(napoleon-vvs): claim pulse slot [skip ci]")

    rebased = git(repo, "-c", "rebase.autoStash=true", "pull", "--rebase", "origin", "main")
    assert rebased.returncode == 0, rebased.stderr
    slots = [row["slot"] for row in json.loads((repo / CLAIMS).read_text())["claims"]]
    assert slots == ["pulse-a", "pulse-b", "pulse-c"]
    assert "<<<<<<<" not in (repo / CLAIMS).read_text()


def test_merge_history_never_replaces_a_publication_with_a_skip_marker():
    published = {"id": "btc:midway", "accepted_at_utc": "2026-12-03T21:58:49Z",
                 "platforms": ["tiktok", "facebook_reels"]}
    skipped = {"id": "btc:midway", "status": "skipped_no_exact_moving_archive"}
    assert merge_tool.merge_history([published], [skipped]) == [published]
    assert merge_tool.merge_history([published], [published]) == [published]


def test_rebuilds_a_marker_corrupted_working_copy_from_the_git_ref(tmp_path, monkeypatch, capsys):
    """An aborted rebase leaves markers in the file; origin's copy is still good."""
    bare, seed = setup_remote_and_worktree(tmp_path, [claim("pulse-a", "btc:a", "completed")], [])
    repo = dispatch_checkout(bare, tmp_path)
    good = (repo / CLAIMS).read_text(encoding="utf-8")
    (repo / CLAIMS).write_text("<<<<<<< HEAD\n{ broken\n", encoding="utf-8")   # not committed

    assert run_merge_tool(repo, monkeypatch, ref="HEAD") == 0
    out = capsys.readouterr().out
    assert "PULSE STATE RECOVERED" in out
    assert json.loads((repo / CLAIMS).read_text())["claims"] == json.loads(good)["claims"]


def test_refuses_to_guess_when_no_good_copy_exists_at_all(tmp_path, monkeypatch, capsys):
    """Both the working copy and the ref are unusable: stop rather than publish blind."""
    bare, seed = setup_remote_and_worktree(tmp_path, [claim("pulse-a", "btc:a", "completed")], [])
    repo = dispatch_checkout(bare, tmp_path)
    (repo / CLAIMS).write_text("<<<<<<< HEAD\n{ broken\n", encoding="utf-8")
    commit(repo, "broken state")

    assert run_merge_tool(repo, monkeypatch, ref="HEAD") == 1
    assert "PULSE STATE UNREADABLE" in capsys.readouterr().out


def test_moving_onto_origin_before_merging_keeps_both_runs_intact(tmp_path, monkeypatch):
    """Run 47248313237 (2026-12-04 02:01) failed in the sync step.

    That step merged origin into the checkout, committed, and only then rebased —
    replaying its own commit as a diff over rows it already contained, which
    conflicted on state/napoleon_vvs_history.json and skipped the whole pulse.
    """
    base_claims = [claim("pulse-a", "btc:a", "completed")]
    base_history = [{"id": "btc:a", "accepted_at_utc": "2026-12-03T10:00:00Z"}]
    bare, seed = setup_remote_and_worktree(tmp_path, base_claims, base_history)
    repo = dispatch_checkout(bare, tmp_path)

    overlapping_run(seed, base_claims + [claim("pulse-other", "btc:other", "ambiguous")],
                    base_history + [{"id": "btc:other", "accepted_at_utc": "2026-12-04T02:00:00Z"}])

    # The fix: move onto origin's tip before creating any commit.
    first = git(repo, "-c", "rebase.autoStash=true", "pull", "--rebase", "origin", "main")
    assert first.returncode == 0, first.stderr
    git(repo, "fetch", "-q", "origin", "main")
    assert git(repo, "rev-list", "--count", "HEAD..FETCH_HEAD").stdout.strip() == "0"

    # The claim is then a pure append on top of the newest file.
    claims_now = json.loads((repo / CLAIMS).read_text())["claims"]
    claims_now.append(claim("pulse-c", "btc:c", "claimed"))
    write_state(repo, claims_now, json.loads((repo / HISTORY).read_text()))
    commit(repo, "chore(napoleon-vvs): claim pulse slot [skip ci]")
    assert git(repo, "-c", "rebase.autoStash=true", "pull", "--rebase", "origin", "main").returncode == 0

    history = json.loads((repo / HISTORY).read_text())
    claims = json.loads((repo / CLAIMS).read_text())["claims"]
    assert {row["id"] for row in history} == {"btc:a", "btc:other"}
    assert {row["slot"] for row in claims} == {"pulse-a", "pulse-other", "pulse-c"}
    assert "<<<<<<<" not in (repo / HISTORY).read_text()


def test_the_sync_step_rebases_before_it_commits():
    """Guard the ordering itself: committing first is what broke 2026-12-04."""
    workflow = (ROOT / ".github/workflows/napoleon_vvs_pulse.yml").read_text(encoding="utf-8")
    step = workflow[workflow.index("Sync the durable lock with origin before claiming"):
                    workflow.index("Durably claim this slot/story")]
    rebase_at = step.index("pull --rebase origin main")
    assert step.index("python3 pulse_state_merge.py --ref MERGE_HEAD") > rebase_at
    assert step.index("git commit -m") > rebase_at, "never commit then rebase: it replays the diff"
