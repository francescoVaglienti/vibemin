from __future__ import annotations

import os
import shlex
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest


def run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=root, check=True, capture_output=True, text=True)


def python_command(*args: str) -> str:
    command = [sys.executable, *args]
    return subprocess.list2cmdline(command) if os.name == "nt" else shlex.join(command)


def vibemin_command() -> list[str]:
    executable = os.environ.get("VIBEMIN_EXECUTABLE")
    return [str(Path(executable).resolve())] if executable else [sys.executable, "-m", "vibemin"]


def invoke_vibemin(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return run(root, *vibemin_command(), *args)


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    run(tmp_path, "git", "init", "--quiet")
    run(tmp_path, "git", "config", "user.email", "test@example.com")
    run(tmp_path, "git", "config", "user.name", "Test")
    (tmp_path / "answer.py").write_text("def answer():\n    return 1\n")
    (tmp_path / "verify.py").write_text("from answer import answer\nassert answer() == 2\n")
    run(tmp_path, "git", "add", ".")
    run(tmp_path, "git", "commit", "--quiet", "-m", "base")
    return tmp_path


def test_cli_minimizes_a_real_repository(repository: Path) -> None:
    (repository / "answer.py").write_bytes(
        b"def answer():\r\n"
        b"    # Needless AI narration.\r\n"
        b"    unused = 40\r\n"
        b"    result = 2\r\n"
        b"    return result\r\n"
    )

    result = invoke_vibemin(repository, "--subtract", "--check", python_command("verify.py"))

    assert "Removed" in result.stdout
    assert (repository / "answer.py").read_bytes() == (
        b"def answer():\r\n    result = 2\r\n    return result\r\n"
    )
    run(repository, sys.executable, "verify.py")


def test_a_renamed_file_leaves_its_old_path_in_no_candidate(repository: Path) -> None:
    kept = "".join(f"CONSTANT_{index} = {index}\n" for index in range(20))
    (repository / "answer.py").write_text(kept + "def answer():\n    return 1\n")
    (repository / "verify.py").write_text(
        "import os\nfrom solution import answer\n"
        "assert not os.path.exists('answer.py')\nassert answer() == 2\n"
    )
    run(repository, "git", "commit", "--quiet", "-am", "grow")
    run(repository, "git", "mv", "answer.py", "solution.py")
    (repository / "solution.py").write_text(kept + "def answer():\n    unused = 40\n    return 2\n")
    run(repository, "git", "commit", "--quiet", "-am", "feature")

    invoke_vibemin(
        repository, "--subtract", "--feature-base", "HEAD~1", "--check", python_command("verify.py")
    )

    assert "unused" not in (repository / "solution.py").read_text()
    assert not (repository / "answer.py").exists()


def test_cli_keeps_tests_locks_and_visuals_as_fixed_context(repository: Path) -> None:
    (repository / "answer.py").write_text("def answer():\n    noise = 9\n    return 2\n")
    (repository / "tests").mkdir()
    (repository / "tests/test_answer.py").write_text("assert True\n")
    (repository / "package-lock.json").write_text('{"lockfileVersion": 3}\n')
    (repository / "screen.css").write_text(".button { color: blue; }\n")

    result = invoke_vibemin(repository, "--subtract", "--check", python_command("verify.py"))

    assert "Protected as fixed context:" in result.stdout
    assert "tests/test_answer.py (test)" in result.stdout
    assert "package-lock.json (dependency manifest or lockfile)" in result.stdout
    assert "screen.css (visual asset or stylesheet)" in result.stdout
    assert (repository / "answer.py").read_text() == "def answer():\n    return 2\n"
    assert (repository / "tests/test_answer.py").read_text() == "assert True\n"
    assert (repository / "package-lock.json").is_file()
    assert (repository / "screen.css").is_file()


LOOPED_ANSWER = (
    "def answer():\n    total = 0\n"
    "    for step in (1, 1):\n        total += step\n    return total\n"
)


def write_answer_command(value: int) -> str:
    source = f"def answer():\n    return {value}\n"
    return python_command("-c", f"import pathlib; pathlib.Path('answer.py').write_text({source!r})")


def invoke_rewrite(repository: Path, value: int, accept: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            *vibemin_command(),
            *("--rewrite", write_answer_command(value)),
            *("--accept", accept),
            *("--check", python_command("-B", "-c", "import answer")),
        ],
        cwd=repository,
        capture_output=True,
        text=True,
    )


def rewrite_ref(repository: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "show", "refs/vibemin/rewrite:answer.py"],
        cwd=repository,
        capture_output=True,
        text=True,
    )


def test_rewrite_keeps_a_smaller_passing_version_without_touching_the_checkout(
    repository: Path,
) -> None:
    (repository / "answer.py").write_text(LOOPED_ANSWER)

    result = invoke_rewrite(repository, 2, python_command("-B", "verify.py"))

    assert "Rewrite passes with 2 diff units instead of 5" in result.stdout
    assert rewrite_ref(repository).stdout == "def answer():\n    return 2\n"
    assert (repository / "answer.py").read_text() == LOOPED_ANSWER


def test_rewrite_that_fails_acceptance_is_not_kept(repository: Path) -> None:
    (repository / "answer.py").write_text(LOOPED_ANSWER)

    result = invoke_rewrite(repository, 3, python_command("-B", "verify.py"))

    assert "Rewrite rejected" in result.stdout
    assert rewrite_ref(repository).returncode != 0


def test_rewrite_refuses_acceptance_that_already_passes_on_the_baseline(repository: Path) -> None:
    (repository / "answer.py").write_text(LOOPED_ANSWER)

    result = invoke_rewrite(repository, 2, python_command("-B", "-c", "import answer"))

    assert result.returncode == 2
    assert "does not test the feature" in result.stderr
    assert rewrite_ref(repository).returncode != 0


@pytest.mark.skipif(os.name == "nt", reason="POSIX executable on PATH")
def test_rewrite_is_the_default_and_hands_the_agent_the_acceptance_and_check_commands(
    repository: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    (repository / "answer.py").write_text(LOOPED_ANSWER)
    tools = tmp_path_factory.mktemp("tools")
    agent = tools / "claude"
    agent.write_text(
        f"#!/bin/sh\nprintf '%s' \"$*\" > {shlex.quote(str(tools / 'prompt'))}\n"
        "printf 'def answer():\\n    return 2\\n' > answer.py\n"
    )
    agent.chmod(0o755)
    accept = python_command("-B", "verify.py")
    check = python_command("-B", "-c", "import answer")

    result = subprocess.run(
        [*vibemin_command(), "--accept", accept, "--check", check],
        cwd=repository,
        capture_output=True,
        text=True,
        env={**os.environ, "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}"},
    )

    assert "Rewrite passes" in result.stdout
    assert rewrite_ref(repository).stdout == "def answer():\n    return 2\n"
    prompt = (tools / "prompt").read_text()
    assert accept in prompt
    assert check in prompt


@pytest.mark.skipif(os.name == "nt", reason="POSIX pipes")
def test_a_command_that_reads_stdin_does_not_wait_for_input(repository: Path) -> None:
    (repository / "answer.py").write_text(LOOPED_ANSWER)
    source = "def answer():\n    return 2\n"
    reads_stdin = python_command(
        "-c",
        f"import pathlib, sys; sys.stdin.read(); pathlib.Path('answer.py').write_text({source!r})",
    )
    process = subprocess.Popen(
        [
            *vibemin_command(),
            *("--rewrite", reads_stdin),
            *("--accept", python_command("-B", "verify.py")),
            *("--check", python_command("-B", "-c", "import answer")),
        ],
        cwd=repository,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        assert process.wait(timeout=30) == 0
    finally:
        process.kill()
        process.stdin.close()

    assert rewrite_ref(repository).stdout == source


@pytest.mark.skipif(os.name == "nt", reason="POSIX signal semantics")
def test_sigterm_leaves_no_sandbox_and_does_not_touch_the_checkout(repository: Path) -> None:
    proposed = "def answer():\n    noise = 40\n    return 2\n"
    (repository / "answer.py").write_text(proposed)
    process = subprocess.Popen(
        [
            *vibemin_command(),
            "--subtract",
            "--check",
            python_command("-c", "import time; time.sleep(30)"),
        ],
        cwd=repository,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    def worktrees() -> list[str]:
        output = run(repository, "git", "worktree", "list", "--porcelain").stdout
        return [
            line.removeprefix("worktree ")
            for line in output.splitlines()
            if line.startswith("worktree ")
        ]

    deadline = time.monotonic() + 10
    while len(worktrees()) < 2 and time.monotonic() < deadline:
        time.sleep(0.1)
    sandboxes = [path for path in worktrees() if path != str(repository)]
    assert len(sandboxes) == 1
    process.send_signal(signal.SIGTERM)
    _stdout, stderr = process.communicate(timeout=10)

    assert process.returncode == 130
    assert "interrupted" in stderr
    assert (repository / "answer.py").read_text() == proposed
    assert worktrees() == [str(repository)]
    assert not Path(sandboxes[0]).exists()


@pytest.mark.selfhost
def test_vibemin_can_minimize_itself(tmp_path: Path) -> None:
    source = Path(__file__).resolve().parents[1]
    checkout = tmp_path / "vibemin"
    run(tmp_path, "git", "clone", "--quiet", "--local", str(source), str(checkout))
    run(checkout, "git", "config", "user.email", "test@example.com")
    run(checkout, "git", "config", "user.name", "Test")
    module = checkout / "vibemin/__init__.py"
    original = module.read_text()
    module.write_text(original + "\nSELF_TEST_NOISE = None\n")

    result = invoke_vibemin(
        checkout,
        "--subtract",
        "--check",
        python_command("-m", "pytest", "-q", "tests/test_reducer.py"),
    )

    assert "Removed" in result.stdout
    assert module.read_text() == original
