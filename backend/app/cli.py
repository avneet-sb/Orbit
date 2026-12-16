import click
from sqlalchemy.orm import Session

from app.db.seed import seed_baseline_data
from app.db.session import SessionLocal
from app.services.bootstrap import (
    BootstrapAlreadyExistsError,
    bootstrap_developer,
    bootstrap_super_admin,
)


def _get_session(ctx: click.Context) -> tuple[Session, bool]:
    """Return an injected test session if present, else open a new SessionLocal."""
    if ctx.obj and "db" in ctx.obj:
        return ctx.obj["db"], False
    return SessionLocal(), True


@click.group()
@click.pass_context
def cli(ctx: click.Context) -> None:
    """Orbit local administration and bootstrap CLI."""
    ctx.ensure_object(dict)


@cli.command("seed")
@click.pass_context
def seed_command(ctx: click.Context) -> None:
    """Seed Acme Technologies departments, business roles, and permissions."""
    db, owns_session = _get_session(ctx)
    try:
        seed_baseline_data(db)
        if owns_session:
            db.commit()
        click.echo("Seeded baseline departments, roles, and permissions.")
    finally:
        if owns_session:
            db.close()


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
    db, owns_session = _get_session(ctx)
    try:
        user = bootstrap_super_admin(
            db,
            email=email,
            full_name=full_name,
            password=password,
            recover=recover,
        )
        if owns_session:
            db.commit()
        click.echo(f"Super Admin ready: {user.email} (id={user.id})")
    except BootstrapAlreadyExistsError as exc:
        if owns_session:
            db.commit()
        raise click.ClickException(str(exc)) from exc
    finally:
        if owns_session:
            db.close()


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
    db, owns_session = _get_session(ctx)
    try:
        dev = bootstrap_developer(
            db,
            username=username,
            email=email,
            full_name=full_name,
            password=password,
            recover=recover,
        )
        if owns_session:
            db.commit()
        click.echo(f"Developer account ready: {dev.username} (id={dev.id})")
    except BootstrapAlreadyExistsError as exc:
        if owns_session:
            db.commit()
        raise click.ClickException(str(exc)) from exc
    finally:
        if owns_session:
            db.close()


if __name__ == "__main__":
    cli()
