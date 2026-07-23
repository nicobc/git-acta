from collections.abc import Callable

import pytest
from click.testing import CliRunner
from pytest_subprocess import FakeProcess

from acta.cli import main
from acta.git.branch import TYPES, get_current_branch, switch_main, switch_new_branch
from acta.git.state import get_branch_issue, set_branch_issue
from acta.github.label import TYPE_COLORS

FAKE_REPO = "test-owner/test-repo"
MILESTONE_API = f"repos/{FAKE_REPO}/milestones"
ISSUE_FIELDS = "number,title,labels,milestone"
ISSUE_VIEW_FIELDS = "number,title,labels,milestone,body"


@pytest.fixture
def register_issue_create(fp: FakeProcess) -> Callable[..., None]:
    def _register(
        title: str = "Add login",
        body: str = "",
        stdout: str = f"https://github.com/{FAKE_REPO}/issues/1",
    ) -> None:
        fp.register(  # pyright: ignore[reportUnknownMemberType]
            [
                "gh",
                "issue",
                "create",
                "--title",
                title,
                "--body",
                body,
                "--repo",
                FAKE_REPO,
                "--label",
                "type: feat",
            ],
            stdout=stdout,
        )

    return _register


@pytest.mark.usefixtures("git_repo_with_github_remote")
def test_creates_issue(runner: CliRunner, register_issue_create: Callable[..., None]) -> None:
    register_issue_create()
    result = runner.invoke(main, ["issue", "new", "Add login", "--type", "feat"])
    assert result.exit_code == 0, result.output
    assert result.output == "Issue #1 created.\n"


@pytest.mark.usefixtures("git_repo_with_github_remote")
def test_creates_issue_with_body(
    runner: CliRunner, register_issue_create: Callable[..., None]
) -> None:
    register_issue_create(body="Login via SSO.")
    result = runner.invoke(
        main, ["issue", "new", "Add login", "-b", "Login via SSO.", "--type", "feat"]
    )
    assert result.exit_code == 0, result.output
    assert result.output == "Issue #1 created.\n"


@pytest.mark.usefixtures("git_repo_with_github_remote")
def test_auto_creates_labels_when_missing(runner: CliRunner, fp: FakeProcess) -> None:
    create_args = [
        "gh",
        "issue",
        "create",
        "--title",
        "Add login",
        "--body",
        "",
        "--repo",
        FAKE_REPO,
        "--label",
        "type: feat",
    ]
    fp.register(create_args, returncode=1)  # pyright: ignore[reportUnknownMemberType]
    for type_ in TYPES:
        color = TYPE_COLORS.get(type_, "ededed")
        fp.register(  # pyright: ignore[reportUnknownMemberType]
            [
                "gh",
                "label",
                "create",
                f"type: {type_}",
                "--color",
                color,
                "--force",
                "--repo",
                FAKE_REPO,
            ],
        )
    fp.register(  # pyright: ignore[reportUnknownMemberType]
        create_args,
        stdout=f"https://github.com/{FAKE_REPO}/issues/1",
    )
    result = runner.invoke(main, ["issue", "new", "Add login", "--type", "feat"])
    assert result.exit_code == 0, result.output
    assert result.output == "Issue #1 created.\n"


@pytest.mark.usefixtures("git_repo_with_github_remote")
def test_creates_issue_with_milestone(runner: CliRunner, fp: FakeProcess) -> None:
    fp.register(  # pyright: ignore[reportUnknownMemberType]
        ["gh", "api", f"{MILESTONE_API}/1"],
        stdout=(
            '{"number": 1, "title": "Foundation", "description": "scope: foundation",'
            ' "open_issues": 0, "state": "open"}'
        ),
    )
    fp.register(  # pyright: ignore[reportUnknownMemberType]
        [
            "gh",
            "issue",
            "create",
            "--title",
            "Add login",
            "--body",
            "",
            "--repo",
            FAKE_REPO,
            "--label",
            "type: feat",
            "--milestone",
            "Foundation",
        ],
        stdout=f"https://github.com/{FAKE_REPO}/issues/2",
    )
    result = runner.invoke(
        main, ["issue", "new", "Add login", "--type", "feat", "--milestone", "1"]
    )
    assert result.exit_code == 0, result.output
    assert result.output == "Issue #2 created.\n"


@pytest.mark.usefixtures("git_repo_with_github_remote")
def test_lists_issues_grouped_by_milestone(runner: CliRunner, fp: FakeProcess) -> None:
    fp.register(  # pyright: ignore[reportUnknownMemberType]
        ["gh", "issue", "list", "--repo", FAKE_REPO, "--json", ISSUE_FIELDS, "--state", "open"],
        stdout=(
            "["
            '{"number": 4, "title": "Auth", "labels": [{"name": "type: feat"}],'
            ' "milestone": {"number": 1, "title": "Foundation"}},'
            '{"number": 3, "title": "Data model", "labels": [{"name": "type: chore"}],'
            ' "milestone": {"number": 1, "title": "Foundation"}},'
            '{"number": 6, "title": "Portfolio", "labels": [{"name": "type: feat"}],'
            ' "milestone": {"number": 2, "title": "Portfolio"}},'
            '{"number": 9, "title": "Backlog item", "labels": [{"name": "type: feat"}],'
            ' "milestone": null}'
            "]"
        ),
    )
    result = runner.invoke(main, ["issue", "list"])
    assert result.exit_code == 0, result.output
    assert result.output == (
        "#1 Foundation\n"
        "  #3  chore  Data model\n"
        "  #4  feat   Auth\n"
        "\n"
        "#2 Portfolio\n"
        "  #6  feat   Portfolio\n"
        "\n"
        "No milestone\n"
        "  #9  feat   Backlog item\n"
    )


@pytest.mark.usefixtures("git_repo_with_github_remote")
def test_lists_issues_filtered_is_flat(runner: CliRunner, fp: FakeProcess) -> None:
    fp.register(  # pyright: ignore[reportUnknownMemberType]
        [
            "gh",
            "issue",
            "list",
            "--repo",
            FAKE_REPO,
            "--json",
            ISSUE_FIELDS,
            "--state",
            "open",
            "--milestone",
            "1",
        ],
        stdout=(
            "["
            '{"number": 4, "title": "Auth", "labels": [{"name": "type: feat"}],'
            ' "milestone": {"number": 1, "title": "Foundation"}},'
            '{"number": 3, "title": "Data model", "labels": [{"name": "type: chore"}],'
            ' "milestone": {"number": 1, "title": "Foundation"}}'
            "]"
        ),
    )
    result = runner.invoke(main, ["issue", "list", "--milestone", "1"])
    assert result.exit_code == 0, result.output
    assert result.output == "#3  chore  Data model\n#4  feat   Auth\n"


@pytest.mark.usefixtures("git_repo_with_github_remote")
def test_lists_no_issues(runner: CliRunner, fp: FakeProcess) -> None:
    fp.register(  # pyright: ignore[reportUnknownMemberType]
        ["gh", "issue", "list", "--repo", FAKE_REPO, "--json", ISSUE_FIELDS, "--state", "open"],
        stdout="[]",
    )
    result = runner.invoke(main, ["issue", "list"])
    assert result.exit_code == 0, result.output
    assert result.output == "No open issues.\n"


class TestIssueStart:
    ISSUE_JSON = (
        '{"number": 1, "title": "Add login", "labels": [{"name": "type: feat"}],'
        ' "milestone": {"number": 1, "title": "Auth System"},'
        ' "body": "## Description\\nLogin form with magic link."}'
    )
    MILESTONE_JSON = (
        '{"number": 1, "title": "Auth System", "description": "scope: auth",'
        ' "open_issues": 1, "state": "open"}'
    )

    @pytest.fixture(autouse=True)
    def _setup(self, fp: FakeProcess) -> None:
        fp.register(  # pyright: ignore[reportUnknownMemberType]
            ["gh", "issue", "view", "1", "--repo", FAKE_REPO, "--json", ISSUE_VIEW_FIELDS],
            stdout=self.ISSUE_JSON,
        )
        fp.register(  # pyright: ignore[reportUnknownMemberType]
            ["gh", "api", f"{MILESTONE_API}/1"],
            stdout=self.MILESTONE_JSON,
        )

    @pytest.mark.usefixtures("git_repo_with_github_remote")
    def test_creates_branch_and_records_active_issue(self, runner: CliRunner) -> None:
        result = runner.invoke(main, ["issue", "start", "1"])
        assert result.exit_code == 0, result.output
        assert result.output == (
            "On branch feat/auth/1-add-login, active issue is #1.\n"
            "\n"
            "## Description\nLogin form with magic link.\n"
        )
        assert get_current_branch() == "feat/auth/1-add-login"
        assert get_branch_issue("feat/auth/1-add-login") == 1

    @pytest.mark.usefixtures("git_repo_with_github_remote")
    def test_resumes_existing_branch(self, runner: CliRunner) -> None:
        switch_new_branch("feat/auth/1-add-login")
        switch_main()
        result = runner.invoke(main, ["issue", "start", "1"])
        assert result.exit_code == 0, result.output
        assert result.output == (
            "Back on branch feat/auth/1-add-login, active issue is #1.\n"
            "\n"
            "## Description\nLogin form with magic link.\n"
        )
        assert get_current_branch() == "feat/auth/1-add-login"
        assert get_branch_issue("feat/auth/1-add-login") == 1

    @pytest.mark.usefixtures("git_repo_with_github_remote")
    def test_omits_body_block_when_empty(self, runner: CliRunner, fp: FakeProcess) -> None:
        fp.register(  # pyright: ignore[reportUnknownMemberType]
            ["gh", "issue", "view", "5", "--repo", FAKE_REPO, "--json", ISSUE_VIEW_FIELDS],
            stdout=(
                '{"number": 5, "title": "Terse", "labels": [{"name": "type: feat"}],'
                ' "milestone": {"number": 1, "title": "Auth System"}, "body": ""}'
            ),
        )
        result = runner.invoke(main, ["issue", "start", "5"])
        assert result.exit_code == 0, result.output
        assert result.output == "On branch feat/auth/5-terse, active issue is #5.\n"

    NO_MILESTONE_ISSUE_JSON = (
        '{"number": 2, "title": "No milestone",'
        ' "labels": [{"name": "type: feat"}], "milestone": null, "body": ""}'
    )

    def _register_no_milestone_issue(self, fp: FakeProcess) -> None:
        fp.register(  # pyright: ignore[reportUnknownMemberType]
            ["gh", "issue", "view", "2", "--repo", FAKE_REPO, "--json", ISSUE_VIEW_FIELDS],
            stdout=self.NO_MILESTONE_ISSUE_JSON,
        )

    @pytest.mark.usefixtures("git_repo_with_github_remote")
    def test_fails_without_milestone_or_scope(self, runner: CliRunner, fp: FakeProcess) -> None:
        self._register_no_milestone_issue(fp)
        result = runner.invoke(main, ["issue", "start", "2"])
        assert result.exit_code == 1
        assert result.output == (
            "Error: Issue #2 has no milestone — pass --scope to start it ad hoc\n"
        )

    @pytest.mark.usefixtures("git_repo_with_github_remote")
    def test_starts_ad_hoc_issue_with_scope(self, runner: CliRunner, fp: FakeProcess) -> None:
        self._register_no_milestone_issue(fp)
        result = runner.invoke(main, ["issue", "start", "2", "--scope", "pwa-auth"])
        assert result.exit_code == 0, result.output
        assert result.output == "On branch feat/pwa-auth/2-no-milestone, active issue is #2.\n"
        assert get_current_branch() == "feat/pwa-auth/2-no-milestone"
        assert get_branch_issue("feat/pwa-auth/2-no-milestone") == 2

    @pytest.mark.usefixtures("git_repo_with_github_remote")
    def test_scope_overrides_milestone(self, runner: CliRunner) -> None:
        result = runner.invoke(main, ["issue", "start", "1", "--scope", "hotfix"])
        assert result.exit_code == 0, result.output
        assert get_current_branch() == "feat/hotfix/1-add-login"

    @pytest.mark.usefixtures("git_repo_with_github_remote")
    def test_resumes_ad_hoc_issue_without_scope(self, runner: CliRunner, fp: FakeProcess) -> None:
        self._register_no_milestone_issue(fp)
        switch_new_branch("feat/pwa-auth/2-no-milestone")
        switch_main()
        set_branch_issue("feat/pwa-auth/2-no-milestone", 2)
        result = runner.invoke(main, ["issue", "start", "2"])
        assert result.exit_code == 0, result.output
        assert result.output == "Back on branch feat/pwa-auth/2-no-milestone, active issue is #2.\n"
        assert get_current_branch() == "feat/pwa-auth/2-no-milestone"

    @pytest.mark.usefixtures("git_repo_with_github_remote")
    def test_fails_without_scope(self, runner: CliRunner, fp: FakeProcess) -> None:
        fp.register(  # pyright: ignore[reportUnknownMemberType]
            ["gh", "issue", "view", "3", "--repo", FAKE_REPO, "--json", ISSUE_VIEW_FIELDS],
            stdout=(
                '{"number": 3, "title": "No scope issue",'
                ' "labels": [{"name": "type: feat"}],'
                ' "milestone": {"number": 2, "title": "No Scope"}, "body": ""}'
            ),
        )
        fp.register(  # pyright: ignore[reportUnknownMemberType]
            ["gh", "api", f"{MILESTONE_API}/2"],
            stdout=(
                '{"number": 2, "title": "No Scope",'
                ' "description": "", "open_issues": 1, "state": "open"}'
            ),
        )
        result = runner.invoke(main, ["issue", "start", "3"])
        assert result.exit_code == 1
        assert result.output == (
            "Error: Milestone #2 has no scope — its description must start with 'scope: SCOPE'\n"
        )

    @pytest.mark.usefixtures("git_repo_with_github_remote")
    def test_fails_without_type_label(self, runner: CliRunner, fp: FakeProcess) -> None:
        fp.register(  # pyright: ignore[reportUnknownMemberType]
            ["gh", "issue", "view", "4", "--repo", FAKE_REPO, "--json", ISSUE_VIEW_FIELDS],
            stdout=(
                '{"number": 4, "title": "Unlabeled",'
                ' "labels": [],'
                ' "milestone": {"number": 1, "title": "Auth System"}, "body": ""}'
            ),
        )
        result = runner.invoke(main, ["issue", "start", "4"])
        assert result.exit_code == 1
        assert result.output == (
            "Error: Issue #4 has no type label — assign a 'type: TYPE' label on GitHub\n"
        )


@pytest.mark.usefixtures("git_repo_with_github_remote")
def test_discards_issue(runner: CliRunner, fp: FakeProcess) -> None:
    fp.register(  # pyright: ignore[reportUnknownMemberType]
        ["gh", "issue", "close", "1", "--reason", "not planned", "--repo", FAKE_REPO],
    )
    result = runner.invoke(main, ["issue", "discard", "1"])
    assert result.exit_code == 0, result.output
    assert result.output == "Issue #1 discarded.\n"


@pytest.mark.usefixtures("git_repo_with_github_remote")
def test_reopens_issue(runner: CliRunner, fp: FakeProcess) -> None:
    fp.register(  # pyright: ignore[reportUnknownMemberType]
        ["gh", "issue", "reopen", "1", "--repo", FAKE_REPO],
    )
    result = runner.invoke(main, ["issue", "reopen", "1"])
    assert result.exit_code == 0, result.output
    assert result.output == "Issue #1 reopened.\n"


@pytest.mark.usefixtures("git_repo_with_github_remote")
def test_edits_issue_title(runner: CliRunner, fp: FakeProcess) -> None:
    fp.register(  # pyright: ignore[reportUnknownMemberType]
        ["gh", "issue", "edit", "1", "--repo", FAKE_REPO, "--title", "New title"],
    )
    result = runner.invoke(main, ["issue", "edit", "1", "--title", "New title"])
    assert result.exit_code == 0, result.output
    assert result.output == "Issue #1 updated.\n"


@pytest.mark.usefixtures("git_repo_with_github_remote")
def test_edits_issue_milestone_by_title(runner: CliRunner, fp: FakeProcess) -> None:
    fp.register(  # pyright: ignore[reportUnknownMemberType]
        ["gh", "api", f"{MILESTONE_API}/2"],
        stdout=(
            '{"number": 2, "title": "Projects", "description": "scope: projects",'
            ' "open_issues": 0, "state": "open"}'
        ),
    )
    fp.register(  # pyright: ignore[reportUnknownMemberType]
        ["gh", "issue", "edit", "1", "--repo", FAKE_REPO, "--milestone", "Projects"],
    )
    result = runner.invoke(main, ["issue", "edit", "1", "--milestone", "2"])
    assert result.exit_code == 0, result.output
    assert result.output == "Issue #1 updated.\n"


@pytest.mark.usefixtures("git_repo_with_github_remote")
def test_edits_issue_type_swaps_label(runner: CliRunner, fp: FakeProcess) -> None:
    fp.register(  # pyright: ignore[reportUnknownMemberType]
        ["gh", "issue", "view", "1", "--repo", FAKE_REPO, "--json", ISSUE_VIEW_FIELDS],
        stdout=(
            '{"number": 1, "title": "Add login", "labels": [{"name": "type: feat"}],'
            ' "milestone": null, "body": ""}'
        ),
    )
    fp.register(  # pyright: ignore[reportUnknownMemberType]
        [
            "gh",
            "issue",
            "edit",
            "1",
            "--repo",
            FAKE_REPO,
            "--remove-label",
            "type: feat",
            "--add-label",
            "type: fix",
        ],
    )
    result = runner.invoke(main, ["issue", "edit", "1", "--type", "fix"])
    assert result.exit_code == 0, result.output
    assert result.output == "Issue #1 updated.\n"


@pytest.mark.usefixtures("git_repo_with_github_remote")
def test_edits_issue_body_with_unchanged_type_keeps_label(
    runner: CliRunner, fp: FakeProcess
) -> None:
    # Re-passing the current type alongside a body edit must NOT touch the label:
    # a --remove-label + --add-label of the same label nets to gh dropping it.
    fp.register(  # pyright: ignore[reportUnknownMemberType]
        ["gh", "issue", "view", "1", "--repo", FAKE_REPO, "--json", ISSUE_VIEW_FIELDS],
        stdout=(
            '{"number": 1, "title": "Add login", "labels": [{"name": "type: feat"}],'
            ' "milestone": null, "body": ""}'
        ),
    )
    fp.register(  # pyright: ignore[reportUnknownMemberType]
        ["gh", "issue", "edit", "1", "--repo", FAKE_REPO, "--body", "New body"],
    )
    result = runner.invoke(main, ["issue", "edit", "1", "--type", "feat", "-b", "New body"])
    assert result.exit_code == 0, result.output
    assert result.output == "Issue #1 updated.\n"


@pytest.mark.usefixtures("git_repo_with_github_remote")
def test_edits_type_on_unlabelled_issue_adds_without_removing(
    runner: CliRunner, fp: FakeProcess
) -> None:
    # An issue with no type label: --type adds one (no remove to net it away).
    fp.register(  # pyright: ignore[reportUnknownMemberType]
        ["gh", "issue", "view", "1", "--repo", FAKE_REPO, "--json", ISSUE_VIEW_FIELDS],
        stdout=('{"number": 1, "title": "Add login", "labels": [], "milestone": null, "body": ""}'),
    )
    fp.register(  # pyright: ignore[reportUnknownMemberType]
        ["gh", "issue", "edit", "1", "--repo", FAKE_REPO, "--add-label", "type: feat"],
    )
    result = runner.invoke(main, ["issue", "edit", "1", "--type", "feat"])
    assert result.exit_code == 0, result.output
    assert result.output == "Issue #1 updated.\n"


@pytest.mark.usefixtures("git_repo_with_github_remote")
def test_issue_edit_requires_a_field(runner: CliRunner) -> None:
    result = runner.invoke(main, ["issue", "edit", "1"])
    assert result.exit_code == 2
    assert result.output == (
        "Usage: main issue edit [OPTIONS] NUMBER\n"
        "Try 'main issue edit --help' for help.\n"
        "\n"
        "Error: provide at least one of --title, --body/--edit, --type, --milestone\n"
    )
