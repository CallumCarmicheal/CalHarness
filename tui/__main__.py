from __future__ import annotations

import argparse
import asyncio
import getpass
import sys

from . import packages, server
from .client import Client, Failed


def parser() -> argparse.ArgumentParser:
    where = argparse.ArgumentParser(add_help=False)
    where.add_argument(
        "--server",
        default=argparse.SUPPRESS,
        metavar="ADDRESS",
        help="where CalHarness runs, such as https://192.168.1.20:8766 (or CALHARNESS_URL)",
    )
    where.add_argument(
        "--certificate",
        default=argparse.SUPPRESS,
        metavar="FILE",
        help="its certificate, if this computer does not trust it by itself (or CALHARNESS_CERTIFICATE)",
    )
    out = argparse.ArgumentParser(
        prog="calharness",
        description="CalHarness: a chat for the models on your own computer.",
        parents=[where],
    )
    todo = out.add_subparsers(dest="todo", metavar="")
    app = todo.add_parser("tui", parents=[where], help="open the app in this terminal")
    app.add_argument("-c", "--continue", dest="last", action="store_true", help="open the chat that was used last")
    app.add_argument("--chat", metavar="ID", help="open this chat")
    todo.add_parser("serve", help="start the server without a window, and open the page in the browser")
    todo.add_parser("start", help="run the server in this window. Closing the window ends it")
    end = todo.add_parser("stop", help="stop the server")
    end.add_argument("--force", action="store_true", help="also while it works on something, without asking")
    one = todo.add_parser(
        "ask",
        parents=[where],
        help="one question, and the answer as text",
        description="Asks one question and writes the answer. Text from a pipe goes along. Tools that would have to be allowed are refused.",
    )
    one.add_argument("text", nargs="*", help="the question")
    one.add_argument("-m", "--model", help="the id of the model")
    one.add_argument("--json", action="store_true", help="the answer with what is known about it, as JSON")
    one.add_argument("--save", action="store_true", help="keep the chat. Otherwise it is a temporary one")
    one.add_argument("--chat", metavar="ID", help="go on with this chat")
    one.add_argument(
        "-c", "--continue", dest="last", action="store_true", help="go on with the chat that was used last"
    )
    todo.add_parser("login", parents=[where], help="sign in")
    todo.add_parser("logout", parents=[where], help="sign out here")
    return out


COMMANDS = {"start": ["--window"], "serve": ["--background", "--open"], "stop": ["--stop"]}


async def here(client: Client) -> None:
    """Starts the server of this folder when it is meant and does not run. It ends by itself later."""
    if not client.own:
        return
    try:
        await client.me()
    except Failed as error:
        if error.code:
            raise
        worked, said = await asyncio.to_thread(server.begin)
        if not worked:
            raise Failed(said) from None


async def without_screen(args: argparse.Namespace) -> int:
    client = Client(getattr(args, "server", ""), getattr(args, "certificate", ""))
    try:
        await here(client)
        if args.todo == "logout":
            if (await client.me())["user"]:
                await client.sign_out()
            print("Signed out.")
            return 0
        if args.todo == "login":
            if client.open_to_others:
                print("This address has no HTTPS: others in the network could read the password.", file=sys.stderr)
            login = await asyncio.to_thread(input, f"Email or name, for {client.address}: ")
            await client.sign_in(login, await asyncio.to_thread(getpass.getpass, "Password: "))
            print("Signed in.")
            return 0
        from .ask import ask, words

        if not (text := words(args)):
            print('Nothing was asked. Try: calharness ask "What is a haiku?"', file=sys.stderr)
            return 1
        return await ask(client, args, text)
    finally:
        await client.close()


def main() -> int:
    for stream in (sys.stdin, sys.stdout, sys.stderr):  # Windows would take its old code page for pipes.
        if stream and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = parser().parse_args()
    if not args.todo:
        parser().print_help()
        return 0
    try:
        if args.todo in COMMANDS:
            return server.command(*COMMANDS[args.todo], *(["--force"] if getattr(args, "force", False) else []))
        if args.todo != "tui":
            return asyncio.run(without_screen(args))
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            print('This needs a terminal. For scripts there is: calharness ask "…"', file=sys.stderr)
            return 1
        packages.fetch()
        from .app import Terminal

        app = Terminal(
            Client(getattr(args, "server", ""), getattr(args, "certificate", "")), chat=args.chat, last=args.last
        )
        if app.options["pictures"] in ("auto", "sixel"):
            from .terminal import ask

            app.pictures.can, app.pictures.cell = ask()
        from .terminal import tell_backspaces_apart

        tell_backspaces_apart()
        heart = server.Heart(lambda: app.client.own)
        try:
            app.run(mouse=app.options["mouse"])
        finally:
            heart.stop()
        return app.return_code or 0
    except Failed as error:
        print(error, file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        return 130


if __name__ == "__main__":
    sys.exit(main())
