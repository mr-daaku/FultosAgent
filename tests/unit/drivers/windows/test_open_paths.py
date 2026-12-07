from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch

from fultos.drivers.windows import open_paths, start_menu


def test_named_app_matches_process_and_prefers_foreground() -> None:
    windows = [(10, "Visual Studio Code"), (20, "Project A"), (30, "Project B")]
    processes = ["msedge.exe", "code.exe", "code.exe"]
    with (patch.object(start_menu.win_api, "list_windows", return_value=windows),
          patch.object(start_menu.win_api, "foreground_window", return_value=30),
          patch.object(start_menu, "_process_name", side_effect=processes)):
        assert start_menu.open_windows("vs code") == [(30, "Project B"), (20, "Project A")]


def test_folder_lookup_compares_path_instead_of_window_title() -> None:
    def folder(hwnd: int, path: str) -> SimpleNamespace:
        return SimpleNamespace(HWND=hwnd, Document=SimpleNamespace(
            Folder=SimpleNamespace(Self=SimpleNamespace(Path=path)),
        ))

    windows = [(10, "Downloads"), (20, "Downloads")]
    shell = SimpleNamespace(Windows=lambda: [folder(10, r"C:\First\Downloads"),
                                             folder(20, r"C:\Second\Downloads")])
    with (patch.object(open_paths.win_api, "list_windows", return_value=windows),
          patch.object(open_paths.uia_walk, "automation_thread", nullcontext),
          patch("win32com.client.Dispatch", return_value=shell)):
        assert open_paths.find(r"c:\second\downloads", folder=True) == (20, "Downloads")


def test_executable_lookup_uses_exact_path() -> None:
    windows = [(10, "Tool"), (20, "Tool")]
    paths = {10: r"C:\Old\tool.exe", 20: r"C:\Current\tool.exe"}
    with (patch.object(open_paths.win_api, "list_windows", return_value=windows),
          patch.object(open_paths.win_api, "foreground_window", return_value=10),
          patch.object(open_paths.win_state, "window_pid", side_effect=lambda hwnd: hwnd),
          patch.object(open_paths.psutil, "Process", side_effect=lambda pid: SimpleNamespace(
              exe=lambda: paths[pid],
          ))):
        assert open_paths.find(r"c:\current\tool.exe", folder=False) == (20, "Tool")
