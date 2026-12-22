#include <windows.h>
#include <stdio.h>
#include <string.h>

static int file_exists(const char* path) {
    DWORD attr = GetFileAttributesA(path);
    return (attr != INVALID_FILE_ATTRIBUTES && !(attr & FILE_ATTRIBUTE_DIRECTORY));
}

static int run_and_wait(const char* cmd, const char* work_dir, int hide_window, DWORD* exit_code) {
    STARTUPINFOA si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    if (hide_window) {
        si.dwFlags = STARTF_USESHOWWINDOW;
        si.wShowWindow = SW_HIDE;
    }
    ZeroMemory(&pi, sizeof(pi));

    char cmd_buf[2048];
    snprintf(cmd_buf, sizeof(cmd_buf), "%s", cmd);

    DWORD flags = hide_window ? CREATE_NO_WINDOW : 0;
    if (!CreateProcessA(NULL, cmd_buf, NULL, NULL, FALSE, flags, NULL, work_dir, &si, &pi)) {
        return 0;
    }

    WaitForSingleObject(pi.hProcess, INFINITE);
    if (exit_code) {
        GetExitCodeProcess(pi.hProcess, exit_code);
    }
    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);
    return 1;
}

static int find_system_python(char* out_path, size_t out_size) {
    // 1) Prefer known real Python install over WindowsApps store stub
    const char* known[] = {
        "C:\\Users\\anirb\\AppData\\Local\\Python\\bin\\python.exe",
        "C:\\Python313\\python.exe",
        "C:\\Python312\\python.exe",
        "C:\\Python311\\python.exe",
        "C:\\Python310\\python.exe",
    };
    for (size_t i = 0; i < sizeof(known) / sizeof(known[0]); ++i) {
        if (file_exists(known[i])) {
            snprintf(out_path, out_size, "%s", known[i]);
            return 1;
        }
    }

    // 2) Check PATH, but reject the Microsoft Store WindowsApps stub
    char path_buf[MAX_PATH];
    if (SearchPathA(NULL, "python.exe", NULL, MAX_PATH, path_buf, NULL) > 0) {
        if (strstr(path_buf, "WindowsApps") == NULL && file_exists(path_buf)) {
            snprintf(out_path, out_size, "%s", path_buf);
            return 1;
        }
    }

    // 3) Fallback to py.exe launcher if installed
    if (SearchPathA(NULL, "py.exe", NULL, MAX_PATH, path_buf, NULL) > 0) {
        snprintf(out_path, out_size, "%s", path_buf);
        return 1;
    }

    return 0;
}

int WINAPI WinMain(HINSTANCE hInst, HINSTANCE hPrev, LPSTR lpCmd, int nShow) {
    (void)hInst; (void)hPrev; (void)lpCmd; (void)nShow;

    char current_dir[MAX_PATH];
    GetModuleFileNameA(NULL, current_dir, MAX_PATH);
    char* last_slash = strrchr(current_dir, '\\');
    if (last_slash) *last_slash = '\0';

    char gui_script[MAX_PATH];
    char core_script[MAX_PATH];
    snprintf(gui_script, sizeof(gui_script), "%s\\app_gui.py", current_dir);
    snprintf(core_script, sizeof(core_script), "%s\\video_to_number_video.py", current_dir);

    if (!file_exists(gui_script) || !file_exists(core_script)) {
        MessageBoxA(NULL,
            "Required scripts (app_gui.py / video_to_number_video.py) were not found in this folder.",
            "Number Video Studio - Setup Error", MB_ICONERROR);
        return 1;
    }

    // 1) Ensure local venv exists
    char venv_dir[MAX_PATH];
    char venv_python[MAX_PATH];
    snprintf(venv_dir, sizeof(venv_dir), "%s\\venv", current_dir);
    snprintf(venv_python, sizeof(venv_python), "%s\\venv\\Scripts\\python.exe", current_dir);

    if (!file_exists(venv_python)) {
        char sys_python[MAX_PATH];
        if (!find_system_python(sys_python, sizeof(sys_python))) {
            MessageBoxA(NULL,
                "Python was not found on PATH and local venv is missing.\nPlease install Python 3.10+ and re-run.",
                "Number Video Studio - Setup Error", MB_ICONERROR);
            return 1;
        }

        char venv_cmd[2048];
        snprintf(venv_cmd, sizeof(venv_cmd), "\"%s\" -m venv \"%s\"", sys_python, venv_dir);
        DWORD ec = 1;
        if (!run_and_wait(venv_cmd, current_dir, 1, &ec) || ec != 0 || !file_exists(venv_python)) {
            MessageBoxA(NULL,
                "Failed to create virtual environment (venv).",
                "Number Video Studio - Setup Error", MB_ICONERROR);
            return 1;
        }
    }

    // 2) Verify required packages (cv2, numpy, PIL) are installed; install if missing
    char check_cmd[2048];
    snprintf(check_cmd, sizeof(check_cmd), "\"%s\" -c \"import cv2, numpy, PIL\"", venv_python);
    DWORD check_ec = 1;
    if (!run_and_wait(check_cmd, current_dir, 1, &check_ec) || check_ec != 0) {
        char pip_cmd[2048];
        snprintf(pip_cmd, sizeof(pip_cmd),
            "\"%s\" -m pip install --upgrade pip opencv-python numpy pillow", venv_python);
        DWORD pip_ec = 1;
        if (!run_and_wait(pip_cmd, current_dir, 0, &pip_ec) || pip_ec != 0) {
            MessageBoxA(NULL,
                "Failed to install required Python packages (opencv-python, numpy, pillow).\nCheck your internet connection and try again.",
                "Number Video Studio - Setup Error", MB_ICONERROR);
            return 1;
        }
    }

    // 3) Launch app_gui.py without a console window
    char launch_cmd[2048];
    snprintf(launch_cmd, sizeof(launch_cmd), "\"%s\" \"%s\"", venv_python, gui_script);

    STARTUPINFOA si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    si.dwFlags = STARTF_USESHOWWINDOW;
    si.wShowWindow = SW_HIDE;
    ZeroMemory(&pi, sizeof(pi));

    if (!CreateProcessA(NULL, launch_cmd, NULL, NULL, FALSE, CREATE_NO_WINDOW, NULL, current_dir, &si, &pi)) {
        MessageBoxA(NULL,
            "Failed to launch Number Video Studio (app_gui.py).",
            "Number Video Studio - Launch Error", MB_ICONERROR);
        return 1;
    }

    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);
    return 0;
}
