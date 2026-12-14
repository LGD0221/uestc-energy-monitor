import sys

from . import __version__

CLI_COMMANDS = {"check", "run", "login", "notify", "web", "dev", "schedule", "help", "-h", "--help"}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    if len(args) > 1 and args[1] in {"version", "--version", "-V"}:
        print("uestc-energy " + __version__)
        return 0
    if len(args) > 1 and args[1] in CLI_COMMANDS:
        from .runtime.cli import main as cli_main

        return cli_main(args)

    from .runtime.app import main as app_main

    return int(app_main() or 0)


if __name__ == "__main__":
    sys.exit(main())
