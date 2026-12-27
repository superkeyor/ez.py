"""python -m ez guide [WORD] prints how to use ez, or the functions about a topic."""

import argparse
import sys

from ._guide import text


def main(argv=None):
    """Print the guide, search it, or print the version."""
    parser = argparse.ArgumentParser(
        prog="python -m ez", add_help=False, formatter_class=argparse.RawDescriptionHelpFormatter, usage="python -m ez guide [WORD]",
        description="How to use ez, for people and AI agents.",
        epilog="Notes:\n    1. Without WORD: the whole guide.\n    2. With a function's name: its full help.\n    3. With another word: all functions about it.\n\n"
               "Example:\n    python -m ez guide pdf\n    python -m ez guide GSheet")
    parser.add_argument("command", nargs="?", choices=("guide", "version", "help"), help="guide, version or help")
    parser.add_argument("word", nargs="?", default="", metavar="WORD", help="a topic or the name of a function")
    parser.add_argument("--version", action="store_true", help="show the version and exit")
    parser.add_argument("-h", "--help", action="help", help="show this help and exit")
    args = parser.parse_args(argv)
    if args.version or args.command == "version":
        import ez
        print(ez.__version__)
    elif args.command == "guide":
        print(text(args.word))
    else:
        parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
