"""Entrypoint: qa-agent <arquivo-ou-pasta>."""

from __future__ import annotations

import os
import shlex
from pathlib import Path
from typing import Annotated

import typer
from dotenv import dotenv_values, load_dotenv
from rich.console import Console
from rich.syntax import Syntax

from qa_agent import __version__
from qa_agent.context import framework_for, load_context
from qa_agent.errors import (
    ConfigError,
    ContractError,
    LlmError,
    QaAgentError,
    SafetyError,
    UsageError,
)
from qa_agent.llm.client import Llm, OpenRouterClient
from qa_agent.llm.prompts import SYSTEM_PROMPT
from qa_agent.loop import Runner, run_loop
from qa_agent.runners.jest_runner import run_jest, run_vitest
from qa_agent.runners.pytest_runner import run_pytest
from qa_agent.safety import Scope

app = typer.Typer(add_completion=False, no_args_is_help=True)
_EXIT = {"green": 0, "dry_run": 0, "red": 1, "stopped": 1}


def _load_env(env_file: Path) -> None:
    load_dotenv(env_file, override=False)
    if os.environ.get("OPENROUTER_API_KEY", "").strip():
        return
    file_key = (dotenv_values(env_file).get("OPENROUTER_API_KEY") or "").strip()
    if file_key:
        os.environ["OPENROUTER_API_KEY"] = file_key
        return
    if not env_file.is_file():
        raise ConfigError(f"crie {env_file} e preencha OPENROUTER_API_KEY")
    raise ConfigError(f"OPENROUTER_API_KEY está vazia em {env_file}")


def app_main() -> None:
    app()


@app.command()
def cli(
    path: Annotated[Path, typer.Argument(help="Arquivo ou pasta de produção.")],
    framework: Annotated[
        str,
        typer.Option("--framework", help="auto, pytest, vitest ou jest."),
    ] = "auto",
    max_iter: Annotated[int, typer.Option("--max-iter", min=1, max=10)] = 5,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Mostra o teste planejado e não grava nada."),
    ] = False,
    model: Annotated[
        str | None,
        typer.Option("--model", help="Slug no OpenRouter. Padrão: openrouter/free."),
    ] = None,
) -> None:
    """Escreve testes, roda a suíte e aplica unified diffs até ficar verde."""
    console = Console()
    try:
        code = execute(
            path=path,
            framework=framework,
            max_iter=max_iter,
            dry_run=dry_run,
            model=model,
            console=console,
        )
    except (UsageError, SafetyError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from None
    except (ConfigError, LlmError, ContractError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=3) from None
    except QaAgentError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from None
    raise typer.Exit(code=code)


def execute(
    path: Path,
    framework: str,
    max_iter: int,
    dry_run: bool,
    model: str | None,
    console: Console | None = None,
    client: Llm | None = None,
    cwd: Path | None = None,
) -> int:
    console = console or Console()
    work = (cwd or Path.cwd()).resolve()
    scope = Scope.open(path, work)
    files = load_context(scope)
    chosen = framework_for(files, framework)
    if client is None:
        _load_env(work / ".env")
        client = OpenRouterClient.from_env(model, SYSTEM_PROMPT)
    console.print(f"[bold]qa-agent[/bold] {__version__}  {path}")
    console.print(f"framework {chosen}  max-iter {max_iter}  escopo {scope.root}")
    result = run_loop(
        scope=scope,
        files=files,
        framework=chosen,
        client=client,
        runner=_runner(chosen, scope),
        max_iter=max_iter,
        dry_run=dry_run,
    )
    for step in result.steps:
        console.print(step)
    if result.planned is not None and result.planned.content:
        lexer = _lexer(result.planned.path)
        console.print(Syntax(result.planned.content, lexer, line_numbers=False))
    if result.last_run is not None and not result.last_run.passed:
        console.print(f"[dim]{shlex.join(result.last_run.command)}[/dim]")
        console.print(_tail(result.last_run.output))
    if result.final_diff:
        console.print(Syntax(result.final_diff, "diff", line_numbers=False))
    color = "green" if result.status in {"green", "dry_run"} else "red"
    console.print(f"[{color}]{result.status}[/{color}] {result.summary}")
    return _EXIT[result.status]


def _runner(framework: str, scope: Scope) -> Runner:
    def run(test_path: Path):
        if framework == "pytest":
            return run_pytest(test_path, scope.root)
        if framework == "vitest":
            return run_vitest(test_path, scope.root, scope.cwd)
        return run_jest(test_path, scope.root, scope.cwd)

    return run


def _lexer(path: str) -> str:
    suffix = Path(path).suffix
    if suffix == ".py":
        return "python"
    if suffix in {".ts", ".tsx"}:
        return "typescript"
    return "javascript"


def _tail(text: str, limit: int = 40) -> str:
    lines = text.splitlines()
    if len(lines) <= limit:
        return text.rstrip()
    return "\n".join(lines[-limit:])
