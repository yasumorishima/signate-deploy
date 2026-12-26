"""Tests for init-repo command."""

import json
import os
import subprocess
import sys
import textwrap

import pytest
from click.testing import CliRunner
from signate_deploy.cli import main
from signate_deploy.commands.init_repo import SUBMIT_WORKFLOW


def test_init_repo_creates_workflows(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(main, ["init-repo"])
    assert result.exit_code == 0
    assert (tmp_path / ".github" / "workflows" / "signate-submit.yml").exists()
    assert (tmp_path / ".github" / "workflows" / "signate-download.yml").exists()


def test_init_repo_creates_gitignore(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(main, ["init-repo"])
    assert result.exit_code == 0
    assert (tmp_path / ".gitignore").exists()
    content = (tmp_path / ".gitignore").read_text()
    assert "signate-deploy" in content


def test_init_repo_appends_to_existing_gitignore(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".gitignore").write_text("*.pyc\n")
    runner = CliRunner()
    result = runner.invoke(main, ["init-repo"])
    assert result.exit_code == 0
    content = (tmp_path / ".gitignore").read_text()
    assert "*.pyc" in content
    assert "signate-deploy" in content


def test_init_repo_skip_existing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    runner.invoke(main, ["init-repo"])
    result = runner.invoke(main, ["init-repo"])
    assert result.exit_code == 0
    assert "Skip" in result.output


def test_init_repo_force_overwrite(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    runner.invoke(main, ["init-repo"])
    result = runner.invoke(main, ["init-repo", "--force"])
    assert result.exit_code == 0
    assert "Skip" not in result.output


def _submit_step_script():
    """The Python program inside the Submit step of the generated workflow."""
    step = SUBMIT_WORKFLOW.split("- name: Submit\n", 1)[1].split("- name:", 1)[0]
    body = step.split("<<'EOF'\n", 1)[1].split("EOF\n", 1)[0]
    return textwrap.dedent(body.rstrip(" "))


@pytest.mark.parametrize("memo", ["Baseline v1", 'LightGBM "v2" $HOME `x`'])
def test_submit_step_calls_signate_with_its_real_options(tmp_path, memo):
    """signate submit takes the file as --path; a positional argument is refused."""
    comp = tmp_path / "my-comp"
    comp.mkdir()
    (comp / "signate-config.json").write_text(json.dumps({"task_key": "abc123"}))
    (comp / "submission.csv").write_text("id,y\n1,0\n")
    fake = tmp_path / "bin" / "signate"
    fake.parent.mkdir()
    fake.write_text(
        f"#!{sys.executable}\n"
        "import argparse, json\n"
        "p = argparse.ArgumentParser()\n"
        "s = p.add_subparsers(dest='cmd').add_parser('submit')\n"
        "s.add_argument('--task_key', required=True)\n"
        "s.add_argument('--path', required=True)\n"
        "s.add_argument('--memo')\n"
        "print(json.dumps(vars(p.parse_args())))\n"
    )
    fake.chmod(0o755)

    env = {**os.environ, "PATH": f"{fake.parent}{os.pathsep}{os.environ['PATH']}",
           "COMPETITION_DIR": "my-comp", "MEMO": memo}
    out = subprocess.run([sys.executable, "-c", _submit_step_script()], cwd=tmp_path, env=env,
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == {
        "cmd": "submit", "task_key": "abc123", "path": "my-comp/submission.csv", "memo": memo}


@pytest.mark.skipif(sys.version_info < (3, 10), reason="EncodingWarning is new in 3.10")
@pytest.mark.parametrize("args", [["init-repo"], ["init-repo", "--force"], ["init", "comp", "--task-key", "k"]])
def test_generated_files_do_not_depend_on_the_system_encoding(tmp_path, args):
    """On Japanese Windows the default is cp932, and a script written that way does not run on Actions."""
    (tmp_path / ".gitignore").write_bytes("# \u65e5\u672c\u8a9e\n".encode("cp932"))
    code = ("import warnings; from signate_deploy.cli import main; "
            "warnings.simplefilter('error', EncodingWarning); main(%r)" % (args,))
    out = subprocess.run([sys.executable, "-X", "warn_default_encoding", "-c", code],
                         cwd=tmp_path, capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 0, out.stderr
