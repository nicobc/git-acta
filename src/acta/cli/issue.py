"""``acta issue`` — create, list, start, discard, and reopen GitHub issues."""

import re

import click

from acta.cli.shared import TYPE_CHOICE, CLIGroup, open_editor
from acta.git.branch import branch_exists, fetch_origin, switch_branch, switch_new_branch
from acta.git.state import find_branch_for_issue, set_branch_issue
from acta.github.issue import (
    IssueInfo,
    MilestoneRef,
    issue_close_not_planned,
    issue_create,
    issue_edit,
    issue_list,
    issue_reopen,
    issue_view,
)
from acta.github.milestone import milestone_view


def slugify_title(title: str) -> str:
    """Turn an issue title into a short, branch-safe topic slug."""
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40].rstrip("-")


def compute_issue_column_widths(issues: list[IssueInfo]) -> tuple[int, int]:
    """Compute column widths (number, type) wide enough to align every issue in the set."""
    number_width = max((len(f"#{issue_info.number}") for issue_info in issues), default=1)
    type_width = max((len(issue_info.type or "—") for issue_info in issues), default=1)
    return number_width, type_width


def format_issue_lines(
    issues: list[IssueInfo],
    indent: str = "",
    widths: tuple[int, int] | None = None,
) -> list[str]:
    """Render issues as aligned lines, sorted by number.

    Pass `widths` to align against a wider set than `issues` (e.g. a whole board
    when rendering one milestone group); otherwise widths fit `issues` alone.
    """
    number_width, type_width = widths if widths is not None else compute_issue_column_widths(issues)
    return [
        f"{indent}{f'#{issue_info.number}':<{number_width}}  "
        f"{(issue_info.type or '—'):<{type_width}}  {issue_info.title}"
        for issue_info in sorted(issues, key=lambda issue_info: issue_info.number)
    ]


@click.group(cls=CLIGroup)
def issue() -> None:
    """Create, list, start, discard, reopen, and edit issues on the GitHub board."""


@issue.command(name="new")
@click.argument("title")
@click.option("--type", "type_", required=True, type=TYPE_CHOICE, help="Issue type label.")
@click.option(
    "--milestone",
    "milestone_number",
    default=None,
    type=int,
    metavar="NUMBER",
    help="Milestone number.",
)
@click.option("-b", "--body", "body", default=None, help="Issue body. Mutually exclusive with -e.")
@click.option("-e", "--edit", "edit_body", is_flag=True, help="Open $EDITOR for the issue body.")
def new_issue(
    title: str,
    type_: str,
    milestone_number: int | None,
    body: str | None,
    edit_body: bool,
) -> None:
    """Create a GitHub issue with a type label and optional milestone.

    The --type becomes a `type: ...` label; when you later run `acta issue start`,
    that label sets the new branch's conventional-commit type.
    """
    if body and edit_body:
        raise click.UsageError("--body and --edit are mutually exclusive")
    if edit_body:
        body = open_editor(title)
    number = issue_create(title, type_, body or "", milestone_number)
    click.echo(f"Issue #{number} created.")


@issue.command(name="list")
@click.option(
    "--milestone",
    "milestone_number",
    default=None,
    type=int,
    metavar="NUMBER",
    help="Filter by milestone number.",
)
def list_issues(milestone_number: int | None) -> None:
    """List open issues, grouped by milestone.

    With --milestone, lists only that milestone's issues as a flat list.
    """
    issues = issue_list(milestone_number)
    if not issues:
        click.echo("No open issues.")
        return
    if milestone_number is not None:
        for line in format_issue_lines(issues):
            click.echo(line)
        return
    issues_by_milestone: dict[int | None, list[IssueInfo]] = {}
    headers_by_milestone: dict[int | None, str] = {}
    for issue_info in issues:
        milestone_ref = issue_info.milestone
        milestone_key = milestone_ref.number if milestone_ref is not None else None
        issues_by_milestone.setdefault(milestone_key, []).append(issue_info)
        headers_by_milestone[milestone_key] = (
            f"#{milestone_ref.number} {milestone_ref.title}"
            if milestone_ref is not None
            else "No milestone"
        )
    widths = compute_issue_column_widths(issues)
    is_first_group = True
    for milestone_key in sorted(issues_by_milestone, key=lambda key: (key is None, key or 0)):
        if not is_first_group:
            click.echo()
        is_first_group = False
        click.echo(headers_by_milestone[milestone_key])
        for line in format_issue_lines(
            issues_by_milestone[milestone_key], indent="  ", widths=widths
        ):
            click.echo(line)


def resolve_scope(
    number: int, provided_scope: str | None, milestone_ref: MilestoneRef | None
) -> str:
    """Resolve an issue's branch scope: an explicit --scope, else its milestone's.

    Args:
        number: The issue number, for error messages only.
        provided_scope: The ``--scope`` value passed to ``issue start``, if any.
        milestone_ref: The issue's milestone, or None for a backlog/ad-hoc issue.

    Returns:
        The scope to place in the branch name.

    Raises:
        click.ClickException: If no scope can be resolved — a milestone-less issue
            started without ``--scope``, or a milestone whose description sets none.
    """
    if provided_scope:
        return provided_scope
    if milestone_ref is None:
        raise click.ClickException(
            f"Issue #{number} has no milestone — pass --scope to start it ad hoc"
        )
    scope = milestone_view(milestone_ref.number).scope
    if not scope:
        raise click.ClickException(
            f"Milestone #{milestone_ref.number} has no scope — "
            "its description must start with 'scope: SCOPE'"
        )
    return scope


@issue.command(name="start")
@click.argument("number", type=int)
@click.option(
    "--scope",
    "scope",
    default=None,
    help="Branch scope. Required for a milestone-less issue; overrides the milestone's otherwise.",
)
def start_issue(number: int, scope: str | None) -> None:
    """Start work on an issue: switch to its branch and record the active issue.

    The branch is ``type/scope/N-title-slug`` — the issue's type label and a scope
    (from ``--scope`` or the issue's milestone), plus a slug of the number and title.
    A milestone-less issue therefore needs ``--scope``, which is the ad-hoc path.

    Idempotent: if the issue already has a recorded branch it switches back to it
    (resume) rather than erroring — so re-running ``start`` is safe and needs no
    ``--scope`` the second time, since the scope already lives in the branch name.
    """
    issue_info = issue_view(number)
    fetch_origin()
    recorded_branch = find_branch_for_issue(number)
    if recorded_branch is not None and branch_exists(recorded_branch):
        branch_name = recorded_branch
        resumed = True
        switch_branch(branch_name)
    else:
        branch_scope = resolve_scope(number, scope, issue_info.milestone)
        slug = slugify_title(issue_info.title)
        topic = f"{number}-{slug}" if slug else str(number)
        branch_name = f"{issue_info.type}/{branch_scope}/{topic}"
        resumed = branch_exists(branch_name)
        if resumed:
            switch_branch(branch_name)
        else:
            switch_new_branch(branch_name)
    set_branch_issue(branch_name, number)
    status_words = "Back on" if resumed else "On"
    click.echo(f"{status_words} branch {branch_name}, active issue is #{number}.")
    issue_body = issue_info.body.strip()
    if issue_body:
        click.echo()
        click.echo(issue_body)


@issue.command(name="discard")
@click.argument("number", type=int)
def discard_issue(number: int) -> None:
    """Close an issue as discarded (not planned)."""
    issue_close_not_planned(number)
    click.echo(f"Issue #{number} discarded.")


@issue.command(name="reopen")
@click.argument("number", type=int)
def reopen_issue(number: int) -> None:
    """Reopen a closed issue (e.g. one closed in error)."""
    issue_reopen(number)
    click.echo(f"Issue #{number} reopened.")


@issue.command(name="edit")
@click.argument("number", type=int)
@click.option("--title", default=None, help="New issue title.")
@click.option(
    "-b", "--body", "body", default=None, help="New issue body. Mutually exclusive with -e."
)
@click.option("-e", "--edit", "edit_body", is_flag=True, help="Open $EDITOR for the new body.")
@click.option("--type", "type_", default=None, type=TYPE_CHOICE, help="Change the type label.")
@click.option(
    "--milestone",
    "milestone_number",
    default=None,
    type=int,
    metavar="NUMBER",
    help="Reassign to milestone number.",
)
def edit_issue(
    number: int,
    title: str | None,
    body: str | None,
    edit_body: bool,
    type_: str | None,
    milestone_number: int | None,
) -> None:
    """Edit an issue's title, body, type label, and/or milestone."""
    if body and edit_body:
        raise click.UsageError("--body and --edit are mutually exclusive")
    if edit_body:
        body = open_editor(f"Edit issue #{number}")
    if title is None and body is None and type_ is None and milestone_number is None:
        raise click.UsageError(
            "provide at least one of --title, --body/--edit, --type, --milestone"
        )
    issue_edit(number, title=title, body=body, milestone=milestone_number, type_label=type_)
    click.echo(f"Issue #{number} updated.")
