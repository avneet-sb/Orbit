from collections.abc import Callable

import click
from sqlalchemy.orm import Session

from app.db.seed import seed_baseline_data
from app.db.session import SessionLocal
from app.services.bootstrap import (
    BootstrapAlreadyExistsError,
    BootstrapConflictError,
    bootstrap_developer,
    bootstrap_super_admin,
)
from app.services.environment import reset_environment


def _run_with_session(ctx: click.Context, action: Callable[[Session], str]) -> None:
    """Execute a CLI action with either an injected test session or a managed SessionLocal."""
    owns_session = not (ctx.obj and "db" in ctx.obj)
    db: Session = ctx.obj["db"] if not owns_session else SessionLocal()
    try:
        message = action(db)
        if owns_session:
            db.commit()
        click.echo(message)
    except (BootstrapAlreadyExistsError, BootstrapConflictError) as exc:
        if owns_session:
            db.commit()
        raise click.ClickException(str(exc)) from exc
    finally:
        if owns_session:
            db.close()


@click.group()
@click.pass_context
def cli(ctx: click.Context) -> None:
    """Orbit local administration and bootstrap CLI."""
    ctx.ensure_object(dict)


@cli.command("seed")
@click.pass_context
def seed_command(ctx: click.Context) -> None:
    """Seed Acme Technologies departments, business roles, permissions, and baseline data."""

    def _run(db: Session) -> str:
        seed_baseline_data(db)
        return "Seeded Acme Technologies baseline data."

    _run_with_session(ctx, _run)


@cli.command("reset")
@click.pass_context
def reset_command(ctx: click.Context) -> None:
    """Reset the Acme Technologies environment to the canonical seeded baseline."""

    def _run(db: Session) -> str:
        summary = reset_environment(db, actor_type="system", actor_id="cli")
        counts = summary["seeded_counts"]
        return (
            f"Environment reset complete: {counts['employees']} employees, "
            f"{counts['documents']} documents, {counts['emails']} emails, "
            f"{counts['projects']} projects, {counts['tasks']} tasks, "
            f"{counts['tickets']} tickets, {counts['access_requests']} access requests."
        )

    _run_with_session(ctx, _run)


@cli.command("bootstrap-super-admin")
@click.option("--email", envvar="ORBIT_BOOTSTRAP_ADMIN_EMAIL", required=True, help="Super Admin email.")
@click.option("--full-name", envvar="ORBIT_BOOTSTRAP_ADMIN_NAME", required=True, help="Super Admin full name.")
@click.option("--password", envvar="ORBIT_BOOTSTRAP_ADMIN_PASSWORD", required=True, help="Super Admin password.")
@click.option("--recover", is_flag=True, default=False, help="Explicitly recover/update the bootstrap Super Admin.")
@click.pass_context
def bootstrap_super_admin_command(
    ctx: click.Context,
    email: str,
    full_name: str,
    password: str,
    recover: bool,
) -> None:
    """Create or recover the first local Super Admin account."""

    def _run(db: Session) -> str:
        user = bootstrap_super_admin(
            db,
            email=email,
            full_name=full_name,
            password=password,
            recover=recover,
        )
        return f"Super Admin ready: {user.email} (id={user.id})"

    _run_with_session(ctx, _run)


@cli.command("bootstrap-developer")
@click.option("--username", envvar="ORBIT_BOOTSTRAP_DEV_USERNAME", required=True, help="Developer username.")
@click.option("--email", envvar="ORBIT_BOOTSTRAP_DEV_EMAIL", required=True, help="Developer email.")
@click.option("--full-name", envvar="ORBIT_BOOTSTRAP_DEV_NAME", required=True, help="Developer full name.")
@click.option("--password", envvar="ORBIT_BOOTSTRAP_DEV_PASSWORD", required=True, help="Developer password.")
@click.option("--recover", is_flag=True, default=False, help="Explicitly recover/update the bootstrap Developer.")
@click.pass_context
def bootstrap_developer_command(
    ctx: click.Context,
    username: str,
    email: str,
    full_name: str,
    password: str,
    recover: bool,
) -> None:
    """Create or recover the initial isolated Developer account."""

    def _run(db: Session) -> str:
        dev = bootstrap_developer(
            db,
            username=username,
            email=email,
            full_name=full_name,
            password=password,
            recover=recover,
        )
        return f"Developer account ready: {dev.username} (id={dev.id})"

    _run_with_session(ctx, _run)


if __name__ == "__main__":
    cli()
