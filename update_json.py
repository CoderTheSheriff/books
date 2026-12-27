#!/usr/bin/env python3
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


DEFAULT_JSON = "books.json"


def parse_utttn_line(line: str) -> Optional[Tuple[str, int, int]]:
    text = line.strip()
    if not text or text.startswith("#"):
        return None
    if "|" in text:
        text = text.split("|", 1)[0].strip()
    parts = text.split()
    if len(parts) < 4:
        return None
    board, side, _target, fullmove_str = parts[0], parts[1].lower(), parts[2], parts[3]
    if side not in ("x", "o"):
        return None
    if "/" not in board:
        return None
    try:
        fullmove = int(fullmove_str)
    except ValueError:
        return None
    stones = sum(1 for ch in board if ch in ("X", "O", "x", "o"))
    return side, stones, fullmove


def parse_depth_from_text(raw: str) -> Optional[Tuple[int, int]]:
    text = raw.strip()
    if not text:
        return None

    if "datagen" in text or "--" in text:
        try:
            tokens = shlex.split(text)
        except ValueError:
            tokens = text.split()
        min_fm: Optional[int] = None
        max_fm: Optional[int] = None
        rand_min: Optional[int] = None
        rand_max: Optional[int] = None
        for i, tok in enumerate(tokens):
            if tok == "--min-fullmove" and i + 1 < len(tokens):
                try:
                    min_fm = int(tokens[i + 1])
                except ValueError:
                    pass
            elif tok == "--max-fullmove" and i + 1 < len(tokens):
                try:
                    max_fm = int(tokens[i + 1])
                except ValueError:
                    pass
            elif tok == "--random-plies" and i + 1 < len(tokens):
                m = re.fullmatch(r"(\d+)(?:-(\d+))?", tokens[i + 1])
                if m:
                    lo = int(m.group(1))
                    hi = int(m.group(2)) if m.group(2) is not None else lo
                    rand_min, rand_max = min(lo, hi), max(lo, hi)
        if min_fm is not None or max_fm is not None:
            lo = min_fm if min_fm is not None else (max_fm if max_fm is not None else 0)
            hi = max_fm if max_fm is not None else lo
            return min(lo, hi), max(lo, hi)
        if rand_min is not None and rand_max is not None:
            return rand_min, rand_max
        return None

    m = re.fullmatch(r"(\d+)\s*(?:[-:, ]+\s*(\d+))?", text)
    if m:
        lo = int(m.group(1))
        hi = int(m.group(2)) if m.group(2) is not None else lo
        return min(lo, hi), max(lo, hi)
    return None


def prompt_for_depths(book_name: str) -> Tuple[Optional[int], Optional[int]]:
    if not sys.stdin.isatty():
        return None, None
    print(
        f"Could not auto-detect depth for '{book_name}'.\n"
        "Enter min and max depth (e.g. '6 12', '6-12', a single number, or paste the datagen command):"
    )
    first = input("> ").strip()
    parsed = parse_depth_from_text(first)
    if parsed is not None:
        if re.fullmatch(r"\d+", first):
            second = input("Enter max_depth (or press Enter to use the same value): ").strip()
            if second:
                p2 = parse_depth_from_text(second)
                if p2 is not None:
                    return min(parsed[0], p2[0]), max(parsed[0], p2[1])
        return parsed
    return None, None


def analyze_book(
    path: Path,
    depth_unit: str = "plies",
    command_override: Optional[str] = None,
    min_override: Optional[int] = None,
    max_override: Optional[int] = None,
    interactive: bool = True,
) -> Dict[str, Any]:
    total = 0
    x_count = 0
    o_count = 0
    min_d: Optional[int] = None
    max_d: Optional[int] = None

    with path.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            parsed = parse_utttn_line(line)
            if parsed is None:
                continue
            side, stones, fullmove = parsed
            total += 1
            if side == "x":
                x_count += 1
            else:
                o_count += 1
            d = fullmove if depth_unit == "fullmove" else stones
            if min_d is None or d < min_d:
                min_d = d
            if max_d is None or d > max_d:
                max_d = d

    if command_override:
        cmd_depths = parse_depth_from_text(command_override)
        if cmd_depths is not None:
            min_d, max_d = cmd_depths

    if min_override is not None:
        min_d = min_override
    if max_override is not None:
        max_d = max_override

    if (min_d is None or max_d is None) and interactive:
        p_min, p_max = prompt_for_depths(path.name)
        if min_d is None:
            min_d = p_min
        if max_d is None:
            max_d = p_max

    return {
        "book": path.name,
        "path": path.as_posix(),
        "total": total,
        "x": x_count,
        "o": o_count,
        "min_depth": min_d if min_d is not None else 0,
        "max_depth": max_d if max_d is not None else 0,
    }


def git_changed_utttn_files(repo_root: Path) -> Tuple[List[Path], List[Path]]:
    added_or_modified: List[Path] = []
    deleted: List[Path] = []
    try:
        res = subprocess.run(
            ["git", "diff-tree", "--no-commit-id", "--name-status", "-r", "HEAD"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=True,
        )
        for line in res.stdout.splitlines():
            parts = line.strip().split("\t")
            if len(parts) < 2:
                continue
            status = parts[0]
            rel_path = parts[-1]
            if not rel_path.endswith(".utttn"):
                continue
            p = repo_root / rel_path
            if status.startswith("D"):
                deleted.append(p)
            elif p.is_file():
                added_or_modified.append(p)
    except Exception:
        return [], []
    return added_or_modified, deleted


def discover_all_utttn_files(repo_root: Path) -> List[Path]:
    found: List[Path] = []
    for root, dirs, files in os.walk(repo_root):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for fname in sorted(files):
            if fname.endswith(".utttn"):
                found.append(Path(root) / fname)
    found.sort(key=lambda p: p.relative_to(repo_root).as_posix().lower())
    return found


def load_existing_json(json_path: Path) -> List[Dict[str, Any]]:
    if not json_path.is_file():
        return []
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("books"), list):
            return data["books"]
        if isinstance(data, list):
            return data
    except Exception:
        pass
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description="Update books.json from .utttn opening book files.")
    parser.add_argument("files", nargs="*", help="Specific .utttn files or folders to scan.")
    parser.add_argument("--json", dest="json_file", default=DEFAULT_JSON, help="Path to books.json.")
    parser.add_argument("--from-git", action="store_true", help="Detect added/modified/deleted .utttn files from HEAD commit.")
    parser.add_argument("--all", dest="scan_all", action="store_true", help="Scan all .utttn files in the repository.")
    parser.add_argument("--depth-unit", choices=("plies", "fullmove"), default="plies", help="Auto-detected depth unit (default: plies).")
    parser.add_argument("--command", default=None, help="Optional datagen command or depth range to override min/max depth.")
    parser.add_argument("--min-depth", type=int, default=None, help="Explicit min_depth override.")
    parser.add_argument("--max-depth", type=int, default=None, help="Explicit max_depth override.")
    parser.add_argument("--non-interactive", action="store_true", help="Never prompt stdin when depth cannot be auto-detected.")
    args = parser.parse_args()

    repo_root = Path.cwd()
    json_path = Path(args.json_file)
    existing = load_existing_json(json_path)
    by_key: Dict[str, Dict[str, Any]] = {}
    for entry in existing:
        if isinstance(entry, dict) and "book" in entry:
            key = str(entry.get("path") or entry["book"])
            by_key[key] = entry

    targets: List[Path] = []
    deleted_paths: List[Path] = []

    if args.files:
        for raw in args.files:
            p = Path(raw)
            if p.is_dir():
                targets.extend(sorted(p.rglob("*.utttn")))
            elif p.is_file():
                targets.append(p)
    elif args.from_git and not args.scan_all and json_path.is_file():
        targets, deleted_paths = git_changed_utttn_files(repo_root)
        if not targets and not deleted_paths:
            targets = discover_all_utttn_files(repo_root)
    else:
        targets = discover_all_utttn_files(repo_root)

    for dp in deleted_paths:
        rel = dp.relative_to(repo_root).as_posix() if dp.is_relative_to(repo_root) else dp.as_posix()
        by_key.pop(rel, None)
        by_key.pop(dp.name, None)

    for key in list(by_key.keys()):
        if not (repo_root / key).is_file() and not Path(key).is_file():
            by_key.pop(key, None)

    for fp in targets:
        if not fp.is_file():
            continue
        rel_path = fp.relative_to(repo_root) if fp.is_relative_to(repo_root) else fp
        entry = analyze_book(
            fp,
            depth_unit=args.depth_unit,
            command_override=args.command,
            min_override=args.min_depth,
            max_override=args.max_depth,
            interactive=not args.non_interactive,
        )
        entry["path"] = rel_path.as_posix()
        by_key[entry["path"]] = entry

    books_list = sorted(by_key.values(), key=lambda e: str(e.get("book", "")).lower())
    payload = {"books": books_list}
    json_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Updated {json_path} with {len(books_list)} book(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())