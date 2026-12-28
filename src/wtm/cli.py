"""wtm entry point: launches the TUI, or handles the `add`/`remove`/`list` registry and `new` worktree subcommands."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import git
from .config import Config, Repo


def cmd_list(config: Config) -> int:
    repos = sorted(config.repos, key=lambda r: r.name.lower())
    if not repos:
        print(f"No repos registered. Add one with: wtm add <name> <path> [--agent AGENT]\n({config.path})")
        return 0
    for r in repos:
        bits = [f"{r.name:<20} {r.path}"]
        if r.agent:
            bits.append(f"agent={r.agent}")
        if r.command:
            bits.append(f"command={r.command!r}")
        if r.editor:
            bits.append(f"editor={r.editor!r}")
        print("  ".join(bits))
    return 0


def cmd_add(config: Config, args: argparse.Namespace) -> int:
    path = Path(args.path).expanduser().resolve()
    if not git.is_repo(path):
        print(f"wtm: {path} is not a git repository", file=sys.stderr)
        return 1
    existing = config.get(args.name)
    repo = Repo(
        name=args.name,
        path=path,
        agent=args.agent or (existing.agent if existing else ""),
        command=args.command or (existing.command if existing else ""),
        editor=args.editor or (existing.editor if existing else ""),
        worktree_root=args.worktree_root or (existing.worktree_root if existing else ""),
        extra=existing.extra if existing else {},
    )
    config.upsert(repo)
    config.save()
    print(f"Registered '{repo.name}' -> {repo.path}" + (f" (agent={repo.agent})" if repo.agent else ""))
    return 0


def cmd_remove(config: Config, args: argparse.Namespace) -> int:
    if not config.remove(args.name):
        print(f"wtm: no repo named '{args.name}'", file=sys.stderr)
        return 1
    config.save()
    print(f"Removed '{args.name}'")
    return 0


def resolve_repo(config: Config, wanted: str, cwd: Path) -> Repo:
    """The repo named ``wanted``, else the repo at the path ``wanted``, else the repo holding ``cwd``.

    A path resolves to its main checkout, so a worktree's path finds its repo. A repo missing from the
    registry gets the default settings, which puts its worktrees in ``<path>-wt``.
    """
    if wanted:
        named = config.get(wanted)
        if named is not None:
            return named
        start = Path(wanted).expanduser().resolve()
        if not git.is_repo(start):
            raise git.GitError(f"no repo named '{wanted}' and no git repository at {start}")
    else:
        start = cwd
        if not git.is_repo(start):
            raise git.GitError(f"{start} is not inside a git repository. Pass --repo NAME_OR_PATH")
    top = git.toplevel(start).resolve()
    registered = next((r for r in config.repos if r.path.expanduser().resolve() == top), None)
    return registered or Repo(name=top.name, path=top)


def cmd_new(config: Config, args: argparse.Namespace) -> int:
    """Create a worktree like the picker's ``n`` key and print only its path.

    For a branch that already has a worktree, prints that worktree's path and changes nothing. With
    ``--detach`` the name is only the folder's, and the worktree has a detached HEAD at ``--base``.
    """
    try:
        repo = resolve_repo(config, args.repo, Path.cwd())
        if args.detach:
            dest = git.default_worktree_dir(repo.resolved_worktree_root, args.branch)
            known = any(wt.path.resolve() == dest.resolve() for wt in git.list_worktrees(repo.path, with_status=False))
            if not known:
                git.add_detached_worktree(repo.path, dest, args.base)
            print(dest)
            return 0
        existing = next(
            (wt for wt in git.list_worktrees(repo.path, with_status=False) if wt.branch == args.branch), None
        )
        if existing is not None:
            print(existing.path)
            return 0
        dest = git.default_worktree_dir(repo.resolved_worktree_root, args.branch)
        git.add_worktree(repo.path, dest, args.branch, args.base)
    except git.GitError as e:
        print(f"wtm: {e}", file=sys.stderr)
        return 1
    print(dest)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="wtm", description="Manage git worktrees across repos.")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("list", help="List registered repos")

    p_add = sub.add_parser("add", help="Register a repo")
    p_add.add_argument("name", help="Short name to select it by in the TUI")
    p_add.add_argument("path", help="Path to the repo's main checkout")
    p_add.add_argument("--agent", default="", help="kiro-cli agent profile to launch with (--agent NAME)")
    p_add.add_argument("--command", default="", help="Override the launch command (default: kiro-cli chat)")
    p_add.add_argument("--editor", default="", help="Editor to open worktrees with (default: $VISUAL, $EDITOR, vi)")
    p_add.add_argument("--worktree-root", default="", help="Where new worktrees are created (default: <path>-wt)")

    p_remove = sub.add_parser("remove", help="Unregister a repo")
    p_remove.add_argument("name")

    p_new = sub.add_parser("new", help="Create a worktree for a branch and print its path")
    p_new.add_argument("branch", help="Branch to check out, track from origin, or create")
    p_new.add_argument("--repo", default="", help="Registered repo name or path (default: the current repo)")
    p_new.add_argument("--base", default="", help="Start point for a new branch (default: HEAD of the main worktree)")
    p_new.add_argument("--detach", action="store_true", help="No branch: name the folder, and detach HEAD at --base")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config = Config.load()

    if args.cmd == "list":
        return cmd_list(config)
    if args.cmd == "add":
        return cmd_add(config, args)
    if args.cmd == "remove":
        return cmd_remove(config, args)
    if args.cmd == "new":
        return cmd_new(config, args)

    from .app import WtmApp

    WtmApp(config).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
