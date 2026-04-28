#!/usr/bin/env python3
"""
roottree.py — Display the internal structure of a ROOT (.root) file
              as a graphical tree, using uproot.

Usage:
    python roottree.py <file.root> [options]

Options:
    -b, --branches      Show branches inside TTrees / RNTuples
    -t, --types         Show branch/leaf data types
    -e, --entries       Show number of entries for trees
    -c, --cycles        Show ROOT key cycle numbers  (e.g. "tree;1")
    -o, --output FILE   Write output to FILE instead of stdout
    --no-color          Disable ANSI colour output
    -h, --help          Show this help message

Requirements:
    pip install uproot awkward
"""

import sys
import argparse

try:
    import uproot
except ImportError:
    sys.exit("uproot is not installed.  Run:  pip install uproot awkward")


# ── ANSI colours ─────────────────────────────────────────────────────────────
RESET  = "\033[0m"
BOLD   = "\033[1m"
BLUE   = "\033[34m"   # directories
CYAN   = "\033[36m"   # TTrees / RNTuples
GREEN  = "\033[32m"   # branches / leaves
YELLOW = "\033[33m"   # histograms / other objects
MAGENTA= "\033[35m"   # type annotations
DIM    = "\033[2m"    # metadata

# Tree-drawing glyphs
TEE      = "├──"
LAST     = "└──"
PIPE_PAD = "│   "
BLANK    = "    "


def colorize(text: str, *codes: str, use_color: bool = True) -> str:
    if not use_color:
        return text
    return "".join(codes) + text + RESET


# ── Class-name helpers ────────────────────────────────────────────────────────
_TREE_CLASSES   = {"TTree", "TNtuple", "TNtupleD", "ROOT::RNTuple"}
_HIST_CLASSES   = {"TH1F", "TH1D", "TH1I", "TH2F", "TH2D", "TH3F",
                   "TH3D", "TProfile", "TProfile2D"}
_GRAPH_CLASSES  = {"TGraph", "TGraphErrors", "TGraphAsymmErrors",
                   "TMultiGraph", "TCanvas"}

def _obj_classname(obj) -> str:
    """Best-effort class name from an uproot object."""
    return getattr(obj, "classname", None) or type(obj).__name__

def _is_directory(obj) -> bool:
    return isinstance(obj, uproot.reading.ReadOnlyDirectory)

def _is_tree(obj) -> bool:
    cn = _obj_classname(obj)
    return cn in _TREE_CLASSES

def _is_hist(obj) -> bool:
    return _obj_classname(obj) in _HIST_CLASSES

def _is_graph(obj) -> bool:
    return _obj_classname(obj) in _GRAPH_CLASSES


# ── Branch type string ────────────────────────────────────────────────────────
def _branch_type(branch) -> str:
    """Return a short type string for a TBranch or RNTuple field."""
    try:
        # uproot exposes interpretation for TTree branches
        interp = branch.interpretation
        return str(interp).split("(")[0]          # e.g. AsDtype, AsJagged …
    except Exception:
        pass
    try:
        return str(branch.typename)
    except Exception:
        pass
    return ""


# ── Core recursive renderer ───────────────────────────────────────────────────
def _render_directory(
    directory,
    prefix: str,
    lines: list,
    stats: dict,
    *,
    show_branches: bool,
    show_types: bool,
    show_entries: bool,
    show_cycles: bool,
    use_color: bool,
) -> None:
    """Recursively render *directory* (a ReadOnlyDirectory) into *lines*."""

    # uproot keys at this level only (non-recursive)
    try:
        raw_keys = directory.keys(recursive=False, cycle=True)
    except Exception as exc:
        lines.append(f"{prefix}{colorize(f'[error reading keys: {exc}]', YELLOW, use_color=use_color)}")
        return

    # Strip cycles for display unless requested
    def display_name(key_with_cycle: str) -> str:
        return key_with_cycle if show_cycles else key_with_cycle.rsplit(";", 1)[0]

    entries = list(raw_keys)

    for idx, key in enumerate(entries):
        is_last = idx == len(entries) - 1
        connector = LAST if is_last else TEE
        child_prefix = prefix + (BLANK if is_last else PIPE_PAD)

        try:
            obj = directory[key]
        except Exception as exc:
            lines.append(
                f"{prefix}{connector} "
                f"{colorize(display_name(key), DIM, use_color=use_color)} "
                f"{colorize(f'[error: {exc}]', YELLOW, use_color=use_color)}"
            )
            continue

        cn = _obj_classname(obj)

        # ── Directory ─────────────────────────────────────────────────────
        if _is_directory(obj):
            stats["dirs"] += 1
            label = colorize(display_name(key) + "/", BOLD, BLUE, use_color=use_color)
            lines.append(f"{prefix}{connector} {label}")
            _render_directory(
                obj, child_prefix, lines, stats,
                show_branches=show_branches,
                show_types=show_types,
                show_entries=show_entries,
                show_cycles=show_cycles,
                use_color=use_color,
            )

        # ── TTree / RNTuple ───────────────────────────────────────────────
        elif _is_tree(obj):
            stats["trees"] += 1
            meta_parts = [colorize(cn, DIM, use_color=use_color)]
            if show_entries:
                n = getattr(obj, "num_entries", None)
                if n is not None:
                    meta_parts.append(colorize(f"{n:,} entries", DIM, use_color=use_color))
            meta = "  " + "  ".join(meta_parts) if meta_parts else ""
            label = colorize(display_name(key), BOLD, CYAN, use_color=use_color)
            lines.append(f"{prefix}{connector} {label}{meta}")

            if show_branches:
                _render_branches(
                    obj, child_prefix, lines, stats,
                    show_types=show_types,
                    use_color=use_color,
                )

        # ── Histogram ─────────────────────────────────────────────────────
        elif _is_hist(obj):
            stats["hists"] += 1
            meta = colorize(f"  {cn}", DIM, use_color=use_color)
            label = colorize(display_name(key), YELLOW, use_color=use_color)
            lines.append(f"{prefix}{connector} {label}{meta}")

        # ── Graph / Canvas ────────────────────────────────────────────────
        elif _is_graph(obj):
            stats["others"] += 1
            meta = colorize(f"  {cn}", DIM, use_color=use_color)
            label = colorize(display_name(key), YELLOW, use_color=use_color)
            lines.append(f"{prefix}{connector} {label}{meta}")

        # ── Anything else ─────────────────────────────────────────────────
        else:
            stats["others"] += 1
            meta = colorize(f"  {cn}", DIM, use_color=use_color) if cn else ""
            lines.append(f"{prefix}{connector} {display_name(key)}{meta}")


def _render_branches(tree, prefix: str, lines: list, stats: dict, *, show_types: bool, use_color: bool) -> None:
    """Render branches/fields of a TTree or RNTuple."""
    try:
        branch_keys = tree.keys()
    except Exception:
        return

    for idx, bname in enumerate(branch_keys):
        stats["branches"] += 1
        is_last = idx == len(branch_keys) - 1
        connector = LAST if is_last else TEE
        child_prefix = prefix + (BLANK if is_last else PIPE_PAD)

        label = colorize(bname, GREEN, use_color=use_color)

        type_str = ""
        if show_types:
            try:
                branch = tree[bname]
                t = _branch_type(branch)
                if t:
                    type_str = colorize(f"  : {t}", MAGENTA, use_color=use_color)
            except Exception:
                pass

        lines.append(f"{prefix}{connector} {label}{type_str}")

        # Sub-branches (TTree only)
        try:
            branch = tree[bname]
            sub = list(branch.keys()) if hasattr(branch, "keys") else []
        except Exception:
            sub = []

        if sub:
            for sidx, sname in enumerate(sub):
                s_last = sidx == len(sub) - 1
                s_conn = LAST if s_last else TEE
                s_label = colorize(sname, GREEN, use_color=use_color)
                lines.append(f"{child_prefix}{s_conn} {s_label}")


# ── Public entry point ────────────────────────────────────────────────────────
def build_root_tree(
    filepath: str,
    *,
    show_branches: bool = False,
    show_types: bool = False,
    show_entries: bool = False,
    show_cycles: bool = False,
    use_color: bool = True,
) -> tuple[list[str], dict]:
    """
    Open *filepath* with uproot and render its structure.

    Returns (lines, stats).
    """
    stats = {"dirs": 0, "trees": 0, "hists": 0, "branches": 0, "others": 0}

    try:
        root_file = uproot.open(filepath)
    except FileNotFoundError:
        return [f"Error: file not found: {filepath}"], stats
    except Exception as exc:
        return [f"Error opening file: {exc}"], stats

    import os
    filename = os.path.basename(filepath)
    lines = [colorize(filename, BOLD, BLUE, use_color=use_color)]

    _render_directory(
        root_file, "", lines, stats,
        show_branches=show_branches,
        show_types=show_types,
        show_entries=show_entries,
        show_cycles=show_cycles,
        use_color=use_color,
    )

    return lines, stats


# ── CLI ───────────────────────────────────────────────────────────────────────
def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="roottree",
        description="Display the internal structure of a ROOT file as a tree.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("filepath", help="Path to the .root file")
    parser.add_argument("-b", "--branches", action="store_true",
                        help="Show branches/fields inside TTrees and RNTuples")
    parser.add_argument("-t", "--types", action="store_true",
                        help="Show data types for each branch (implies -b)")
    parser.add_argument("-e", "--entries", action="store_true",
                        help="Show number of entries for each tree")
    parser.add_argument("-c", "--cycles", action="store_true",
                        help="Show ROOT key cycle numbers (e.g. tree;1)")
    parser.add_argument("-o", "--output", metavar="FILE",
                        help="Write output to FILE instead of stdout")
    parser.add_argument("--no-color", action="store_true",
                        help="Disable ANSI colour output")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)

    show_branches = args.branches or args.types   # -t implies -b
    use_color = not args.no_color and sys.stdout.isatty() and not args.output

    lines, stats = build_root_tree(
        args.filepath,
        show_branches=show_branches,
        show_types=args.types,
        show_entries=args.entries,
        show_cycles=args.cycles,
        use_color=use_color,
    )

    # Summary line
    parts = []
    if stats["dirs"]:    parts.append(f"{stats['dirs']} director{'ies' if stats['dirs']!=1 else 'y'}")
    if stats["trees"]:   parts.append(f"{stats['trees']} tree{'s' if stats['trees']!=1 else ''}")
    if stats["hists"]:   parts.append(f"{stats['hists']} histogram{'s' if stats['hists']!=1 else ''}")
    if stats["others"]:  parts.append(f"{stats['others']} other object{'s' if stats['others']!=1 else ''}")
    if stats["branches"] and show_branches:
        parts.append(f"{stats['branches']} branch{'es' if stats['branches']!=1 else ''}")
    summary = "\n" + ", ".join(parts) if parts else ""

    output = "\n".join(lines) + summary

    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(output + "\n")
        print(f"Tree written to '{args.output}'.")
    else:
        print(output)

    return 0


if __name__ == "__main__":
    sys.exit(main())
