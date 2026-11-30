// Thin Win32 bridge for the overlay window.
//
// The window itself is created in windows/runner/win32_window.cpp with the
// overlay styles (WS_POPUP + WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW |
// WS_EX_TOPMOST | WS_EX_LAYERED). This file only needs to read the Roblox
// window geometry and move/resize the assistant's own window, so it talks to
// user32.dll directly through dart:ffi and needs no extra package.
import 'dart:ffi';
import 'dart:typed_data';

final class _NativeRect extends Struct {
  @Int32()
  external int left;
  @Int32()
  external int top;
  @Int32()
  external int right;
  @Int32()
  external int bottom;
}

class WindowRect {
  const WindowRect(this.left, this.top, this.width, this.height);

  final int left;
  final int top;
  final int width;
  final int height;

  int get right => left + width;
  int get bottom => top + height;

  bool sameAs(WindowRect? other) =>
      other != null &&
      other.left == left &&
      other.top == top &&
      other.width == width &&
      other.height == height;

  @override
  String toString() => 'WindowRect($left, $top, ${width}x$height)';
}

/// The title the runner gives the assistant window (windows/runner/main.cpp).
const String kOverlayWindowTitle = 'throw_a_seed_assistant';

const int _swpNoZOrder = 0x0004;
const int _swpNoActivate = 0x0010;
const int _gwlExStyle = -20;
const int _wsExTransparent = 0x00000020;
const int _swpHide = 0;
const int _swpShowNoActivate = 4;

class OverlayWindow {
  OverlayWindow._() {
    final user32 = DynamicLibrary.open('user32.dll');
    final kernel32 = DynamicLibrary.open('kernel32.dll');
    // malloc/free for the few structs we pass down to Win32.
    final msvcrt = DynamicLibrary.open('msvcrt.dll');

    _malloc = msvcrt.lookupFunction<Pointer<Void> Function(IntPtr),
        Pointer<Void> Function(int)>('malloc');

    _getWindowRect = user32.lookupFunction<
        Int32 Function(IntPtr, Pointer<_NativeRect>),
        int Function(int, Pointer<_NativeRect>)>('GetWindowRect');
    _isWindow = user32.lookupFunction<Int32 Function(IntPtr),
        int Function(int)>('IsWindow');
    _isWindowVisible = user32.lookupFunction<Int32 Function(IntPtr),
        int Function(int)>('IsWindowVisible');
    _isIconic = user32.lookupFunction<Int32 Function(IntPtr),
        int Function(int)>('IsIconic');
    _showWindow = user32.lookupFunction<Int32 Function(IntPtr, Int32),
        int Function(int, int)>('ShowWindow');
    _setWindowPos = user32.lookupFunction<
        Int32 Function(IntPtr, IntPtr, Int32, Int32, Int32, Int32, Uint32),
        int Function(
            int, int, int, int, int, int, int)>('SetWindowPos');
    _setLayeredWindowAttributes = user32.lookupFunction<
        Int32 Function(IntPtr, Uint32, Uint8, Uint32),
        int Function(int, int, int, int)>('SetLayeredWindowAttributes');
    _getWindowLongPtr = user32.lookupFunction<IntPtr Function(IntPtr, Int32),
        int Function(int, int)>('GetWindowLongPtrW');
    _setWindowLongPtr =
        user32.lookupFunction<IntPtr Function(IntPtr, Int32, IntPtr),
            int Function(int, int, int)>('SetWindowLongPtrW');
    _findWindow = user32.lookupFunction<IntPtr Function(IntPtr, Pointer<Uint16>),
        int Function(int, Pointer<Uint16>)>('FindWindowW');
    _getWindowThreadProcessId = user32.lookupFunction<
        Uint32 Function(IntPtr, Pointer<Uint32>),
        int Function(int, Pointer<Uint32>)>('GetWindowThreadProcessId');
    _getAsyncKeyState = user32.lookupFunction<Int16 Function(Int32),
        int Function(int)>('GetAsyncKeyState');
    _getSystemMetrics = user32.lookupFunction<Int32 Function(Int32),
        int Function(int)>('GetSystemMetrics');

    _getCurrentProcessId = kernel32.lookupFunction<Uint32 Function(),
        int Function()>('GetCurrentProcessId');

    _rectPtr = _malloc(sizeOf<_NativeRect>()).cast<_NativeRect>();
    _pidPtr = _malloc(sizeOf<Uint32>()).cast<Uint32>();
  }

  static final OverlayWindow instance = OverlayWindow._();

  late final Pointer<Void> Function(int) _malloc;
  late final int Function(int, Pointer<_NativeRect>) _getWindowRect;
  late final int Function(int) _isWindow;
  late final int Function(int) _isWindowVisible;
  late final int Function(int) _isIconic;
  late final int Function(int, int) _showWindow;
  late final int Function(int, int, int, int, int, int, int) _setWindowPos;
  late final int Function(int, int, int, int) _setLayeredWindowAttributes;
  late final int Function(int, int) _getWindowLongPtr;
  late final int Function(int, int, int) _setWindowLongPtr;
  late final int Function(int, Pointer<Uint16>) _findWindow;
  late final int Function(int, Pointer<Uint32>) _getWindowThreadProcessId;
  late final int Function(int) _getAsyncKeyState;
  late final int Function(int) _getSystemMetrics;
  late final int Function() _getCurrentProcessId;

  late final Pointer<_NativeRect> _rectPtr;
  late final Pointer<Uint32> _pidPtr;

  int? _ownHwnd;
  Pointer<Uint16>? _titlePtr;

  // ---- assistant window ---------------------------------------------------

  /// The assistant's own top-level window, located by its title and verified
  /// against this process id so a second instance can never be moved.
  int? get ownHwnd => _ownHwnd ??= _findOwn();

  int? _findOwn() {
    final title = _titlePtr ??= _utf16(kOverlayWindowTitle);
    final hwnd = _findWindow(0, title);
    if (hwnd == 0) return null;
    _getWindowThreadProcessId(hwnd, _pidPtr);
    if (_pidPtr.value != _getCurrentProcessId()) return null;
    return hwnd;
  }

  WindowRect? rect(int? hwnd) {
    if (hwnd == null || hwnd == 0) return null;
    if (_getWindowRect(hwnd, _rectPtr) == 0) return null;
    final r = _rectPtr.ref;
    return WindowRect(r.left, r.top, r.right - r.left, r.bottom - r.top);
  }

  bool isWindow(int? hwnd) => hwnd != null && hwnd != 0 && _isWindow(hwnd) != 0;

  bool isIconic(int? hwnd) => hwnd != null && hwnd != 0 && _isIconic(hwnd) != 0;

  bool isVisible(int? hwnd) =>
      hwnd != null && hwnd != 0 && _isWindowVisible(hwnd) != 0;

  /// Moves/resizes the assistant window without activating it and keeps it
  /// topmost. Callers only invoke this when the geometry actually changed.
  void place(int hwnd, int x, int y, int width, int height) {
    _setWindowPos(hwnd, -1 /* HWND_TOPMOST */, x, y, width, height,
        _swpNoActivate | _swpNoZOrder);
  }

  void show(int hwnd, bool visible) {
    _showWindow(hwnd, visible ? _swpShowNoActivate : _swpHide);
  }

  /// 0.0 - 1.0 applied to the whole window (LWA_ALPHA).
  void setOpacity(int hwnd, double opacity) {
    final alpha = (opacity.clamp(0.15, 1.0) * 255).round();
    _setLayeredWindowAttributes(hwnd, 0, alpha, 0x00000002 /* LWA_ALPHA */);
  }

  bool get clickThroughEnabled => _clickThrough;
  bool _clickThrough = false;

  /// Makes the overlay ignore the mouse so clicks fall through to the game.
  /// Toggled back with the Ctrl+Alt+O global hotkey.
  void setClickThrough(int hwnd, bool enabled) {
    final style = _getWindowLongPtr(hwnd, _gwlExStyle);
    final updated = enabled
        ? (style | _wsExTransparent)
        : (style & ~_wsExTransparent);
    if (updated != style) {
      _setWindowLongPtr(hwnd, _gwlExStyle, updated);
    }
    _clickThrough = enabled;
  }

  /// Ctrl+Alt+O, polled with GetAsyncKeyState so it works even while the
  /// overlay is click-through (no window focus is required).
  bool hotkeyToggleClickThroughDown() {
    const vkControl = 0x11;
    const vkMenu = 0x12;
    const vkO = 0x4F;
    final ctrl = _getAsyncKeyState(vkControl) & 0x8000;
    final alt = _getAsyncKeyState(vkMenu) & 0x8000;
    final o = _getAsyncKeyState(vkO) & 0x8000;
    return ctrl != 0 && alt != 0 && o != 0;
  }

  int screenWidth() => _getSystemMetrics(0); // SM_CXSCREEN
  int screenHeight() => _getSystemMetrics(1); // SM_CYSCREEN

  Pointer<Uint16> _utf16(String value) {
    final units = Uint16List.fromList([...value.codeUnits, 0]);
    final ptr = _malloc(units.length * 2).cast<Uint16>();
    ptr.asTypedList(units.length).setRange(0, units.length, units);
    return ptr;
  }
}
