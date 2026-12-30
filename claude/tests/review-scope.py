#!/usr/bin/env python3
"""Cases for `claude/scripts/review_scope.py` and the `claude/hooks/review-scope.py` hook that calls it.

The bookmark has one failure that matters: moving past code no review saw, which then never gets reviewed. Every
other failure leaves it behind and costs a second look. So most cases here try to make it move when it must not:
an edit after the review, a partial commit, rewritten history, an origin that cannot be read. Each runs against
real repos — a bare origin and two clones standing for the two machines — sealed from this machine's git config.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile

from git_scratch import check, commit, report, seal, sh, write

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "claude", "scripts"))
HOOK = os.path.join(ROOT, "claude", "hooks", "review-scope.py")

import review_scope  # noqa: E402 — needs the sys.path line above

def bookmark(repo: str) -> str | None:
    return review_scope._resolve(repo, review_scope.REF)


def review(repo: str) -> dict:
    """What a complete review does to the record: plan at launch, mark the tree it covered."""
    found = review_scope.plan(repo)
    review_scope.mark(repo, found["base"], review_scope.worktree_tree(repo), False)
    return found


def hook(payload: dict) -> dict | None:
    done = subprocess.run([sys.executable, "-S", HOOK], input=json.dumps(payload), capture_output=True, text=True, timeout=60)
    check("the hook exits 0", done.returncode, 0)
    return json.loads(done.stdout) if done.stdout.strip() else None


def main() -> int:
    # Both hooks match calls by this name, so a workflow renamed without it would leave every review unwidened.
    with open(os.path.join(ROOT, "claude", "workflows", f"{review_scope.WORKFLOW}.js"), encoding="utf-8") as handle:
        name = re.search(r"^\s*name:\s*'([^']+)'", handle.read(), re.MULTILINE)
    check("the saved workflow's meta.name is the name the hooks match", name and name.group(1), review_scope.WORKFLOW)

    with tempfile.TemporaryDirectory(prefix="review-scope-test-") as scratch:
        seal(scratch)
        origin, a, b = (os.path.join(scratch, n) for n in ("origin.git", "a", "b"))
        subprocess.run(["git", "init", "-q", "--bare", origin], check=True)
        subprocess.run(["git", "clone", "-q", origin, a], check=True, capture_output=True)
        first = commit(a, "app.txt", "one\n")
        sh(a, "push", "-q", "-u", "origin", "main")

        check("status with no bookmark anywhere", review_scope.status(a), "review bookmark: local none · origin none (agree) · 0 commit(s) on HEAD past its upstream (no bookmark), which the next review covers")
        check("forecast with no bookmark anywhere", review_scope.forecast(a, True), "review bookmark after this push: none on either side, so nothing is published · 0 commit(s) on HEAD past its upstream (no bookmark), which the next review covers")
        found = review_scope.plan(a)
        check("with no bookmark and nothing unpushed the base is HEAD", (found["base"], found["commits"], found["problem"]), (first, [], None))
        check("and nothing is added to the scope", review_scope.scope_text(found), "")

        # With no bookmark, a commit made before the review and not yet pushed is still in its scope.
        unpushed = commit(a, "app.txt", "two\n")
        found = review_scope.plan(a)
        check("with no bookmark the base is the upstream, so an unpushed commit is in scope", (found["base"], len(found["commits"])), (first, 1))
        check("and the scope names it as unpushed work", "everything not yet pushed, with no review recorded" in review_scope.scope_text(found), True)
        check("status counts it past the upstream", review_scope.status(a).endswith("1 commit(s) on HEAD past its upstream (no bookmark), which the next review covers"), True)
        check("forecast says the push takes it out of the next review", review_scope.forecast(a, True).endswith("0 commit(s) on HEAD past its upstream (no bookmark) once this push moves it to HEAD, so the 1 commit(s) it sends are outside the next review"), True)
        sh(a, "branch", "-q", "--unset-upstream")
        check("a branch with no upstream starts from HEAD", review_scope.plan(a)["base"], unpushed)
        check("and status says unpushed commits are outside it", review_scope.status(a).endswith("no bookmark and no upstream, so the next review starts from HEAD and unpushed commits are outside it"), True)
        check("forecast counts what a branch's first push sends", "· this push sends 1 commit(s), 0 of them covered by the bookmark ·" in review_scope.forecast(a, True), True)
        sh(a, "reset", "-q", "--hard", first)
        sh(a, "branch", "-q", "--set-upstream-to=origin/main")

        # A same-size edit whose stat matches the index entry is caught only through racy-git detection, which compares
        # the entry's mtime with the index file's; pinning both to one instant makes the race happen on every run. The
        # file is backdated before it is committed, or git marks the entry racy at commit time and re-hashes it anyway.
        racy = os.path.join(scratch, "racy")
        subprocess.run(["git", "init", "-q", racy], check=True)
        app, index = os.path.join(racy, "app.txt"), os.path.join(racy, ".git", "index")
        past = (os.stat(scratch).st_mtime_ns // 10**9 - 60) * 10**9
        write(racy, "app.txt", "one\n")
        os.utime(app, ns=(past, past))
        sh(racy, "add", "-A")
        sh(racy, "commit", "-qm", "edit app.txt")
        write(racy, "app.txt", "two\n")
        os.utime(app, ns=(past, past))
        os.utime(index, ns=(past, past))
        check("a same-size edit in the index's own tick enters the reviewed tree", sh(racy, "rev-parse", f"{review_scope.worktree_tree(racy)}:app.txt"), sh(racy, "hash-object", "app.txt"))

        # A git killed mid-`add` leaves its lock, which must not reach a later snapshot. The sleeping clean filter stands
        # in for transcrypt's over many files.
        slow = os.path.join(scratch, "slow")
        subprocess.run(["git", "init", "-q", slow], check=True)
        commit(slow, "app.txt", "one\n")
        write(slow, ".gitattributes", "*.log filter=slow\n")
        write(slow, "a.log", "line\n")
        sh(slow, "config", "filter.slow.clean", "sleep 4; cat")
        try:
            outcome = review_scope.worktree_tree(slow, 1)
        except RuntimeError as error:
            outcome = str(error)
        check("a snapshot past its limit says so", outcome, "the snapshot of the working tree did not finish within 1 s")
        sh(slow, "config", "filter.slow.clean", "cat")
        write(slow, ".git/review-scope-index.lock", "")
        check("and the next one works, a lock on the old shared path included", sh(slow, "show", f"{review_scope.worktree_tree(slow)}:a.log"), "line")
        budget = re.search(r"^BUDGET = (\d+)$", open(HOOK, encoding="utf-8").read(), re.MULTILINE)
        with open(os.path.join(ROOT, "claude", "settings.json"), encoding="utf-8") as handle:
            limits = [h["timeout"] for group in json.load(handle)["hooks"]["PreToolUse"] for h in group["hooks"] if "review-scope.py" in h["command"]]
        check("the hook stops its snapshot before settings.json kills it", len(limits) == 1 and int(budget.group(1)) < limits[0], True)

        write(a, "app.txt", "two\n")
        write(a, "new.txt", "untracked\n")
        review(a)
        check("status names the waiting review nothing holds yet", "cannot advance: no commit since the review's base holds only reviewed content" in review_scope.status(a), True)
        sh(a, "add", "app.txt")
        sh(a, "commit", "-qm", "partial")
        partial = sh(a, "rev-parse", "HEAD")
        # A reviewed file held out of the commits, as a peer's file still being written is, does not keep the bookmark
        # from the reviewed commit that went in, and the record stays so the held file can follow.
        check("a commit leaving out a reviewed file advances to that commit", review_scope.advance(a), f"advanced: {review_scope.REF} -> {partial[:12]}; 1 reviewed path(s) are not in it, and the record stays for them")
        check("advancing again with nothing new refuses", review_scope.advance(a), f"not advanced: the bookmark already stands at {partial[:12]}, the newest commit holding only reviewed content")
        sh(a, "add", "new.txt")
        sh(a, "commit", "-qm", "rest")
        reviewed = sh(a, "rev-parse", "HEAD")
        check("committing the held file's reviewed content carries it on to the reviewed tree", review_scope.advance(a), f"advanced: {review_scope.REF} -> {reviewed[:12]}")
        check("and consumes the record", review_scope.advance(a), "not advanced: no completed review is recorded")
        check("status before the bookmark is pushed", review_scope.status(a), f"review bookmark: local {reviewed[:12]} · origin none (differ) · 0 follow-up commit(s) on HEAD past it, not covered by it, for the next review")
        # Its commit is not on origin yet, but the branch push about to run sends HEAD, which holds it.
        check("forecast counts the commit the branch push sends", review_scope.forecast(a, True), f"review bookmark after this push: origin moves to {reviewed[:12]} (from none) · this push sends 2 commit(s), 2 of them covered by the bookmark · 0 follow-up commit(s) on HEAD past {reviewed[:12]}, not covered by it, for the next review")
        check("a push that does not publish the bookmark leaves origin's where it is", review_scope.forecast(a, False).startswith(f"review bookmark after this push: origin stays at none: this push does not publish the local {reviewed[:12]}"), True)

        check("the bookmark is not pushed before its commit is", review_scope.push(a), "not pushed: the bookmarked commit is not on any remote branch yet")
        sh(a, "push", "-q")
        check("once the commit is on origin it is", review_scope.push(a), f"pushed: {review_scope.REF} -> {reviewed[:12]}")
        check("a second push is a no-op", review_scope.push(a), "up to date")
        check("status once both agree", review_scope.status(a), f"review bookmark: local {reviewed[:12]} · origin {reviewed[:12]} (agree) · 0 follow-up commit(s) on HEAD past it, not covered by it, for the next review")
        check("forecast once both agree", review_scope.forecast(a, True).startswith(f"review bookmark after this push: stays at {reviewed[:12]}, already on origin from an earlier push · 0 follow-up commit(s)"), True)

        write(a, "app.txt", "three\n")
        review(a)
        write(a, "app.txt", "three, edited after the review\n")
        sh(a, "commit", "-qam", "edited")
        check("an edit made after the review keeps the bookmark back", (review_scope.advance(a).startswith("not advanced"), bookmark(a)), (True, reviewed))
        check("status counts the commit the next review covers", "· 1 follow-up commit(s) on HEAD past it, not covered by it" in review_scope.status(a), True)
        sh(a, "push", "-q")

        # The other machine: it has never seen the bookmark, pushes two commits with no review, and its next review
        # must cover them along with the unreviewed commit from the first machine.
        subprocess.run(["git", "clone", "-q", origin, b], check=True, capture_output=True)
        check("a fresh clone has no local bookmark", bookmark(b), None)
        commit(b, "app.txt", "four\n")
        commit(b, "other.txt", "five\n")
        sh(b, "push", "-q")
        found = review_scope.plan(b)
        check("planning fetches origin's bookmark as the base", found["base"], reviewed)
        check("and lists every commit after it, from both machines", [line.split(" ", 1)[1] for line in found["commits"]], ["edit other.txt", "edit app.txt", "edited"])
        text = review_scope.scope_text(found)
        check("the scope names the range to diff", f"diff {reviewed[:12]}" in text and "3 commit(s)" in text, True)

        review(b)
        check("a review of a clean tree advances on the commit it sits on", review_scope.advance(b).startswith("advanced"), True)
        check("and pushes", review_scope.push(b).startswith("pushed"), True)
        sh(a, "pull", "-q")
        newer = sh(b, "rev-parse", "HEAD")
        check("status counts from origin's newer bookmark, as the next plan will", f"· 0 follow-up commit(s) on HEAD past origin's {newer[:12]}, not covered by it, for the next review" in review_scope.status(a), True)
        check("forecast takes origin's newer bookmark over the older local one", review_scope.forecast(a, True).startswith(f"review bookmark after this push: stays at origin's {newer[:12]}, already there from an earlier push, and replaces the older local {reviewed[:12]} · 0 follow-up commit(s) on HEAD past {newer[:12]}, not covered by it, for the next review"), True)
        check("and the push it forecast finds nothing to publish", (review_scope.push(a), bookmark(a)), ("up to date", newer))
        sh(a, "update-ref", review_scope.REF, reviewed)
        check("the first machine picks it up at its next plan", review_scope.plan(a)["base"], sh(b, "rev-parse", "HEAD"))
        check("an older local bookmark never overwrites origin's newer one", review_scope.push(a), "up to date")

        # History rewritten past the bookmark: the unreviewed range is unknown, so no base is offered.
        sh(a, "reset", "-q", "--hard", first)
        commit(a, "app.txt", "rewritten\n")
        found = review_scope.plan(a)
        check("a bookmark HEAD does not descend from gives no base", (found["base"], "not an ancestor of HEAD" in (found["problem"] or "")), (None, True))
        check("and the scope says so", "the user decides which base" in review_scope.scope_text(found), True)

        sh(b, "remote", "set-url", "origin", os.path.join(scratch, "gone.git"))
        found = review_scope.plan(b)
        check("an unreadable origin gives no base, since its bookmark may be newer", (found["base"], "could not be read" in (found["problem"] or "")), (None, True))
        check("an unreadable origin leaves the forecast unknown", review_scope.forecast(b, True).startswith("review bookmark after this push: unknown, since origin could not be read"), True)

        # The hook, fed the payload PreToolUse delivers.
        sh(b, "remote", "set-url", "origin", origin)
        sh(b, "fetch", "-q")
        sh(b, "reset", "-q", "--hard", "origin/main")
        published = bookmark(b)
        sh(b, "checkout", "-q", "-b", "side", first)
        side = commit(b, "side.txt", "unrelated\n")
        sh(b, "push", "-q", "origin", "side")
        sh(b, "checkout", "-q", "main")
        sh(b, "update-ref", review_scope.REF, side)
        check("a local bookmark unrelated to origin's is never pushed over it", review_scope.push(b), f"not pushed: origin's bookmark {published[:12]} is not an ancestor of the local one, and origin's branch main still holds it")
        check("and the forecast says so before the push", review_scope.forecast(b, True).startswith(f"review bookmark after this push: origin stays at {published[:12]}: origin's bookmark {published[:12]} is not an ancestor of the local one, and origin's branch main still holds it"), True)
        sh(b, "checkout", "-q", "-b", "unpushed", first)
        unpushed = commit(b, "unpushed.txt", "never pushed\n")
        sh(b, "checkout", "-q", "main")
        sh(b, "update-ref", review_scope.REF, unpushed)
        check("a bookmark on a commit the push does not send is forecast to stay unpublished", f"origin stays at {published[:12]}: the bookmarked commit {unpushed[:12]} is on no branch this push sends" in review_scope.forecast(b, True), True)
        sh(b, "update-ref", review_scope.REF, published)
        commit(b, "late.txt", "unreviewed\n")
        payload = {"tool_name": "Workflow", "cwd": scratch, "tool_input": {"name": "review-auto", "args": {"scope": "the uncommitted diff", "lenses": [], "repo": b}}}
        out = hook(payload)
        updated = (out or {}).get("hookSpecificOutput", {}).get("updatedInput", {})
        args = updated.get("args", {})
        check("the hook keeps the rest of the call", (updated.get("name"), args.get("lenses")), ("review-auto", []))
        check("and appends the unreviewed commit to the scope", args.get("scope", "").startswith("the uncommitted diff\n\nAlso in scope") and "edit late.txt" in args.get("scope", ""), True)
        check("and passes the base and the tree at launch", (args.get("review_bookmark") or {}).get("tree"), review_scope.worktree_tree(b))
        check("and the scope as called, before the commits were appended", (args.get("review_bookmark") or {}).get("called"), "the uncommitted diff")
        check("and tells the model", "1 commit(s) since the last review" in out["hookSpecificOutput"].get("additionalContext", ""), True)
        check("its own rewrite sent back passes through unchanged, as auto mode needs", hook({**payload, "tool_input": updated}), None)
        stringified = hook({**payload, "tool_input": {**updated, "args": json.dumps(args)}})
        check("its own rewrite sent back with args as a JSON string comes back as the same object", (stringified or {}).get("hookSpecificOutput", {}).get("updatedInput", {}).get("args"), args)
        moved = hook({**payload, "tool_input": {**updated, "args": {**args, "review_bookmark": {**args["review_bookmark"], "tree": "stale"}}}})
        resent = moved["hookSpecificOutput"]["updatedInput"]["args"]
        check("a resend whose tree has moved keeps one copy of the commits and takes the new tree", (resent["scope"], resent["review_bookmark"]["tree"]), (args["scope"], review_scope.worktree_tree(b)))

        os.environ["CLAUDE_PROJECT_DIR"] = b
        out = hook({**payload, "tool_input": {"name": "review-auto", "args": json.dumps({"scope": "s", "lenses": [], "review_bookmark": {"base": "forged"}})}})
        args = out["hookSpecificOutput"]["updatedInput"]["args"]
        check("args sent as a JSON string are read, and the project directory stands in for a missing repo", os.path.realpath(args["review_bookmark"]["repo"]), os.path.realpath(b))
        check("a review_bookmark the caller wrote is replaced", args["review_bookmark"]["base"] != "forged", True)

        os.environ["CLAUDE_PROJECT_DIR"] = a
        out = hook({**payload, "tool_input": {"name": "review-auto", "args": {"scope": "s", "lenses": []}}})
        check("with no trustworthy base the hook passes no bookmark", "review_bookmark" in out["hookSpecificOutput"]["updatedInput"]["args"], False)
        check("and asks for one", "ask which base" in out["hookSpecificOutput"]["additionalContext"], True)

        check("another workflow passes through", hook({**payload, "tool_input": {"name": "other", "args": {"scope": "s"}}}), None)
        check("an inline script passes through", hook({**payload, "tool_input": {"script": "export const meta = {}"}}), None)
        os.environ["CLAUDE_PROJECT_DIR"] = scratch
        check("a directory outside git passes through", hook({**payload, "tool_input": {"name": "review-auto", "args": {"scope": "s", "lenses": []}}}), None)
        broken = os.path.join(scratch, "broken")
        subprocess.run(["git", "init", "-q", broken], check=True)
        commit(broken, "f.txt", "x\n")
        sh(broken, "update-ref", review_scope.REF, review_scope._resolve(broken, "HEAD"))
        with open(os.path.join(sh(broken, "rev-parse", "--absolute-git-dir"), "index"), "w", encoding="utf-8") as handle:
            handle.write("not an index")
        out = hook({**payload, "tool_input": {"name": "review-auto", "args": {"scope": "s", "lenses": [], "repo": broken, "review_bookmark": {"base": "forged"}}}})
        context = (out or {}).get("hookSpecificOutput", {})
        check("a hook that fails says so", "review-scope hook failed" in context.get("additionalContext", ""), True)
        check("and strips a bookmark the caller wrote, so the review cannot be recorded", "review_bookmark" in context.get("updatedInput", {}).get("args", {"review_bookmark": 1}), False)
        check("garbage on stdin exits quietly", subprocess.run([sys.executable, "-S", HOOK], input="not json", capture_output=True, text=True, timeout=30).stdout, "")

        # A rebased fork: its branch is force-pushed past origin's bookmark, and the local bookmark is reset onto the
        # rewritten history. Origin's is replaced only once no branch there can still hold it.
        f_origin, f, g = (os.path.join(scratch, n) for n in ("f-origin.git", "f", "g"))
        subprocess.run(["git", "init", "-q", "--bare", f_origin], check=True)
        subprocess.run(["git", "clone", "-q", f_origin, f], check=True, capture_output=True)
        base = commit(f, "app.txt", "one\n")
        old = commit(f, "fork.txt", "patch\n")
        sh(f, "push", "-q", "-u", "origin", "main")
        sh(f, "update-ref", review_scope.REF, old)
        review_scope.push(f)
        subprocess.run(["git", "clone", "-q", f_origin, g], check=True, capture_output=True)
        sh(f, "push", "-q", "origin", "main:keep")
        sh(f, "reset", "-q", "--hard", base)
        rebased = commit(f, "fork.txt", "patch, rebased\n")
        sh(f, "push", "-q", "--force", "origin", "main")
        sh(f, "update-ref", review_scope.REF, rebased)
        check("a rebased bookmark is not pushed while an origin branch holds the old one", review_scope.push(f), f"not pushed: origin's bookmark {old[:12]} is not an ancestor of the local one, and origin's branch keep still holds it")
        check("nor forecast to be", f"origin stays at {old[:12]}: origin's bookmark {old[:12]} is not an ancestor of the local one, and origin's branch keep still holds it" in review_scope.forecast(f, True), True)
        sh(f, "push", "-q", "origin", ":keep")
        sh(g, "checkout", "-q", "-b", "other")
        unseen = commit(g, "other.txt", "built on the old history\n")
        sh(g, "push", "-q", "origin", "other")
        check("nor while origin has a branch tip this clone has not fetched", review_scope.push(f), f"not pushed: origin's bookmark {old[:12]} is not an ancestor of the local one, and origin's branch other is at {unseen[:12]}, which this clone has not fetched")
        sh(f, "push", "-q", "origin", ":other")
        check("the forecast before that push names the replacement", review_scope.forecast(f, True).startswith(f"review bookmark after this push: origin moves to {rebased[:12]} (from {old[:12]})"), True)
        check("once no origin branch holds the old bookmark, the rebased one replaces it", review_scope.push(f), f"pushed: {review_scope.REF} -> {rebased[:12]}")
        check("and origin now names it", review_scope._origin_bookmark(f), (rebased, None))
        # The order upstream-sync documents: the forecast runs before the force push, while the branch it rewrites
        # still holds origin's bookmark.
        sh(f, "reset", "-q", "--hard", base)
        again = commit(f, "fork.txt", "patch, rebased again\n")
        sh(f, "update-ref", review_scope.REF, again)
        check("a forecast before the force push counts the rewritten branch as dropping origin's bookmark", review_scope.forecast(f, True).startswith(f"review bookmark after this push: origin moves to {again[:12]} (from {rebased[:12]})"), True)
        sh(f, "push", "-q", "--force-with-lease=main:origin/main", "origin", "main")
        check("and the push after it does what the forecast said", review_scope.push(f), f"pushed: {review_scope.REF} -> {again[:12]}")
        # Origin's bookmark deleted by hand after this clone fetched it: the fetched copy must not stand in for it.
        sh(f_origin, "update-ref", "-d", review_scope.REF)
        check("a bookmark deleted on origin is forecast to be published again", review_scope.forecast(f, True).startswith(f"review bookmark after this push: origin moves to {again[:12]} (from none)"), True)
        check("and the push publishes it, where a stale fetched copy would read as up to date", review_scope.push(f), f"pushed: {review_scope.REF} -> {again[:12]}")

        # The polish record /wrap-up reads to skip its own clean-up passes. Skipping on a record that does not cover
        # the change set leaves code nobody cleaned, so most cases try to make `polished_since` answer when it must not.
        p_origin, p = os.path.join(scratch, "p-origin.git"), os.path.join(scratch, "p")
        subprocess.run(["git", "init", "-q", "--bare", p_origin], check=True)
        subprocess.run(["git", "clone", "-q", p_origin, p], check=True, capture_output=True)
        commit(p, "app.py", "one\n")
        sh(p, "push", "-q", "-u", "origin", "main")
        write(p, "app.py", "two\n")
        found = review_scope.plan(p)
        review_scope.mark(p, found["base"], None, False)
        check("an unpolished record skips nothing", review_scope.polished_since(p), None)
        tree = review_scope.worktree_tree(p)
        review_scope.mark(p, found["base"], None, True)
        check("a polished record over the tree as it stands reports nothing changed since", review_scope.polished_since(p), {"tree": tree, "changed": []})
        write(p, "memo.md", "written after the polish\n")
        check("a file written after the polish is named, untracked or not", review_scope.polished_since(p)["changed"], ["memo.md"])
        os.remove(os.path.join(p, "memo.md"))
        os.chmod(os.path.join(p, "app.py"), 0o755)
        check("a mode change with the content intact is left out", review_scope.polished_since(p)["changed"], [])
        os.chmod(os.path.join(p, "app.py"), 0o644)
        os.remove(os.path.join(p, "app.py"))
        check("a deletion since the polish is left out", review_scope.polished_since(p)["changed"], [])
        write(p, "app.py", "two\n")
        sh(p, "commit", "-qam", "polished")
        check("committing the polished tree keeps it covered", review_scope.polished_since(p)["changed"], [])

        # A review launched with no bookmark on a branch with no upstream scopes from HEAD, so an unpushed commit before
        # its base was never in it.
        commit(p, "early.py", "unreviewed\n")
        sh(p, "branch", "-q", "--unset-upstream")
        found = review_scope.plan(p)
        review_scope.mark(p, found["base"], None, True)
        check("an unpushed commit the review never covered skips nothing", review_scope.polished_since(p), None)
        sh(p, "update-ref", review_scope.REF, sh(p, "rev-parse", "HEAD"))
        check("but one the bookmark holds was reviewed earlier", review_scope.polished_since(p), {"tree": review_scope.worktree_tree(p), "changed": []})

        before = review_scope.worktree_tree(p)
        write(p, "app.py", "polished badly\n")
        write(p, "helper.py", "created by the polish\n")
        write(p, "early.py", "kept\n")
        check("revert names what it did", review_scope.revert(p, before, ["app.py", "helper.py"]), f"reverted to {before}: 1 restored, 1 deleted")
        with open(os.path.join(p, "app.py"), encoding="utf-8") as handle:
            check("a reverted file holds the snapshot's content", handle.read(), "two\n")
        check("a file the snapshot did not hold is removed", os.path.exists(os.path.join(p, "helper.py")), False)
        with open(os.path.join(p, "early.py"), encoding="utf-8") as handle:
            check("a path not named is left alone", handle.read(), "kept\n")

        # Agents name a file absolutely as often as not, and the snapshot never holds an ignored one.
        write(p, ".gitignore", ".env\n")
        write(p, ".env", "secret\n")
        before = review_scope.worktree_tree(p)
        write(p, "app.py", "polished badly\n")
        outside = os.path.join(scratch, "outside.py")
        write(scratch, "outside.py", "not the repo's\n")
        got = review_scope.revert(p, before, [os.path.join(p, "app.py"), ".env", outside])
        check("an absolute path is restored, and an ignored or outside one left alone", got, f"reverted to {before}: 1 restored, 0 deleted; left alone: .env (ignored, so the snapshot never held it), {outside} (outside the repo)")
        with open(os.path.join(p, "app.py"), encoding="utf-8") as handle:
            check("an absolutely named file holds the snapshot's content", handle.read(), "two\n")
        check("the ignored file and the outside one survive", [os.path.exists(os.path.join(p, ".env")), os.path.exists(outside)], [True, True])

        # The reviewed tree is committed as reviewed, and everything changed after the review follows it: /wrap-up's
        # answers, /reflect's memory, a closed memo. A file in both sets keeps its reviewed content in the first commit.
        r = os.path.join(scratch, "r")
        subprocess.run(["git", "init", "-q", r], check=True)
        commit(r, "app.txt", "base\n")
        write(r, "app.txt", "reviewed\n")
        write(r, "feature.txt", "reviewed new file\n")
        found = review(r)
        reviewed_tree = review_scope.worktree_tree(r)
        write(r, "app.txt", "reviewed, then edited by a later step\n")
        write(r, "memory.md", "written by /reflect\n")
        got = review_scope.layout(r)
        check("layout splits the change set at the reviewed tree", (got["applies"], got["reviewed"], got["after"]),
              (True, [("M", "app.txt"), ("A", "feature.txt")], [("M", "app.txt"), ("A", "memory.md")]))
        check("layout names the reviewed tree", "reviewed tree: " + reviewed_tree[:12] in review_scope.layout_text(got), True)
        check("staging the reviewed paths takes their reviewed content", review_scope.stage_reviewed(r, ["app.txt", "feature.txt"]), f"staged from reviewed tree {reviewed_tree[:12]}: 2 staged, 0 removed")
        sh(r, "commit", "-qm", "reviewed")
        reviewed_commit = sh(r, "rev-parse", "HEAD")
        check("the reviewed commit holds exactly the reviewed tree", sh(r, "rev-parse", "HEAD^{tree}"), reviewed_tree)
        with open(os.path.join(r, "app.txt"), encoding="utf-8") as handle:
            check("and the later edit is still on disk for its follow-up", handle.read(), "reviewed, then edited by a later step\n")
        sh(r, "add", "app.txt", "memory.md")
        sh(r, "commit", "-qm", "follow-up")
        check("status names the reviewed commit a waiting review would advance to", f"a recorded review ending at {reviewed_commit[:12]} awaits `advance`" in review_scope.status(r), True)
        check("and so does the forecast", f"a recorded review ending at {reviewed_commit[:12]} awaits `advance`" in review_scope.forecast(r, True), True)
        check("advance moves to the reviewed commit, past which the follow-up waits", review_scope.advance(r), f"advanced: {review_scope.REF} -> {reviewed_commit[:12]}, with 1 follow-up commit(s) after it for the next review")
        check("layout has nothing to split once the record is consumed", review_scope.layout(r), {"applies": False, "why": "no completed review is recorded"})

        # A commit pulled in after the review, as /wrap-up's remote sync does: its diff from HEAD to the reviewed tree
        # would undo that commit, so layout offers no split rather than one whose reviewed commit reverts it.
        write(r, "app.txt", "reviewed again\n")
        review(r)
        sh(r, "stash", "push", "-q")
        commit(r, "other.txt", "the other machine's work\n")
        sh(r, "stash", "pop", "-q")
        got = review_scope.layout(r)
        check("layout refuses once HEAD has moved since the review", (got["applies"], got["why"].startswith("HEAD has moved since the review was recorded")), (False, True))
        sh(r, "add", "-A")
        sh(r, "commit", "-qm", "committed as usual")

        # A deletion the review covered is staged as one.
        write(r, "gone.txt", "doomed\n")
        sh(r, "add", "gone.txt")
        sh(r, "commit", "-qm", "add gone")
        os.remove(os.path.join(r, "gone.txt"))
        review(r)
        check("a path the reviewed tree lacks is removed from the index", review_scope.stage_reviewed(r, ["gone.txt"]).endswith("0 staged, 1 removed"), True)
        sh(r, "commit", "-qm", "delete gone")
        check("and committing it reaches the reviewed tree", review_scope.advance(r).startswith("advanced"), True)

        # A confidentiality fix is committed with the reviewed content, so the reviewed tree is never committed and the
        # bookmark stays back rather than vouching for the redaction.
        write(r, "app.txt", "carries a secret\n")
        review(r)
        write(r, "app.txt", "redacted\n")
        sh(r, "add", "app.txt")
        sh(r, "commit", "-qm", "reviewed, redacted")
        check("a reviewed commit carrying a later fix does not advance", review_scope.advance(r).startswith("not advanced: no commit since the review's base holds only reviewed content"), True)

        # A peer's file is in the reviewed tree but held out of the reviewed commit, and a follow-up comes after it:
        # the bookmark moves to the reviewed commit and stays behind the follow-up, which every later commit's diff
        # from the base carries, so the record can carry it no further and is dropped.
        h = os.path.join(scratch, "h")
        subprocess.run(["git", "init", "-q", h], check=True)
        commit(h, "app.txt", "base\n")
        write(h, "app.txt", "reviewed\n")
        write(h, "peer.txt", "a peer is still writing this\n")
        review(h)
        write(h, "notes.md", "written after the review\n")
        check("layout puts the peer's file among the reviewed paths", review_scope.layout(h)["reviewed"], [("M", "app.txt"), ("A", "peer.txt")])
        review_scope.stage_reviewed(h, ["app.txt"])
        sh(h, "commit", "-qm", "reviewed, peer file held")
        held_commit = sh(h, "rev-parse", "HEAD")
        sh(h, "add", "notes.md")
        sh(h, "commit", "-qm", "follow-up")
        check("the reviewed commit is the target, with the follow-up after it", review_scope.advance(h), f"advanced: {review_scope.REF} -> {held_commit[:12]}, with 1 follow-up commit(s) after it for the next review; 1 reviewed path(s) are not in it, and go to the next review, since a commit after it holds content the review did not see")
        check("the record is dropped once a follow-up sits after the reviewed commit", review_scope.advance(h), "not advanced: no completed review is recorded")
        # Held again with nothing after the reviewed commit, the record stays; the peer then commits the file with
        # content the review did not see, which spends it.
        write(h, "app.txt", "reviewed again\n")
        review(h)
        review_scope.stage_reviewed(h, ["app.txt"])
        sh(h, "commit", "-qm", "reviewed again, peer file held")
        again = sh(h, "rev-parse", "HEAD")
        check("with nothing after it the record stays for the held file", review_scope.advance(h), f"advanced: {review_scope.REF} -> {again[:12]}; 1 reviewed path(s) are not in it, and the record stays for them")
        write(h, "peer.txt", "finished by the peer\n")
        sh(h, "add", "peer.txt")
        sh(h, "commit", "-qm", "peer file, finished")
        check("status leaves out a record a later commit has spent", "recorded review" in review_scope.status(h), False)
        check("advance drops the spent record", review_scope.advance(h), f"not advanced: the bookmark already stands at {again[:12]}, and a commit after it holds content the review did not see; the record is dropped, and the reviewed path(s) left out of the bookmarked commit go to the next review")
        check("and it stays dropped", review_scope.advance(h), "not advanced: no completed review is recorded")

        # An index file changed by a commit in the reviewed range, then held back: the bookmark moves when the reviewed
        # tree only adds lines to it, and stays when the reviewed tree rewrote a line, which may be a fix left out.
        for name, reviewed_index, moves in (("i", "one\ntwo\nthree\n", True), ("j", "one\nfixed\n", False)):
            i = os.path.join(scratch, name)
            subprocess.run(["git", "init", "-q", i], check=True)
            commit(i, "index.txt", "one\n")
            start = sh(i, "rev-parse", "HEAD")
            commit(i, "index.txt", "one\ntwo\n")
            write(i, "index.txt", reviewed_index)
            write(i, "app.txt", "reviewed\n")
            review_scope.mark(i, start, None, False)
            review_scope.stage_reviewed(i, ["app.txt"])
            sh(i, "commit", "-qm", "reviewed, index held")
            reviewed = sh(i, "rev-parse", "HEAD")
            write(i, "index.txt", "one\ntwo\nanother\n")
            sh(i, "add", "index.txt")
            sh(i, "commit", "-qm", "index, not as reviewed")
            wanted = f"advanced: {review_scope.REF} -> {reviewed[:12]}, with 1 follow-up" if moves else "not advanced: no commit since the review's base holds only reviewed content"
            check(f"a held file an earlier commit in the range changed, with the reviewed tree {'adding to' if moves else 'rewriting'} it", review_scope.advance(i).startswith(wanted), True)

        # The pack a review round reads holds the untracked file as well as the edit, and an old pack is cleared.
        base = sh(r, "rev-parse", "HEAD")
        write(r, "app.txt", "edited for the pack\n")
        write(r, "fresh.txt", "untracked for the pack\n")
        stale = os.path.join(r, ".git", review_scope.PACK_DIR, "stale.diff")
        os.makedirs(os.path.dirname(stale), exist_ok=True)
        write(r, os.path.relpath(stale, r), "old\n")
        old = os.stat(stale).st_mtime - review_scope.PACK_MAX_AGE - 60
        os.utime(stale, (old, old))
        path, changed = review_scope.pack(r, base, None)
        check("the pack counts the lines the diff changes", changed, 3)
        with open(path, encoding="utf-8") as handle:
            body = handle.read()
        check("the pack holds the edit and the untracked file", ("+edited for the pack" in body, "+untracked for the pack" in body), (True, True))
        check("the pack lives under the git dir, where nothing tracks it", sh(r, "status", "--short", "--untracked-files=all").count("review-pack"), 0)
        check("a day-old pack is removed", os.path.exists(stale), False)

    return report("review-scope tests")


if __name__ == "__main__":
    sys.exit(main())
