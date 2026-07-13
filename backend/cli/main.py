from pathlib import Path

import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.table import Table

from cli.api_client import ApiError, UnicornioClient
from cli.config import clear_token, get_api_url, get_token, save_config
from cli.context import build_v2_payload

app = typer.Typer(
    name="unicornio",
    help="CLI de Unicornio Dev — asistente de desarrollo con IA.",
    no_args_is_help=True,
)
console = Console()


def _client() -> UnicornioClient:
    token = get_token()
    if not token:
        console.print("[red]No has iniciado sesión. Ejecuta: unicornio login[/red]")
        raise typer.Exit(1)
    return UnicornioClient(token=token)


def _print_result(title: str, content: str) -> None:
    console.print(f"\n[bold cyan]{title}[/bold cyan]\n")
    console.print(Markdown(content))


def _run_v2(
    module: str,
    *,
    path: Path | None = None,
    stream: bool = False,
    project_name: str = "",
    description: str = "",
    error: str = "",
    context: str = "",
    language: str | None = None,
) -> str:
    client = _client()

    if path:
        payload = build_v2_payload(
            module,
            path.resolve(),
            error=error,
            context=context,
            project_name=project_name,
            description=description,
        )
    else:
        payload = {
            "module": module,
            "files": [],
            "context": {
                "project_name": project_name,
                "description": description,
                "error": error,
                "extra": context,
                "language": language or "python",
            },
        }

    if language:
        payload["context"]["language"] = language

    if stream:
        console.print("[dim]Streaming respuesta...[/dim]\n")
        return client.analyze_v2_stream(payload)
    return client.analyze_v2(payload)


@app.command()
def login(
    email: str = typer.Option(..., prompt=True),
    password: str = typer.Option(..., prompt=True, hide_input=True),
) -> None:
    """Inicia sesión y guarda el token localmente."""
    client = UnicornioClient(token=None)
    try:
        token = client.login(email, password)
    except ApiError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc

    save_config(token=token)
    console.print(f"[green]Sesión iniciada. API: {get_api_url()}[/green]")


@app.command()
def register(
    email: str = typer.Option(..., prompt=True),
    name: str = typer.Option(..., prompt=True),
    password: str = typer.Option(..., prompt=True, hide_input=True, confirmation_prompt=True),
) -> None:
    """Crea una cuenta nueva."""
    client = UnicornioClient(token=None)
    try:
        token = client.register(email, name, password)
    except ApiError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc

    save_config(token=token)
    console.print(f"[green]Cuenta creada. Bienvenido, {name}![/green]")


@app.command()
def logout() -> None:
    """Cierra la sesión local."""
    clear_token()
    console.print("[green]Sesión cerrada.[/green]")


@app.command("whoami")
def whoami() -> None:
    """Muestra el usuario autenticado."""
    try:
        user = _client().me()
    except ApiError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc

    console.print(f"[bold]{user['name']}[/bold] ({user['email']}) — plan {user['plan']}")


@app.command()
def config(
    api_url: str = typer.Option(..., "--api-url", help="URL base de la API"),
) -> None:
    """Configura la URL de la API."""
    save_config(api_url=api_url)
    console.print(f"[green]API configurada: {api_url}[/green]")


@app.command()
def architect(
    project: str = typer.Argument(..., help="Nombre del proyecto"),
    description: str = typer.Option(..., "--description", "-d", help="Descripción del proyecto"),
    path: Path | None = typer.Option(
        None, "--path", "-p", help="Carpeta con contexto del proyecto"
    ),
    stream: bool = typer.Option(False, "--stream", help="Respuesta en streaming"),
) -> None:
    """Analiza requisitos y propone arquitectura."""
    try:
        result = _run_v2(
            "architect",
            path=path,
            stream=stream,
            project_name=project,
            description=description,
        )
    except (ApiError, ValueError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    if not stream:
        _print_result("Análisis de arquitectura", result)


@app.command()
def refactor(
    path: Path = typer.Argument(..., help="Archivo o directorio"),
    language: str | None = typer.Option(None, "--language", "-l", help="Lenguaje del código"),
    stream: bool = typer.Option(False, "--stream", help="Respuesta en streaming"),
) -> None:
    """Refactoriza código desde un archivo o carpeta."""
    try:
        result = _run_v2("refactor", path=path, stream=stream, language=language)
    except (ApiError, ValueError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    if not stream:
        _print_result(f"Refactor ({path})", result)


@app.command()
def debug(
    error: str = typer.Option(..., "--error", "-e", help="Mensaje de error"),
    context: str = typer.Option("", "--context", "-c", help="Contexto adicional"),
    file: Path | None = typer.Option(None, "--file", "-f", help="Archivo relacionado"),
    stream: bool = typer.Option(False, "--stream", help="Respuesta en streaming"),
) -> None:
    """Diagnostica un error."""
    if file and not file.exists():
        console.print(f"[red]Archivo no encontrado: {file}[/red]")
        raise typer.Exit(1)

    try:
        result = _run_v2(
            "debug",
            path=file,
            stream=stream,
            error=error,
            context=context,
        )
    except ApiError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    if not stream:
        _print_result("Solución", result)


@app.command()
def audit(
    path: Path = typer.Argument(..., help="Archivo o directorio a auditar"),
    language: str | None = typer.Option(None, "--language", "-l"),
    stream: bool = typer.Option(False, "--stream", help="Respuesta en streaming"),
) -> None:
    """Audita seguridad de código."""
    try:
        result = _run_v2("security", path=path, stream=stream, language=language)
    except (ApiError, ValueError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    if not stream:
        _print_result(f"Auditoría de seguridad ({path})", result)


@app.command()
def performance(
    path: Path = typer.Argument(..., help="Archivo o directorio a analizar"),
    language: str | None = typer.Option(None, "--language", "-l"),
    stream: bool = typer.Option(False, "--stream", help="Respuesta en streaming"),
) -> None:
    """Analiza performance de código."""
    try:
        result = _run_v2("performance", path=path, stream=stream, language=language)
    except (ApiError, ValueError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    if not stream:
        _print_result(f"Análisis de performance ({path})", result)


@app.command()
def screens(
    folder: Path = typer.Argument(..., help="Carpeta con capturas PNG/JPG"),
    recursive: bool = typer.Option(False, "--recursive", "-r", help="Buscar en subcarpetas"),
    no_ocr: bool = typer.Option(False, "--no-ocr", help="Solo calidad visual (sin OCR)"),
    ai: bool = typer.Option(
        False,
        "--ai",
        help="Enriquecer con Claude vía API (module=ui / screens/audit)",
    ),
    product: str = typer.Option("", "--product", "-p", help="Contexto de producto para --ai"),
    out: Path | None = typer.Option(None, "--out", "-o", help="Guardar reporte markdown"),
) -> None:
    """Audita capturas de UI localmente (OCR/calidad). Opcional: --ai."""
    if not folder.exists() or not folder.is_dir():
        console.print(f"[red]Carpeta no encontrada: {folder}[/red]")
        raise typer.Exit(1)

    from app.services.screens_audit import audit_folder

    try:
        report = audit_folder(folder, recursive=recursive, do_ocr=not no_ocr)
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]Auditoría local falló: {exc}[/red]")
        raise typer.Exit(1) from exc

    md = report.to_markdown()
    if out:
        out.write_text(md, encoding="utf-8")
        console.print(f"[dim]Reporte guardado: {out}[/dim]")

    table = Table(title="UI / Screenshot Audit")
    table.add_column("Screen")
    table.add_column("Status")
    table.add_column("Viewport")
    table.add_column("Size")
    table.add_column("OCR")
    for f in report.findings:
        color = {"ok": "green", "warn": "yellow", "fail": "red"}.get(f.status, "white")
        table.add_row(
            f.name,
            f"[{color}]{f.status}[/{color}]",
            f.viewport,
            f"{f.width}×{f.height}",
            str(f.ocr_lines),
        )
    console.print(table)
    console.print(f"\n[bold]{report.summary}[/bold]")
    console.print(f"[dim]OCR backend: {report.ocr_backend}[/dim]")

    if not ai:
        return

    import base64

    from app.services.screens_audit import iter_image_paths

    images = []
    for path in iter_image_paths(folder, recursive=recursive):
        images.append(
            {
                "name": path.name,
                "content_base64": base64.b64encode(path.read_bytes()).decode("ascii"),
            }
        )
    if not images:
        console.print("[yellow]No hay imágenes para enviar a la API.[/yellow]")
        raise typer.Exit(1)

    try:
        client = _client()
        if product:
            data = client.screens_audit(
                {"images": images, "do_ocr": not no_ocr, "enrich_ai": False}
            )
            result = client.analyze_v2(
                {
                    "module": "ui",
                    "files": [{"path": "screens_audit.md", "content": data["report_markdown"]}],
                    "context": {"description": product, "language": "ui"},
                }
            )
            _print_result("UX / UI (Claude)", result)
        else:
            data = client.screens_audit(
                {"images": images, "do_ocr": not no_ocr, "enrich_ai": True}
            )
            if data.get("ai_result"):
                _print_result("UX / UI (Claude)", data["ai_result"])
            else:
                console.print("[yellow]API no devolvió enrich AI.[/yellow]")
    except (ApiError, ValueError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc


@app.command()
def history(
    limit: int = typer.Option(20, "--limit", "-n", min=1, max=200),
) -> None:
    """Muestra el historial de consultas."""
    try:
        items = _client().history(limit=limit)
    except ApiError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc

    if not items:
        console.print("[yellow]No hay consultas en el historial.[/yellow]")
        return

    table = Table(title="Historial de consultas")
    table.add_column("ID", style="dim")
    table.add_column("Módulo")
    table.add_column("Fecha")
    table.add_column("Resumen")

    for item in items:
        summary = item["output_text"][:80].replace("\n", " ")
        table.add_row(
            str(item["id"]),
            item["module"],
            item["created_at"][:19],
            summary + ("..." if len(item["output_text"]) > 80 else ""),
        )

    console.print(table)


if __name__ == "__main__":
    app()
