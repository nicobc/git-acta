"""``acta milestone`` — create, list, close, and reopen GitHub milestones."""

import click

from acta.cli.shared import CLIGroup, open_editor
from acta.github import get_repo
from acta.github.milestone import (
    MilestoneListItem,
    milestone_close,
    milestone_create,
    milestone_edit,
    milestone_list,
    milestone_reopen,
)


def get_repo_name() -> str:
    """Return just the repository name (the ``repo`` half of ``owner/repo``)."""
    return get_repo().split("/")[-1]


def format_milestone_line(milestone_list_item: MilestoneListItem) -> str:
    """Render a milestone as a one-line summary with its open (and closed) issue counts."""
    noun = "issue" if milestone_list_item.open_issues == 1 else "issues"
    closed = (
        f", {milestone_list_item.closed_issues} closed" if milestone_list_item.closed_issues else ""
    )
    return (
        f"#{milestone_list_item.number}  {milestone_list_item.title} — "
        f"{milestone_list_item.open_issues} {noun} open{closed}"
    )


@click.group(cls=CLIGroup)
def milestone() -> None:
    """Create, list, close, reopen, and edit milestones on the GitHub board."""


@milestone.command(name="new")
@click.argument("title")
@click.option("--scope", required=True, help="Scope used for branch names in this milestone.")
@click.option(
    "-d",
    "--description",
    "description",
    default=None,
    help="Milestone description. Mutually exclusive with -e.",
)
@click.option("-e", "--edit", "edit_body", is_flag=True, help="Open $EDITOR for the description.")
def new_milestone(title: str, scope: str, description: str | None, edit_body: bool) -> None:
    """Create a milestone whose --scope sets the branch scope for its issues.

    Each issue started under it branches as `type/<scope>/N-title`.
    """
    if description and edit_body:
        raise click.UsageError("--description and --edit are mutually exclusive")
    if edit_body:
        description = open_editor(title)
    number = milestone_create(title, scope, description or "")
    click.echo(f"Milestone #{number} created.")


@milestone.command(name="list")
def list_milestones() -> None:
    """List open milestones."""
    milestones = milestone_list()
    if not milestones:
        click.echo("No open milestones.")
        return
    click.echo(f"{get_repo_name()} milestones:")
    for milestone_list_item in milestones:
        click.echo(format_milestone_line(milestone_list_item))


@milestone.command(name="close")
@click.argument("number", type=int)
def close_milestone(number: int) -> None:
    """Close a milestone. Deliberate only — ``ship`` never closes one for you."""
    milestone_close(number)
    click.echo(f"Milestone #{number} closed.")


@milestone.command(name="reopen")
@click.argument("number", type=int)
def reopen_milestone(number: int) -> None:
    """Reopen a closed milestone."""
    milestone_reopen(number)
    click.echo(f"Milestone #{number} reopened.")


@milestone.command(name="edit")
@click.argument("number", type=int)
@click.option("--title", default=None, help="New milestone title.")
@click.option("--scope", default=None, help="New branch scope for this milestone.")
@click.option("-d", "--description", "description", default=None, help="New milestone description.")
def edit_milestone(
    number: int,
    title: str | None,
    scope: str | None,
    description: str | None,
) -> None:
    """Edit a milestone's title, scope, and/or description."""
    if title is None and scope is None and description is None:
        raise click.UsageError("provide at least one of --title, --scope, --description")
    milestone_edit(number, title=title, scope=scope, description=description)
    click.echo(f"Milestone #{number} updated.")
