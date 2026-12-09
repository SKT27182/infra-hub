"""Command policy for the Redis console (blocking and destructive commands)."""

from collections.abc import Sequence

from app.errors import ConfirmationRequiredError, ServiceInputError

# (command,) or (command, subcommand); matching is case-insensitive.
BLOCKED: frozenset[tuple[str, ...]] = frozenset(
    {
        ("MONITOR",),
        ("SUBSCRIBE",),
        ("PSUBSCRIBE",),
        ("SSUBSCRIBE",),
        ("SYNC",),
        ("PSYNC",),
        ("BLPOP",),
        ("BRPOP",),
        ("BRPOPLPUSH",),
        ("BLMOVE",),
        ("BZPOPMIN",),
        ("BZPOPMAX",),
        ("BLMPOP",),
        ("BZMPOP",),
        ("WAIT",),
        ("WAITAOF",),
        ("CLIENT", "PAUSE"),
        ("DEBUG", "SLEEP"),
    }
)
# Each console command runs on its own one-shot connection, so commands that
# only make sense on a persistent connection are rejected.
ONE_SHOT_UNSUPPORTED: frozenset[tuple[str, ...]] = frozenset(
    {
        ("MULTI",),
        ("EXEC",),
        ("DISCARD",),
        ("WATCH",),
        ("UNWATCH",),
        ("HELLO",),
        ("RESET",),
        ("CLIENT", "REPLY"),
        ("CLIENT", "TRACKING"),
    }
)
BLOCKING_WHEN_BLOCK_ARG = frozenset({"XREAD", "XREADGROUP"})
CONFIRM_REQUIRED: frozenset[tuple[str, ...]] = frozenset(
    {
        ("FLUSHALL",),
        ("FLUSHDB",),
        ("SHUTDOWN",),
        ("CONFIG", "SET"),
        ("CONFIG", "REWRITE"),
        ("CONFIG", "RESETSTAT"),
        ("DEBUG",),
        ("REPLICAOF",),
        ("SLAVEOF",),
        ("CLIENT", "KILL"),
        ("SCRIPT", "FLUSH"),
        ("FUNCTION", "FLUSH"),
        ("FUNCTION", "DELETE"),
        ("MODULE",),
        ("ACL", "SETUSER"),
        ("ACL", "DELUSER"),
    }
)


def command_tokens(command: str, args: Sequence[object]) -> list[str]:
    """Upper-cased command words followed by the stringified arguments."""
    return [word.upper() for word in command.split()] + [
        str(arg).upper() for arg in args
    ]


def _matches(tokens: Sequence[str], rule: tuple[str, ...]) -> bool:
    return tuple(tokens[: len(rule)]) == rule


def check_command(command: str, args: Sequence[object], confirm: bool) -> None:
    """Raise if the command would hang the request or needs confirmation."""
    tokens = command_tokens(command, args)
    if not tokens:
        raise ServiceInputError("Command cannot be empty")
    if any(_matches(tokens, rule) for rule in BLOCKED):
        raise ServiceInputError(
            "This blocking or streaming command is not supported in the console"
        )
    if any(_matches(tokens, rule) for rule in ONE_SHOT_UNSUPPORTED):
        raise ServiceInputError(
            "This command changes per-connection state (transactions, protocol, "
            "reply mode or tracking) and is not supported: each console command "
            "runs on its own one-shot connection"
        )
    if tokens[0] in BLOCKING_WHEN_BLOCK_ARG and "BLOCK" in tokens[1:]:
        raise ServiceInputError("Blocking reads (BLOCK) are not supported")
    if not confirm and any(_matches(tokens, rule) for rule in CONFIRM_REQUIRED):
        raise ConfirmationRequiredError(
            "This command is destructive; resend the request with confirm: true"
        )
