import os
import shutil
import subprocess
import sys

import pytest

import veilkit
from veilkit.cli import main


def test_package_version():
    assert veilkit.__version__ == "0.1.0"


def test_main_version(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == "veilkit 0.1.0"


def test_module_entry_point_version():
    result = subprocess.run(
        [sys.executable, "-m", "veilkit", "--version"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == "veilkit 0.1.0"


def test_no_command_prints_help_and_fails(capsys):
    assert main([]) == 2
    assert "usage: veilkit" in capsys.readouterr().err


def test_console_script_version():
    script = shutil.which("veilkit", path=os.path.dirname(sys.executable)) or shutil.which(
        "veilkit"
    )
    if script is None:
        pytest.skip("veilkit console script not installed")
    result = subprocess.run([script, "--version"], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "veilkit 0.1.0"
