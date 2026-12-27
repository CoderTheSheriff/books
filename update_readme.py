#!/usr/bin/env python3
import argparse
import json
from pathlib import Path
from typing import Any, Dict


START_MARKER = "<!-- BOOKS_TABLE_START -->"
END_MARKER = "<!-- BOOKS_TABLE_END -->"


def load_books(json_path: Path) -> Dict[str, Dict[str, Any]]:
    if not json_path.is_file():
        return {}
    data = json.loads(json_path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        if isinstance(data.get("books"), list):
            return {
                str(e["book"]): e
                for e in data["books"]
                if isinstance(e, dict) and "book" in e
            }
        return {str(k): v for k, v in data.items() if isinstance(v, dict)}
    return {}


def render_table(books: Dict[str, Dict[str, Any]]) -> str:
    lines = [
        "| book | total | x | o | min_depth | max_depth |",
        "| :--- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for book_name in sorted(books.keys(), key=str.lower):
        entry = books[book_name]
        total = int(entry.get("total", 0))
        x_cnt = int(entry.get("x", 0))
        o_cnt = int(entry.get("o", 0))
        min_d = int(entry.get("min_depth", 0))
        max_d = int(entry.get("max_depth", 0))
        lines.append(f"| {book_name} | {total} | {x_cnt} | {o_cnt} | {min_d} | {max_d} |")
    return "\n".join(lines)


def update_readme(readme_path: Path, table_md: str) -> None:
    block = f"{START_MARKER}\n{table_md}\n{END_MARKER}\n"
    if not readme_path.is_file():
        readme_path.write_text(block, encoding="utf-8")
        return

    content = readme_path.read_text(encoding="utf-8")
    start_idx = content.find(START_MARKER)
    end_idx = content.find(END_MARKER)

    if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
        end_pos = end_idx + len(END_MARKER)
        if end_pos < len(content) and content[end_pos] == "\n":
            end_pos += 1
        updated = content[:start_idx] + block + content[end_pos:]
    else:
        trimmed = content.rstrip()
        if trimmed:
            updated = trimmed + "\n\n" + block
        else:
            updated = block

    readme_path.write_text(updated, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Update README.md book table from books.json.")
    parser.add_argument("--json", dest="json_file", default="books.json", help="Path to books.json.")
    parser.add_argument("--readme", dest="readme_file", default="README.md", help="Path to README.md.")
    args = parser.parse_args()

    books = load_books(Path(args.json_file))
    table_md = render_table(books)
    update_readme(Path(args.readme_file), table_md)
    print(f"Updated {args.readme_file} with {len(books)} book(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())