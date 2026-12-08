"""Sync the .env files with their .env.example without touching your values: `make env`.

Pairs handled: .env, discord/.env and frontend/.env (each against its own .env.example).

- Missing .env: created from the example.
- Existing .env: keys missing from the example are appended at the end with their comment
  block; existing lines and values are never edited.
- Keys that exist only as comments in the example (`# KEY=value`) are optional: never added,
  never extra.
- Extra keys (in .env, not in the example) are listed by name. In the root file, an extra that
  is a real `Settings` field or a docker-compose variable is "known" (add it to the example,
  never offered for removal); anything else is offered for removal one key at a time
  (default keep, timestamped `.bak-<UTC>` backup first).
- A key declared twice is reported, never fixed (the later declaration wins in most loaders).
- `--generate-secrets` fills newly added local secrets (SECRET_KEY, JWT_SECRET, workload
  secrets) with random values. Third-party credentials are never generated. Keys that must
  match across files get the same value.
- `--tidy` rewrites each file into the exact layout of its example (section headers, comments,
  key order). Values, quotes and inline comments are kept byte for byte; duplicates collapse to
  the last declaration; known settings missing from the example and unrecognised keys go to
  titled blocks at the end; your own comment lines go to a notes block. A timestamped backup
  is always written first and a second run changes nothing. A file with lines that are neither
  assignments, comments nor part of a quoted value is refused (line numbers are printed).

The full plan is printed first, then one confirmation is asked (default No). Values are never
printed; the tidy diff shows key names with values masked as `***`.

  make env                                  # plan, per-key questions, confirmation
  make env ARGS="--dry-run"                 # plan only
  make env ARGS="--yes --generate-secrets"  # no questions (also what to use without a keyboard)
  make env ARGS="--only discord"            # one pair: root | discord | frontend
  make env ARGS="--tidy --dry-run"          # preview the layout rewrite

Standard library only; never imports the application.
"""

from __future__ import annotations

import argparse
import ast
import difflib
import os
import re
import secrets
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SETTINGS_PATH = Path("app/config/settings.py")
PAIR_DIRECTORIES = {"root": "", "discord": "discord", "frontend": "frontend"}

ASSIGNMENT = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")
COMMENTED_ASSIGNMENT = re.compile(r"^\s*#\s*([A-Z][A-Z0-9_]*)=")
SECTION_BANNER = re.compile(r"^\s*#\s*[-=─]{2,}")
INLINE_COMMENT = re.compile(r"\s+#.*$")
COMPOSE_VARIABLE = re.compile(r"\$\{([A-Z][A-Z0-9_]*)")
PLACEHOLDER_VALUE = re.compile(
    r"change[_-]?(?:me|this)|replace[_-]?with|your[_-]|_here\b|placeholder|<[^>]*>", re.I
)
CREDENTIAL_NAME = re.compile(r"(?:KEY|SECRET|TOKEN|PASSWORD)$")

# Local secrets that must be long and random. Mirrors the `Field(min_length=32)` strings in
# app/config/settings.py (a unit test keeps the two in step) plus the bot's copy of the
# workload secret.
LOCAL_SECRET_KEYS = frozenset(
    {"SECRET_KEY", "JWT_SECRET", "DISCORD_WORKLOAD_JWT_SECRET", "CORE_RAG_WORKLOAD_JWT_SECRET"}
)
# Core verifies what the bot signs, so these names (across both files) must hold one value.
SHARED_SECRET_GROUPS = (frozenset({"DISCORD_WORKLOAD_JWT_SECRET", "CORE_RAG_WORKLOAD_JWT_SECRET"}),)
SECRET_BYTES = 48
BOM = "\ufeff"


@dataclass(frozen=True)
class Pair:
    label: str
    env: Path
    example: Path
    is_root: bool


@dataclass
class Example:
    lines: dict[str, str] = field(default_factory=dict)  # key -> its KEY=value line
    comments: dict[str, list[str]] = field(default_factory=dict)  # key -> comment block right above
    optional: set[str] = field(default_factory=set)  # keys that exist only as comments


@dataclass
class Plan:
    pair: Pair
    example: Example
    example_text: str
    env_text: str | None  # None: the file does not exist yet
    missing: list[str] = field(default_factory=list)
    known_extras: list[str] = field(default_factory=list)
    removable: list[str] = field(default_factory=list)
    duplicates: list[str] = field(default_factory=list)
    needs_value: list[str] = field(default_factory=list)
    generatable: list[str] = field(default_factory=list)
    removals: set[str] = field(default_factory=set)
    generate: bool = False
    tidy: bool = False
    stray: list[int] = field(default_factory=list)  # line numbers tidy cannot classify

    @property
    def creates(self) -> bool:
        return self.env_text is None

    @property
    def refused(self) -> bool:
        """Tidy will not touch a file that has lines it cannot classify."""
        return self.tidy and bool(self.stray)

    @property
    def changes(self) -> bool:
        if self.refused:
            return False
        if self.tidy and self.env_text is not None:
            return tidy_layout(self) != self.env_text
        return self.creates or bool(self.missing) or bool(self.removals)


# ---- parsing ---------------------------------------------------------------


def split_lines(text: str) -> list[str]:
    return [line for line in re.split(r"(?<=\n)", text) if line]


def _content(line: str) -> str:
    return line.rstrip("\r\n").lstrip("﻿")


def _eol(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _clean_value(raw: str) -> str:
    return INLINE_COMMENT.sub("", raw).strip().strip("\"'")


def parse_example(text: str) -> Example:
    example = Example()
    lines = [_content(line) for line in split_lines(text)]
    for index, line in enumerate(lines):
        if match := ASSIGNMENT.match(line):
            key = match.group(1)
            if key not in example.lines:
                example.lines[key] = line.strip()
                example.comments[key] = _comment_block(lines[:index])
        elif match := COMMENTED_ASSIGNMENT.match(line):
            example.optional.add(match.group(1))
    example.optional -= example.lines.keys()
    return example


def _comment_block(previous_lines: list[str]) -> list[str]:
    block: list[str] = []
    for line in reversed(previous_lines):
        stripped = line.strip()
        if (
            not stripped.startswith("#")
            or COMMENTED_ASSIGNMENT.match(line)
            or SECTION_BANNER.match(line)
        ):
            break
        block.append(stripped)
    return block[::-1]


@dataclass(frozen=True)
class Item:
    """One unit of an env file: an assignment (maybe multi-line), comment, blank or stray line."""

    kind: str  # "assign" | "comment" | "blank" | "stray"
    start: int  # first line index
    end: int  # one past the last line index
    key: str = ""
    text: str = ""  # the lines as written, without the final line ending
    first: str = ""  # content of the first line


def _quote_closes(rest: str, quote: str) -> bool:
    escaped = False
    for char in rest:
        if escaped:
            escaped = False
        elif char == "\\" and quote == '"':
            escaped = True
        elif char == quote:
            return True
    return False


def _opening_quote(value: str) -> str | None:
    """The quote of a value that opens on this line and does not close on it."""
    stripped = value.lstrip()
    if stripped[:1] in ("'", '"') and not _quote_closes(stripped[1:], stripped[0]):
        return stripped[0]
    return None


def scan(text: str) -> list[Item]:
    """Split a file into items; a quoted value left open continues to the line that closes it."""
    lines = split_lines(text)
    items: list[Item] = []
    index = 0
    while index < len(lines):
        content = _content(lines[index])
        match = ASSIGNMENT.match(content)
        if match:
            end = index + 1
            quote = _opening_quote(match.group(2))
            if quote:
                closing = (
                    j
                    for j in range(index + 1, len(lines))
                    if _quote_closes(_content(lines[j]), quote)
                )
                end = next(closing, index) + 1
            block = "".join(lines[index:end]).lstrip(BOM).rstrip("\r\n")
            items.append(Item("assign", index, end, match.group(1), block, content))
            index = end
            continue
        stripped = content.strip()
        kind = "blank" if not stripped else "comment" if stripped.startswith("#") else "stray"
        items.append(Item(kind, index, index + 1, "", content, content))
        index += 1
    return items


def stray_lines(text: str) -> list[int]:
    """1-based numbers of lines that are not assignments, comments, blanks or quoted-value parts."""
    return [item.start + 1 for item in scan(text) if item.kind == "stray"]


def env_keys(text: str) -> dict[str, list[int]]:
    """Active key -> indexes of the lines where its declarations start."""
    found: dict[str, list[int]] = {}
    for item in scan(text):
        if item.kind == "assign":
            found.setdefault(item.key, []).append(item.start)
    return found


def read_value(text: str, key: str) -> str | None:
    """Last declared value of a key, or None. Used in memory only; never printed."""
    value = None
    for item in scan(text):
        if item.kind == "assign" and item.key == key:
            match = ASSIGNMENT.match(item.first)
            value = _clean_value(match.group(2)) if match else None
    return value


def example_value(example: Example, key: str) -> str:
    match = ASSIGNMENT.match(example.lines[key])
    return _clean_value(match.group(2)) if match else ""


def is_placeholder(value: str) -> bool:
    return not value or bool(PLACEHOLDER_VALUE.search(value))


# ---- what the application reads (names only) --------------------------------


def settings_fields(settings_file: Path) -> set[str] | None:
    """Field names of the `Settings` class, read with `ast`; None when the file is absent."""
    if not settings_file.is_file():
        return None
    tree = ast.parse(settings_file.read_text(encoding="utf-8"))
    fields: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "Settings":
            fields |= {
                item.target.id
                for item in node.body
                if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name)
            }
    return fields


def compose_variables(root: Path) -> set[str]:
    names: set[str] = set()
    for compose in root.glob("docker-compose*.yml"):
        names |= set(COMPOSE_VARIABLE.findall(compose.read_text(encoding="utf-8")))
    return names


def known_names(root: Path) -> set[str] | None:
    fields = settings_fields(root / SETTINGS_PATH)
    return None if fields is None else fields | compose_variables(root)


# ---- planning -----------------------------------------------------------------


def build_pairs(root: Path, only: Sequence[str] | None) -> list[Pair]:
    labels = list(only) if only else list(PAIR_DIRECTORIES)
    pairs = []
    for label in labels:
        directory = root / PAIR_DIRECTORIES[label]
        pairs.append(Pair(label, directory / ".env", directory / ".env.example", label == "root"))
    return pairs


def read_text(path: Path) -> str:
    with path.open(encoding="utf-8", newline="") as stream:
        return stream.read()


def plan_pair(pair: Pair, known: set[str] | None, *, tidy: bool = False) -> Plan:
    example_text = read_text(pair.example)
    example = parse_example(example_text)
    env_text = read_text(pair.env) if pair.env.exists() else None
    plan = Plan(pair, example, example_text, env_text, tidy=tidy)
    if env_text is None:
        added = list(example.lines)
    else:
        present = env_keys(env_text)
        plan.stray = stray_lines(env_text) if tidy else []
        plan.missing = [key for key in example.lines if key not in present]
        plan.duplicates = [key for key, indexes in present.items() if len(indexes) > 1]
        declared = set(example.lines) | example.optional
        _classify_extras(plan, [key for key in present if key not in declared], known)
        added = plan.missing
    plan.generatable = [
        key
        for key in added
        if key in LOCAL_SECRET_KEYS and is_placeholder(example_value(example, key))
    ]
    plan.needs_value = [
        key for key in added if key not in plan.generatable and _needs_value(example, key)
    ]
    return plan


def _classify_extras(plan: Plan, extras: list[str], known: set[str] | None) -> None:
    for key in extras:
        if plan.pair.is_root and known is not None and key in known:
            plan.known_extras.append(key)
        else:
            plan.removable.append(key)


def _needs_value(example: Example, key: str) -> bool:
    value = example_value(example, key)
    return bool(PLACEHOLDER_VALUE.search(value)) or (
        not value and bool(CREDENTIAL_NAME.search(key))
    )


# ---- rendering ----------------------------------------------------------------


def append_missing(text: str, example: Example, keys: list[str], today: date) -> str:
    eol = _eol(text)
    block = ["", f"# Added by `make env` on {today.isoformat()}"]
    for key in keys:
        block += [*example.comments.get(key, []), example.lines[key]]
    head = text if not text or text.endswith(("\n", "\r")) else text + eol
    return head + eol.join(block) + eol


def set_value(text: str, key: str, value: str) -> str:
    """Replace the value of the first `KEY=` declaration, keeping its prefix and line ending."""
    lines = split_lines(text)
    for item in scan(text):
        if item.kind == "assign" and item.key == key:
            last = lines[item.end - 1]
            ending = last[len(last.rstrip("\r\n")) :]
            prefix = lines[item.start][: lines[item.start].index("=") + 1]
            lines[item.start : item.end] = [f"{prefix}{value}{ending}"]
            break
    return "".join(lines)


def remove_keys(text: str, keys: set[str]) -> str:
    """Drop every declaration of the keys plus the comment block directly above each."""
    items = scan(text)
    by_end = {item.end: item for item in items}
    drop: set[int] = set()
    for item in items:
        if item.kind != "assign" or item.key not in keys:
            continue
        drop.update(range(item.start, item.end))
        above = by_end.get(item.start)
        while above is not None and _is_plain_comment(above):
            drop.add(above.start)
            above = by_end.get(above.start)
    return "".join(line for index, line in enumerate(split_lines(text)) if index not in drop)


def _is_plain_comment(item: Item) -> bool:
    return (
        item.kind == "comment"
        and not COMMENTED_ASSIGNMENT.match(item.text)
        and not SECTION_BANNER.match(item.text)
    )


def render(plan: Plan, today: date, values: dict[str, str]) -> str:
    if plan.env_text is None:
        text = plan.example_text
    elif plan.tidy:
        text = tidy_layout(plan)  # drops the removals itself
    else:
        text = plan.env_text
        if plan.missing:
            text = append_missing(text, plan.example, plan.missing, today)
        text = remove_keys(text, plan.removals) if plan.removals else text
    for key in plan.generatable if plan.generate else []:
        text = set_value(text, key, values[key])
    return text


# ---- tidy: rewrite into the layout of the example ---------------------------------

TIDY_KNOWN_HEADER = "# Known settings missing from .env.example (add them there)"
TIDY_UNRECOGNISED_HEADER = "# Unrecognised keys"
TIDY_NOTES_HEADER = "# Your own notes (kept by `make env --tidy`)"
ADDED_HEADER = re.compile(r"^#\s*Added by `make env`")
MAX_DIFF_LINES = 200


def last_lines(text: str) -> dict[str, str]:
    """Key -> its last declaration (the one loaders use), ordered by where that declaration sits."""
    found: dict[str, str] = {}
    for item in scan(text):
        if item.kind == "assign":
            found.pop(item.key, None)
            found[item.key] = item.text
    return found


def _user_notes(plan: Plan, example_lines: set[str]) -> list[str]:
    """The user's own comment lines, which the example layout would otherwise lose."""
    headers = {TIDY_KNOWN_HEADER, TIDY_UNRECOGNISED_HEADER, TIDY_NOTES_HEADER}
    notes: list[str] = []
    for item in scan(plan.env_text or ""):
        line = item.text.strip()
        if (
            item.kind == "comment"
            and line not in example_lines | headers
            and not ADDED_HEADER.match(line)
            and line not in notes
        ):
            notes.append(line)
    return notes


def _tidy_body(plan: Plan, user: dict[str, str]) -> list[str]:
    out: list[str] = []
    emitted: set[str] = set()
    example_items = scan(plan.example_text)
    for item in example_items:
        optional = COMMENTED_ASSIGNMENT.match(item.text) if item.kind == "comment" else None
        key = item.key or (optional.group(1) if optional else "")
        if not key:
            out.append(item.text.rstrip())  # only comment and blank lines lose trailing spaces
        elif key in emitted:
            continue
        elif item.kind == "assign" or key in user:
            emitted.add(key)
            out.append(user.get(key, item.text))
        else:
            out.append(item.text.rstrip())
    extras = [key for key in user if key not in emitted and key not in plan.removals]
    known = [key for key in extras if key in plan.known_extras]
    unrecognised = [key for key in extras if key not in plan.known_extras]
    for header, keys in ((TIDY_KNOWN_HEADER, known), (TIDY_UNRECOGNISED_HEADER, unrecognised)):
        if keys:
            out += ["", header, *(user[key] for key in keys)]
    example_lines = {item.text.strip() for item in example_items if item.kind == "comment"}
    if notes := _user_notes(plan, example_lines):
        out += ["", TIDY_NOTES_HEADER, *notes]
    return out


def tidy_layout(plan: Plan) -> str:
    """The env text in the layout of the example; values and inline comments stay byte for byte."""
    assert plan.env_text is not None
    lines: list[str] = []
    for line in _tidy_body(plan, last_lines(plan.env_text)):
        if line or (lines and lines[-1]):  # one blank line between sections, none at the start
            lines.append(line)
    while lines and not lines[-1]:
        lines.pop()
    bom = "﻿" if plan.env_text.startswith("﻿") else ""
    eol = _eol(plan.env_text)
    return bom + eol.join(lines) + eol


def _longest_increasing(sequence: list[int]) -> int:
    tails: list[int] = []
    for value in sequence:
        slot = next((i for i, tail in enumerate(tails) if tail >= value), len(tails))
        tails[slot : slot + 1] = [value]
    return len(tails)


def reordered_count(plan: Plan) -> int:
    """Keys the example layout puts in a different relative order than the user's file has now."""
    assert plan.env_text is not None
    new_order = {key: index for index, key in enumerate(last_lines(tidy_layout(plan)))}
    in_example = set(plan.example.lines) | plan.example.optional
    old = [new_order[key] for key in last_lines(plan.env_text) if key in in_example]
    return len(old) - _longest_increasing(old)


def moved_keys(plan: Plan) -> list[str]:
    return [key for key in [*plan.known_extras, *plan.removable] if key not in plan.removals]


def masked_keys(text: str) -> list[str]:
    """One `KEY=***` line per declaration (empty values stay empty), nothing else."""
    masked = []
    for item in scan(text):
        match = ASSIGNMENT.match(item.first) if item.kind == "assign" else None
        if match:
            masked.append(f"{item.key}=" + ("***" if _clean_value(match.group(2)) else ""))
    return masked


def tidy_diff(plan: Plan) -> list[str]:
    assert plan.env_text is not None
    diff = difflib.unified_diff(
        masked_keys(plan.env_text),
        masked_keys(tidy_layout(plan)),
        "before",
        "after",
        lineterm="",
        n=1,
    )
    return list(diff)


def write_text(path: Path, text: str) -> None:
    """Write through a temp file and replace, so a failure never leaves a half-written .env."""
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=f"{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
            stream.write(text)
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


# ---- secrets --------------------------------------------------------------------


def shared_group(key: str) -> frozenset[str] | None:
    return next((group for group in SHARED_SECRET_GROUPS if key in group), None)


def existing_shared_values(pairs: list[Pair]) -> dict[frozenset[str], str]:
    """A real value a shared group already has in an existing file, so new files can match it."""
    found: dict[frozenset[str], str] = {}
    holders: dict[frozenset[str], dict[str, list[str]]] = {}  # group -> value -> "key (file)"
    for pair in pairs:
        if not pair.env.exists():
            continue
        text = read_text(pair.env)
        for group in SHARED_SECRET_GROUPS:
            for key in sorted(group):
                value = read_value(text, key)
                if value and not is_placeholder(value):
                    found.setdefault(group, value)
                    holders.setdefault(group, {}).setdefault(value, []).append(
                        f"{key} ({_shown(pair.env)})"
                    )
    for group, by_value in holders.items():
        if len(by_value) > 1:
            where = ", ".join(name for names in by_value.values() for name in names)
            print(f"\nWARNING: {', '.join(sorted(group))} must be equal but differ in: {where}")
    return found


def make_secret_values(
    plans: list[Plan], existing: dict[frozenset[str], str]
) -> dict[str, dict[str, str]]:
    """Per pair label, key -> value. One value per shared group, a fresh one per other key."""
    shared = dict(existing)
    values: dict[str, dict[str, str]] = {}
    for plan in plans:
        for key in plan.generatable:
            group = shared_group(key)
            if group is None:
                value = secrets.token_urlsafe(SECRET_BYTES)
            else:
                value = shared.setdefault(group, secrets.token_urlsafe(SECRET_BYTES))
            values.setdefault(plan.pair.label, {})[key] = value
    return values


# ---- interaction -------------------------------------------------------------------


def ask(prompt: str) -> str | None:
    """The answer, or None when there is nobody to ask (EOF or no usable stdin)."""
    try:
        return input(prompt)
    except (EOFError, OSError):
        return None


def choose_removals(plan: Plan, mode: str | None) -> set[str]:
    if mode == "keep" or not plan.removable or plan.refused:
        return set()
    if mode == "remove":
        return set(plan.removable)
    removals: set[str] = set()
    rest = None  # "a": remove all remaining, "k": keep all remaining
    for key in plan.removable:
        if rest is None:
            answer = ask(
                f"  Remove {key} from {plan.pair.label}? "
                "[y] remove / [N] keep / [a] remove rest / [k] keep rest: "
            )
            if answer is None:
                print("  (no answer available: keeping the remaining keys)")
                break
            choice = answer.strip().lower()
            rest = choice if choice in ("a", "k") else None
            if choice in ("y", "yes"):
                removals.add(key)
                continue
        if rest == "a":
            removals.add(key)
    return removals


def print_plan(plans: list[Plan]) -> None:
    print("Plan (nothing is written until you confirm):")
    for plan in plans:
        print(f"\n[{plan.pair.label}] {_shown(plan.pair.env)} <- {_shown(plan.pair.example)}")
        _print_plan_body(plan)


def _shown(path: Path) -> str:
    return (
        f"{path.parent.name}/{path.name}"
        if path.parent.name in ("discord", "frontend")
        else path.name
    )


def _names(title: str, keys: list[str]) -> None:
    if keys:
        print(f"  {title}")
        for key in keys:
            print(f"    {key}")


def _print_plan_body(plan: Plan) -> None:
    if plan.creates:
        print(f"  CREATE the file from the example ({len(plan.example.lines)} keys)")
    elif plan.refused:
        numbers = ", ".join(str(number) for number in plan.stray)
        print(f"  TIDY REFUSED: line(s) {numbers} are not assignments, comments or part of a")
        print("    quoted value. Fix them by hand; nothing in this file will be changed.")
    elif plan.tidy and plan.changes:
        _print_tidy_summary(plan)
    elif plan.tidy:
        print("  up to date: already in the layout of the example")
    elif plan.missing:
        _names(
            f"ADD {len(plan.missing)} missing key(s) at the end (existing lines untouched):",
            plan.missing,
        )
    else:
        print("  up to date: every example key is present")
    _names(
        "known settings missing from the example (kept; add them to the example file):",
        plan.known_extras,
    )
    _names(
        "extra keys, not in the example and not read by the app (will ask per key):", plan.removable
    )
    if plan.tidy and not plan.creates:
        _names("duplicates collapsed to the LAST declaration (what loaders use):", plan.duplicates)
    else:
        _names(
            "WARNING declared more than once (later wins in most loaders; not fixed):",
            plan.duplicates,
        )
    _names("local secrets that --generate-secrets can fill with random values:", plan.generatable)
    _names("need a value you must fill yourself (credentials, hosts):", plan.needs_value)


def _print_tidy_summary(plan: Plan) -> None:
    print("  TIDY: rewrite into the layout of the example (values kept as they are)")
    print(f"    keys reordered: {reordered_count(plan)}")
    _names(f"ADD {len(plan.missing)} missing key(s) at their place in the layout:", plan.missing)
    _names("keys moved to a block at the end (not in the example):", moved_keys(plan))
    print("    a timestamped .bak-<UTC time> backup is written first")


def print_tidy_diffs(plans: list[Plan]) -> None:
    for plan in plans:
        if not (plan.tidy and plan.env_text is not None and plan.changes):
            continue
        diff = tidy_diff(plan)
        print(f"\n[{plan.pair.label}] key-name diff (values masked as ***):")
        for line in diff[:MAX_DIFF_LINES]:
            print(f"  {line}")
        if len(diff) > MAX_DIFF_LINES:
            print(f"  ... {len(diff) - MAX_DIFF_LINES} more diff lines")


def confirm_generation(plans: list[Plan], flag: bool, assume_yes: bool) -> bool:
    """--generate-secrets always wins; --yes alone never generates; otherwise ask."""
    if not any(plan.generatable for plan in plans):
        return False
    if flag or assume_yes:
        return flag
    answer = ask("\nFill the local secrets listed above with random values? [y/N] ")
    return answer is not None and answer.strip().lower() in ("y", "yes")


# ---- orchestration ----------------------------------------------------------------


def backup_path(env: Path, now: datetime) -> Path:
    """`<name>.bak-<UTC timestamp>`, never overwriting an earlier backup."""
    base = f"{env.name}.bak-{now.strftime('%Y%m%dT%H%M%S')}"
    candidate = env.with_name(base)
    counter = 1
    while candidate.exists():
        candidate = env.with_name(f"{base}-{counter}")
        counter += 1
    return candidate


def apply(plans: list[Plan], values: dict[str, dict[str, str]], now: datetime) -> None:
    for plan in plans:
        if not (plan.changes or plan.generate) or plan.refused:
            continue
        env = plan.pair.env
        saved = None
        if plan.env_text is not None and (plan.removals or plan.tidy):
            saved = backup_path(env, now)
            write_text(saved, plan.env_text)
        write_text(env, render(plan, now.date(), values.get(plan.pair.label, {})))
        print(f"  wrote {_shown(env)}" + (f" (backup: {saved.name})" if saved else ""))
        if plan.generate:
            print(f"    random values set for: {', '.join(plan.generatable)} (not printed)")
    _print_shared_notes(plans)


def _print_shared_notes(plans: list[Plan]) -> None:
    filled = {key for plan in plans if plan.generate for key in plan.generatable}
    for group in SHARED_SECRET_GROUPS:
        if len(group & filled) > 1:
            print(f"  same value written for: {', '.join(sorted(group & filled))}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--root", type=Path, default=REPO_ROOT, help="repository root (default: this repo)"
    )
    parser.add_argument(
        "--only", action="append", choices=list(PAIR_DIRECTORIES), help="limit to one pair"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="print the plan, write nothing, ask nothing"
    )
    parser.add_argument("--yes", action="store_true", help="apply the plan without asking")
    parser.add_argument(
        "--tidy", action="store_true", help="rewrite each file into the layout of its example"
    )
    parser.add_argument(
        "--generate-secrets", action="store_true", help="fill new local secrets with random values"
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--keep-extra",
        dest="mode",
        action="store_const",
        const="keep",
        help="keep extras, no questions",
    )
    group.add_argument(
        "--remove-extra",
        dest="mode",
        action="store_const",
        const="remove",
        help="remove unknown extras, no questions",
    )
    return parser


def collect_plans(root: Path, only: Sequence[str] | None, *, tidy: bool = False) -> list[Plan]:
    known = known_names(root)
    plans = []
    for pair in build_pairs(root, only):
        if pair.example.is_file():
            plans.append(plan_pair(pair, known, tidy=tidy))
        else:
            print(f"[{pair.label}] skipped: {_shown(pair.example)} not found")
    return plans


def decide(args: argparse.Namespace, plans: list[Plan]) -> None:
    """Collect the per-key and secret decisions; writes nothing."""
    mode = args.mode or ("keep" if args.yes else None)  # --yes never asks per-key questions
    for plan in plans:
        plan.removals = choose_removals(plan, mode)
    generate = confirm_generation(plans, args.generate_secrets, args.yes)
    for plan in plans:
        plan.generate = generate and bool(plan.generatable) and not plan.refused


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    plans = collect_plans(args.root, args.only, tidy=args.tidy)
    if not plans:
        print("No .env.example found to sync.", file=sys.stderr)
        return 1
    print_plan(plans)
    shared_values = existing_shared_values(build_pairs(args.root, None))  # warns on mismatches
    if args.dry_run:
        print_tidy_diffs(plans)
        print("\n[dry-run] nothing written.")
        return 0

    decide(args, plans)
    if not any(plan.changes or plan.generate for plan in plans):
        print("\nNothing to write.")
        return 0
    print_tidy_diffs(plans)
    if not args.yes and not _confirmed():
        return 0
    values = make_secret_values([plan for plan in plans if plan.generate], shared_values)
    print("\nApplying:")
    apply(plans, values, datetime.now(UTC))
    return 0


def _confirmed() -> bool:
    answer = ask("\nApply these changes? [y/N] ")
    if answer is None:
        print('No interactive input: nothing was written. Re-run with ARGS="--yes" to apply it.')
        return False
    if answer.strip().lower() not in ("y", "yes"):
        print("Cancelled: nothing was written.")
        return False
    return True


if __name__ == "__main__":
    raise SystemExit(main())
