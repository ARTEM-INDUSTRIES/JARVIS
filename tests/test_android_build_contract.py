"""Run the Android build contract as part of normal pytest discovery."""
from pathlib import Path
from runpy import run_path


def test_android_build_contract():
    contract = Path(__file__).with_name("check_android_build_contract.py")
    run_path(str(contract), run_name="__main__")
