#include <flutter/dart_project.h>
#include <flutter/flutter_view_controller.h>
#include <windows.h>

#include "flutter_window.h"
#include "utils.h"

int APIENTRY wWinMain(_In_ HINSTANCE instance, _In_opt_ HINSTANCE prev,
                      _In_ wchar_t *command_line, _In_ int show_command) {
  // Attach to console when present (e.g., 'flutter run') or create a
  // new console when running with a debugger.
  if (!::AttachConsole(ATTACH_PARENT_PROCESS) && ::IsDebuggerPresent()) {
    CreateAndAttachConsole();
  }

  // One panel per desktop: a second copy would spawn a second detection
  // engine, and two engines clicking the same game is a conflict.  The mutex
  // is released by the OS when this process ends, so a crash never blocks a
  // later start.
  HANDLE single_instance =
      ::CreateMutexW(nullptr, TRUE, L"Local\\ThrowASeedAssistant.SingleInstance");
  if (single_instance == nullptr || ::GetLastError() == ERROR_ALREADY_EXISTS) {
    HWND existing = ::FindWindowW(L"FLUTTER_RUNNER_WIN32_WINDOW",
                                 L"throw_a_seed_assistant");
    if (existing != nullptr) {
      ::SetWindowPos(existing, HWND_TOP, 0, 0, 0, 0,
                     SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
    }
    return EXIT_SUCCESS;
  }

  // Initialize COM, so that it is available for use in the library and/or
  // plugins.
  ::CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);

  flutter::DartProject project(L"data");

  std::vector<std::string> command_line_arguments =
      GetCommandLineArguments();

  project.set_dart_entrypoint_arguments(std::move(command_line_arguments));

  FlutterWindow window(project);
  // Compact overlay footprint; the Dart layer resizes this when the settings
  // section is expanded and repositions it relative to the Roblox window.
  Win32Window::Point origin(24, 24);
  Win32Window::Size size(300, 152);
  if (!window.Create(L"throw_a_seed_assistant", origin, size)) {
    return EXIT_FAILURE;
  }
  // Do NOT show here. Showing before Flutter has painted its first frame
  // exposes the unpainted (white) client area of this layered window and is
  // the source of the startup white flash. The window is shown by
  // FlutterWindow::OnCreate's SetNextFrameCallback, i.e. only after the first
  // frame has been rendered. ForceRedraw() there guarantees that callback
  // fires even when the first frame would otherwise be skipped.
  window.SetQuitOnClose(true);

  ::MSG msg;
  while (::GetMessage(&msg, nullptr, 0, 0)) {
    ::TranslateMessage(&msg);
    ::DispatchMessage(&msg);
  }

  ::CoUninitialize();
  return EXIT_SUCCESS;
}
