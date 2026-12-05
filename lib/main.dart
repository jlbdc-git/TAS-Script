import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;

import 'package:flutter/material.dart';

import 'overlay_window.dart';

void main() {
  runApp(const MyApp());
}

// Compact overlay geometry (logical pixels).
const double _kWidth = 300;
const double _kCollapsedHeight = 146;
const double _kExpandedHeight = 250;

const Color _kPanel = Color(0xF0141720);
const Color _kEdge = Color(0x1AFFFFFF);
const Color _kGreen = Color(0xFF4ADE80);
const Color _kAmber = Color(0xFFFBBF24);
const Color _kRed = Color(0xFFF87171);
const Color _kBlue = Color(0xFF60A5FA);
const Color _kDim = Color(0xFF8B94A7);

class MyApp extends StatelessWidget {
  const MyApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Throw a Seed Assistant',
      debugShowCheckedModeBanner: false,
      theme: ThemeData.dark(useMaterial3: true),
      home: const OverlayPanel(),
    );
  }
}

/// Everything the detection engine reports, one field per pipeline stage.
class EngineStatus {
  bool robloxProcess = false;
  List<int> robloxPids = [];

  bool windowFound = false;
  String windowState = 'not_found';
  String? windowTitle;
  int? windowHandle;
  List<int>? windowRect;

  bool captureOk = false;
  String? captureMethod;
  String? captureError;
  String captureState = 'idle';
  bool captureVerified = false;

  // window lock
  bool locked = false;
  int? lockPid;
  int? lockHwnd;
  String? lockTitle;
  bool lockLost = false;
  String? lockLostReason;
  bool foreground = false;
  String inputState = 'waiting';
  String automation = 'stopped';
  int focusWaits = 0;

  bool gameDetected = false;
  double gameScore = 0;
  double gamePrimary = 0;
  double gameSecondary = 0;
  String? gameMarker;

  bool gaugeDetected = false;
  double gaugeScore = 0;
  bool greenZone = false;
  bool barDetected = false;
  double? barT;
  int direction = 0;
  double speed = 0;
  bool opportunity = false;
  int? etaMs;

  bool resultsDetected = false;
  double resultsConfidence = 0;
  double throwAgainScore = 0;
  double goBackScore = 0;

  // automation cycle
  String autoState = 'STOPPED';
  String? autoError;
  int autoStateAgeMs = 0;
  int throwsDone = 0;
  int resultsClicked = 0;
  int duplicateBlocked = 0;
  int lowConfidenceBlocked = 0;
  int clickErrors = 0;
  int? clickLatencyMs;
  bool monitoring = false;

  double fps = 0;
  String? error;

  bool get windowOk => windowFound && windowState == 'ok';

  static EngineStatus fromJson(Map<String, dynamic> j) {
    final s = EngineStatus();
    s.robloxProcess = j['roblox_process'] == true;
    s.robloxPids = (j['roblox_pids'] as List?)?.cast<int>() ?? [];
    s.windowFound = j['window_found'] == true;
    s.windowState = (j['window_state'] ?? 'not_found') as String;
    s.windowTitle = j['window_title'] as String?;
    s.windowHandle = (j['window_handle'] as num?)?.toInt();
    s.windowRect = (j['window_rect'] as List?)?.cast<int>();
    s.captureOk = j['capture_ok'] == true;
    s.captureMethod = j['capture_method'] as String?;
    s.captureError = j['capture_error'] as String?;
    s.captureState = (j['capture_state'] ?? 'idle') as String;
    s.captureVerified = j['capture_verified'] == true;
    s.locked = j['locked'] == true;
    final lock = j['lock'];
    if (lock is Map<String, dynamic>) {
      s.lockPid = (lock['pid'] as num?)?.toInt();
      s.lockHwnd = (lock['hwnd'] as num?)?.toInt();
      s.lockTitle = lock['title'] as String?;
      s.lockLost = lock['lost'] == true;
      s.lockLostReason = lock['lost_reason'] as String?;
    }
    s.foreground = j['foreground'] == true;
    s.inputState = (j['input_state'] ?? 'waiting') as String;
    s.automation = (j['automation'] ?? 'stopped') as String;
    s.gameDetected = j['game_detected'] == true;
    s.gameScore = (j['game_score'] as num?)?.toDouble() ?? 0;
    s.gamePrimary = (j['game_primary'] as num?)?.toDouble() ?? 0;
    s.gameSecondary = (j['game_secondary'] as num?)?.toDouble() ?? 0;
    s.gameMarker = j['game_marker'] as String?;
    s.gaugeDetected = j['gauge_detected'] == true;
    s.gaugeScore = (j['gauge_score'] as num?)?.toDouble() ?? 0;
    s.greenZone = j['green_zone'] == true;
    s.barDetected = j['bar_detected'] == true;
    s.barT = (j['bar_t'] as num?)?.toDouble();
    s.direction = (j['direction'] as num?)?.toInt() ?? 0;
    s.speed = (j['speed'] as num?)?.toDouble() ?? 0;
    s.opportunity = j['opportunity'] == true;
    s.etaMs = (j['eta_ms'] as num?)?.toInt();
    s.resultsDetected = j['results_detected'] == true;
    s.resultsConfidence = (j['results_confidence'] as num?)?.toDouble() ?? 0;
    s.throwAgainScore = (j['throw_again_score'] as num?)?.toDouble() ?? 0;
    s.goBackScore = (j['go_back_score'] as num?)?.toDouble() ?? 0;
    s.monitoring = j['monitoring'] == true;
    final auto = j['auto'];
    if (auto is Map<String, dynamic>) {
      s.autoState = (auto['state'] ?? 'STOPPED') as String;
      s.autoError = auto['error'] as String?;
      s.autoStateAgeMs = (auto['state_age_ms'] as num?)?.toInt() ?? 0;
      s.throwsDone = (auto['throws'] as num?)?.toInt() ?? 0;
      s.resultsClicked = (auto['results_clicked'] as num?)?.toInt() ?? 0;
      s.duplicateBlocked = (auto['duplicate_blocked'] as num?)?.toInt() ?? 0;
      s.lowConfidenceBlocked =
          (auto['low_confidence_blocked'] as num?)?.toInt() ?? 0;
      s.clickErrors = (auto['click_errors'] as num?)?.toInt() ?? 0;
      s.focusWaits = (auto['focus_waits'] as num?)?.toInt() ?? 0;
      s.clickLatencyMs = (auto['click_latency_ms'] as num?)?.toInt();
    }
    s.fps = (j['fps'] as num?)?.toDouble() ?? 0;
    s.error = j['error'] as String?;
    return s;
  }
}

/// Overlay attachment state - deliberately separate from the engine's
/// automation Window Lock.
enum OverlayAttach { free, attached, minimized, closed }

class OverlayPanel extends StatefulWidget {
  const OverlayPanel({super.key});

  @override
  State<OverlayPanel> createState() => _OverlayPanelState();
}

class _OverlayPanelState extends State<OverlayPanel> {
  final OverlayWindow _win = OverlayWindow.instance;

  // ---- engine ----------------------------------------------------------
  Process? _engine;
  StreamSubscription<String>? _stdoutSub;
  StreamSubscription<String>? _stderrSub;
  final List<String> _engineLog = [];
  String? _fatalError;
  String _pythonUsed = '';
  bool _engineReady = false;

  EngineStatus _status = EngineStatus();

  // ---- overlay ---------------------------------------------------------
  int? _own;
  double _dpr = 1;
  bool _overlayLocked = false;
  OverlayAttach _attach = OverlayAttach.free;
  int? _attachHwnd;
  // Position inside the Roblox window as a 0..1 fraction of the space the
  // overlay can move in, so growing/shrinking Roblox keeps it in the same
  // corner instead of drifting.
  Offset? _relFrac;
  bool _expanded = false;
  bool _clickThrough = false;
  double _opacity = 0.92;
  bool _hotkeyWasDown = false;
  bool _hidden = false;

  // ---- user state ------------------------------------------------------
  bool _active = false;
  double _sensitivity = 0.5;
  String? _autoError;
  DateTime _lastStatusAt = DateTime.now();

  Timer? _heartbeat;
  Timer? _follow;

  @override
  void initState() {
    super.initState();
    _startEngine();
    _heartbeat = Timer.periodic(const Duration(milliseconds: 900), (_) {
      if (!mounted) return;
      final age = DateTime.now().difference(_lastStatusAt).inMilliseconds;
      if (_engineReady && age > 2500) {
        setState(() => _status = EngineStatus());
      }
    });
    _follow = Timer.periodic(
        const Duration(milliseconds: 90), (_) => _followTick());
    // Give the engine a moment to present its first frames before the window
    // is moved/resized: doing it mid-startup can leave the Impeller surface
    // without a presenter, which shows up as a blank overlay.
    Timer(const Duration(milliseconds: 1200), _initOverlay);
  }

  @override
  void dispose() {
    _heartbeat?.cancel();
    _follow?.cancel();
    _stopEngine();
    super.dispose();
  }

  // ---------------------------------------------------------------------
  // Overlay window plumbing
  // ---------------------------------------------------------------------

  void _initOverlay() {
    if (!mounted) return;
    _dpr = MediaQuery.of(context).devicePixelRatio;
    _own ??= _win.ownHwnd;
    final own = _own;
    if (own == null) return;
    final w = (_kWidth * _dpr).round();
    final h = ((_expanded ? _kExpandedHeight : _kCollapsedHeight) * _dpr)
        .round();
    // Before Roblox is attached, sit in the top-right corner of the screen.
    final x = math.max(0, _win.screenWidth() - w - 24);
    final y = 24;
    _win.place(own, x, y, w, h);
    _win.setOpacity(own, _opacity);
  }

  /// Applies the window size for the current collapsed/expanded state while
  /// keeping the top-left corner where the user put it.
  void _applySize() {
    final own = _own;
    if (own == null) return;
    final r = _win.rect(own);
    final w = (_kWidth * _dpr).round();
    final h = ((_expanded ? _kExpandedHeight : _kCollapsedHeight) * _dpr)
        .round();
    _win.place(own, r?.left ?? 24, r?.top ?? 24, w, h);
  }

  /// Roblox window the overlay should follow: the automation-locked window
  /// when there is one, otherwise the window the engine is watching.
  int? get _targetHwnd {
    if (_status.locked && _status.lockHwnd != null) return _status.lockHwnd;
    return _status.windowHandle;
  }

  void _followTick() {
    if (!mounted) return;
    _own ??= _win.ownHwnd;
    if (_own == null) return;

    // Ctrl+Alt+O is the reliable way out of click-through mode.
    final hot = _win.hotkeyToggleClickThroughDown();
    if (hot && !_hotkeyWasDown) {
      _setClickThrough(!_clickThrough);
    }
    _hotkeyWasDown = hot;

    if (!_overlayLocked) return;

    final target = _targetHwnd;
    if (target == null) {
      _setAttach(OverlayAttach.free);
      return;
    }
    if (!_win.isWindow(target)) {
      _setAttach(OverlayAttach.closed);
      if (_hidden) {
        _win.show(_own!, true);
        _hidden = false;
      }
      _attachHwnd = null;
      return;
    }
    if (_win.isIconic(target)) {
      _setAttach(OverlayAttach.minimized);
      if (!_hidden) {
        _win.show(_own!, false);
        _hidden = true;
      }
      return;
    }

    final base = _win.rect(target);
    if (base == null) {
      _setAttach(OverlayAttach.closed);
      return;
    }
    if (_hidden) {
      _win.show(_own!, true);
      _hidden = false;
    }
    _attachHwnd = target;
    _setAttach(OverlayAttach.attached);

    final ownRect = _win.rect(_own!);
    final ownW = ownRect?.width ?? (_kWidth * _dpr).round();
    final ownH = ownRect?.height ??
        ((_expanded ? _kExpandedHeight : _kCollapsedHeight) * _dpr).round();

    _relFrac ??= const Offset(1, 0); // top-right corner by default
    final spanX = math.max(0, base.width - ownW);
    final spanY = math.max(0, base.height - ownH);
    final fx = _relFrac!.dx.clamp(0.0, 1.0);
    final fy = _relFrac!.dy.clamp(0.0, 1.0);
    final x = base.left + (fx * spanX).round();
    final y = base.top + (fy * spanY).round();

    if (ownRect == null ||
        ownRect.left != x ||
        ownRect.top != y ||
        ownRect.width != ownW ||
        ownRect.height != ownH) {
      _win.place(_own!, x, y, ownW, ownH);
    }
  }

  void _setAttach(OverlayAttach value) {
    if (_attach == value) return;
    setState(() => _attach = value);
  }

  void _toggleOverlayLock() {
    final target = _targetHwnd;
    setState(() {
      _overlayLocked = !_overlayLocked;
      if (_overlayLocked) {
        _relFrac = null; // re-anchor to the Roblox window
        if (target == null) _attach = OverlayAttach.free;
      } else {
        _attach = OverlayAttach.free;
        _attachHwnd = null;
      }
    });
    if (_overlayLocked && _hidden) {
      final own = _own;
      if (own != null) {
        _win.show(own, true);
        _hidden = false;
      }
    }
    _followTick();
  }

  void _dragBy(Offset delta) {
    final own = _own;
    if (own == null) return;
    final r = _win.rect(own);
    if (r == null) return;
    final nx = r.left + (delta.dx * _dpr).round();
    final ny = r.top + (delta.dy * _dpr).round();
    _win.place(own, nx, ny, r.width, r.height);
    if (_overlayLocked) {
      final base = _win.rect(_attachHwnd);
      if (base != null) {
        final spanX = math.max(1, base.width - r.width);
        final spanY = math.max(1, base.height - r.height);
        _relFrac = Offset(
          ((nx - base.left) / spanX).clamp(0.0, 1.0),
          ((ny - base.top) / spanY).clamp(0.0, 1.0),
        );
      }
    }
  }

  void _setClickThrough(bool enabled) {
    final own = _own;
    if (own == null) return;
    _win.setClickThrough(own, enabled);
    setState(() => _clickThrough = enabled);
  }

  void _setOpacity(double value) {
    final own = _own;
    setState(() => _opacity = value);
    if (own != null) _win.setOpacity(own, value);
  }

  void _toggleExpanded() {
    setState(() => _expanded = !_expanded);
    WidgetsBinding.instance.addPostFrameCallback((_) => _applySize());
  }

  // ---------------------------------------------------------------------
  // Engine process (unchanged behaviour)
  // ---------------------------------------------------------------------

  /// Locate cv_module.py: next to the exe, in the working directory, or in one
  /// of its parents (a Flutter build puts the exe deep inside build/).
  String? _resolveScript() {
    final candidates = <String>[];
    try {
      candidates.add(File(Platform.resolvedExecutable).parent.path);
    } catch (_) {}
    candidates.add(Directory.current.path);

    final roots = List<String>.from(candidates);
    for (final root in roots) {
      var dir = Directory(root);
      for (var i = 0; i < 7; i++) {
        final candidate = File('${dir.path}${Platform.pathSeparator}cv_module.py');
        if (candidate.existsSync()) return candidate.absolute.path;
        final parent = dir.parent;
        if (parent.path == dir.path) break;
        dir = parent;
      }
    }
    return null;
  }

  /// Pick a Python interpreter that actually has the engine's dependencies.
  Future<String?> _resolvePython(String scriptDir) async {
    final names = Platform.isWindows ? ['python', 'py'] : ['python3', 'python'];
    for (final name in names) {
      try {
        final probe = await Process.run(
          name,
          ['-c', 'import cv2, psutil, win32gui, mss; print("ok")'],
          workingDirectory: scriptDir,
          runInShell: false,
        ).timeout(const Duration(seconds: 12));
        if (probe.exitCode == 0 && (probe.stdout as String).contains('ok')) {
          return name;
        }
      } catch (_) {
        continue;
      }
    }
    return null;
  }

  /// The self-contained engine shipped in `engine/` beside the application.
  /// This is what the distributed ZIP uses: no Python on the machine, no
  /// interpreter search, nothing to install.
  String? _resolveBundledEngine() {
    final sep = Platform.pathSeparator;

    // Step 1: Derive project root from exe path (like _resolveScript does).
    // Directory.current is not reliable when the exe is launched from Windows
    // Explorer, so we walk up from the exe's parent looking for cv_module.py
    // or the _build directory, which identifies the project root.
    String? projectRoot;
    try {
      var dir = File(Platform.resolvedExecutable).parent;
      for (var i = 0; i < 7; i++) {
        final cvModule = File('${dir.path}${sep}cv_module.py');
        if (cvModule.existsSync()) {
          projectRoot = dir.path;
          break;
        }
        final parent = dir.parent;
        if (parent.path == dir.path) break;
        dir = parent;
      }
    } catch (_) {}
    // Fallback: use current directory if derivation fails
    projectRoot ??= Directory.current.path;

    // Step 2: Check engine exe next to the project root
    // (for portable ZIP where engine is next to the app exe in _dist/)
    final exeNextToRoot = File('$projectRoot${sep}engine${sep}throw_seed_engine.exe');
    if (exeNextToRoot.existsSync()) return exeNextToRoot.absolute.path;

    // Step 3: Check _build/engine_dist/ from project root (Release build)
    final buildEngine = File('$projectRoot${sep}_build${sep}engine_dist${sep}throw_seed_engine${sep}throw_seed_engine.exe');
    if (buildEngine.existsSync()) return buildEngine.absolute.path;

    // Step 4: Check _dist/Throw_a_Seed_Assistant/engine/ (packaged ZIP)
    final distEngine = File('$projectRoot${sep}_dist${sep}Throw_a_Seed_Assistant${sep}engine${sep}throw_seed_engine.exe');
    if (distEngine.existsSync()) return distEngine.absolute.path;

    return null;
  }

  Future<void> _startEngine() async {
    final bundled = _resolveBundledEngine();
    if (bundled != null) {
      _pythonUsed = 'bundled engine';
      await _launch(bundled, const [], File(bundled).parent.path);
      return;
    }

    // Development fallback: run the script from the project with a Python that
    // has the dependencies.  Never reached by the distributed package.
    final script = _resolveScript();
    if (script == null) {
      setState(() {
        _fatalError = 'Engine missing: engine${Platform.pathSeparator}'
            'throw_seed_engine.exe. Extract the whole ZIP, then run the app.';
      });
      return;
    }
    final scriptDir = File(script).parent.path;

    final python = await _resolvePython(scriptDir);
    if (python == null) {
      setState(() {
        _fatalError = 'Development engine needs Python with cv2, psutil, '
            'mss and pywin32 (or a packaged build).';
      });
      return;
    }
    _pythonUsed = python;
    await _launch(python, ['-u', script], scriptDir);
  }

  /// Starts the engine and wires its line protocol.  `--parent-pid` lets the
  /// engine shut itself down if this app is force-closed, so no orphaned
  /// detection process is ever left behind.
  Future<void> _launch(String exe, List<String> args, String cwd) async {
    try {
      final proc = await Process.start(
        exe,
        ['--parent-pid', '$pid', ...args],
        workingDirectory: cwd,
        runInShell: false,
      );
      _engine = proc;
      _engineReady = true;

      _stdoutSub = proc.stdout
          .transform(utf8.decoder)
          .transform(const LineSplitter())
          .listen(_handleLine);

      _stderrSub = proc.stderr
          .transform(utf8.decoder)
          .transform(const LineSplitter())
          .listen((line) {
        if (line.trim().isEmpty) return;
        setState(() {
          _engineLog.add(line.trim());
          if (_engineLog.length > 40) _engineLog.removeAt(0);
        });
      });

      proc.exitCode.then((code) {
        if (!mounted) return;
        setState(() {
          _engineReady = false;
          _active = false;
          _status = EngineStatus();
          _fatalError = code == 0
              ? null
              : 'The detection engine stopped (exit code $code).';
        });
      });
    } catch (e) {
      setState(() {
        _fatalError = 'Could not start the detection engine: $e';
        _engineReady = false;
      });
    }
  }

  void _handleLine(String line) {
    if (line.trim().isEmpty) return;
    Map<String, dynamic> json;
    try {
      json = jsonDecode(line) as Map<String, dynamic>;
    } catch (_) {
      setState(() {
        _engineLog.add(line);
        if (_engineLog.length > 40) _engineLog.removeAt(0);
      });
      return;
    }
    if (json['type'] != 'status') return;

    final status = EngineStatus.fromJson(json);
    _lastStatusAt = DateTime.now();

    setState(() {
      _status = status;
      // The engine owns the cycle: mirror its truth instead of guessing.
      _active = status.monitoring;
      _autoError = status.autoError;
    });
  }

  void _send(Map<String, dynamic> command) {
    final proc = _engine;
    if (proc == null || !_engineReady) return;
    try {
      proc.stdin.writeln(jsonEncode(command));
    } catch (_) {}
  }

  Future<void> _stopEngine() async {
    _send({'action': 'quit'});
    await Future<void>.delayed(const Duration(milliseconds: 120));
    try {
      _engine?.kill();
    } catch (_) {}
    await _stdoutSub?.cancel();
    await _stderrSub?.cancel();
    _engine = null;
  }

  Future<void> _restartEngine() async {
    await _stopEngine();
    setState(() {
      _fatalError = null;
      _engineReady = false;
      _engineLog.clear();
      _status = EngineStatus();
    });
    await _startEngine();
  }

  Future<void> _quit() async {
    await _stopEngine();
    exit(0);
  }

  // ---------------------------------------------------------------------
  // UI
  // ---------------------------------------------------------------------

  bool get _canActivate =>
      _engineReady &&
      !_status.lockLost &&
      _status.robloxProcess &&
      _status.windowOk &&
      _status.gameDetected;

  bool get _connected => _status.robloxProcess && _status.windowOk;

  String get _blockReason {
    if (!_engineReady) return 'Engine offline';
    if (_status.lockLost) return 'Locked window gone';
    if (!_status.robloxProcess) return 'Roblox not running';
    if (!_status.windowFound) return 'Roblox window not found';
    if (!_status.windowOk) return 'Roblox window ${_status.windowState}';
    if (!_status.gameDetected) return 'Game not recognised';
    return 'Ready';
  }

  String get _stateLabel {
    if (_active) {
      const names = {
        'WAITING_FOR_GAUGE': 'Waiting for gauge',
        'WAITING_FOR_NEXT_GAUGE': 'Waiting for gauge',
        'WAITING_FOR_FOCUS': 'Game not focused',
        'TRACKING_POWER': 'Tracking power',
        'OPTIMAL_TIMING': 'Throwing',
        'THROW_ACTION': 'Throwing',
        'WAITING_FOR_RESULTS': 'Waiting results',
        'RESULTS_DETECTED': 'Results',
        'CLICKING_THROW_AGAIN': 'Throw again',
        'ERROR': 'Error',
      };
      return names[_status.autoState] ?? _status.autoState;
    }
    return _blockReason;
  }

  Color get _stateColour {
    if (!_active) return _connected ? _kDim : _kRed;
    switch (_status.autoState) {
      case 'ERROR':
        return _kRed;
      case 'WAITING_FOR_FOCUS':
        return _kAmber;
      case 'TRACKING_POWER':
        return _kBlue;
      case 'OPTIMAL_TIMING':
      case 'THROW_ACTION':
        return _kGreen;
      case 'RESULTS_DETECTED':
      case 'CLICKING_THROW_AGAIN':
        return _kAmber;
      default:
        return _kDim;
    }
  }

  @override
  Widget build(BuildContext context) {
    _dpr = MediaQuery.of(context).devicePixelRatio;
    return Material(
      color: const Color(0xFF07090D),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(14),
        child: Container(
          decoration: BoxDecoration(
            color: _kPanel,
            borderRadius: BorderRadius.circular(14),
            border: Border.all(color: _kEdge),
          ),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(10, 7, 10, 9),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              mainAxisSize: MainAxisSize.min,
              children: [
                _header(),
                const SizedBox(height: 6),
                _statusChips(),
                const SizedBox(height: 7),
                _stateLine(),
                const SizedBox(height: 8),
                _actions(),
                if (_expanded) ...[
                  const SizedBox(height: 8),
                  _settings(),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _header() {
    return GestureDetector(
      behavior: HitTestBehavior.opaque,
      onPanUpdate: (d) => _dragBy(d.delta),
      child: MouseRegion(
        cursor: SystemMouseCursors.move,
        child: SizedBox(
          height: 22,
          child: Row(
            children: [
              Container(
                width: 9,
                height: 9,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: _connected ? _kGreen : _kRed,
                  boxShadow: _connected
                      ? [
                          BoxShadow(
                              color: _kGreen.withValues(alpha: 0.55),
                              blurRadius: 6)
                        ]
                      : null,
                ),
              ),
              const SizedBox(width: 7),
              const Text(
                'THROW A SEED',
                style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w800,
                  letterSpacing: 1.4,
                  color: Color(0xFFE8ECF4),
                ),
              ),
              const Spacer(),
              _iconTap(
                icon: _expanded ? Icons.expand_less : Icons.tune,
                onTap: _toggleExpanded,
                tooltip: _expanded ? 'Collapse' : 'Settings',
              ),
              const SizedBox(width: 2),
              _iconTap(
                icon: Icons.close,
                onTap: _quit,
                tooltip: 'Quit',
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _iconTap({
    required IconData icon,
    required VoidCallback onTap,
    required String tooltip,
  }) {
    return Tooltip(
      message: tooltip,
      waitDuration: const Duration(milliseconds: 600),
      child: GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTap: onTap,
        child: SizedBox(
          width: 20,
          height: 20,
          child: Icon(icon, size: 14, color: _kDim),
        ),
      ),
    );
  }

  Widget _statusChips() {
    final gameLocked = _status.locked;
    final overlayLabel = switch (_attach) {
      OverlayAttach.attached => 'ATTACHED',
      OverlayAttach.minimized => 'MINIMISED',
      OverlayAttach.closed => 'DETACHED',
      OverlayAttach.free => _overlayLocked ? 'WAITING' : 'FREE',
    };
    final overlayColour = switch (_attach) {
      OverlayAttach.attached => _kGreen,
      OverlayAttach.minimized => _kAmber,
      OverlayAttach.closed => _kRed,
      OverlayAttach.free => _kDim,
    };
    return SizedBox(
      height: 18,
      child: Row(
        children: [
          _chip(_connected ? 'ROBLOX' : 'OFFLINE',
              _connected ? _kGreen : _kRed),
          const SizedBox(width: 4),
          _chip(gameLocked ? 'LOCKED' : 'UNLOCKED',
              gameLocked ? _kBlue : _kDim),
          const SizedBox(width: 4),
          _chip(overlayLabel, overlayColour),
          const Spacer(),
          if (_status.fps > 0)
            Text('${_status.fps.toStringAsFixed(0)}Hz',
                style: const TextStyle(fontSize: 9, color: _kDim)),
        ],
      ),
    );
  }

  Widget _chip(String text, Color colour) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 2),
      decoration: BoxDecoration(
        color: colour.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(4),
        border: Border.all(color: colour.withValues(alpha: 0.35)),
      ),
      child: Text(
        text,
        style: TextStyle(
          fontSize: 8.5,
          fontWeight: FontWeight.w700,
          letterSpacing: 0.7,
          color: colour,
        ),
      ),
    );
  }

  Widget _stateLine() {
    return SizedBox(
      height: 31,
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.end,
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisAlignment: MainAxisAlignment.end,
              children: [
                Text(
                  _stateLabel,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 11,
                    fontWeight: FontWeight.w600,
                    color: _stateColour,
                  ),
                ),
                const SizedBox(height: 1),
                Text(
                  _active
                      ? (_autoError ??
                          '${_status.resultsClicked} again · '
                              '${_status.clickErrors} errors')
                      : (_fatalError ?? 'idle'),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(fontSize: 8.5, color: _kDim),
                ),
              ],
            ),
          ),
          const SizedBox(width: 6),
          Text(
            '${_status.throwsDone}',
            style: const TextStyle(
              fontSize: 20,
              height: 1,
              fontWeight: FontWeight.w700,
              color: Color(0xFFE8ECF4),
            ),
          ),
          const SizedBox(width: 3),
          const Padding(
            padding: EdgeInsets.only(bottom: 2),
            child: Text('THROWS',
                style: TextStyle(fontSize: 8, color: _kDim, letterSpacing: 0.6)),
          ),
        ],
      ),
    );
  }

  Widget _actions() {
    final locked = _status.locked;
    final canLock = _engineReady &&
        !locked &&
        !_status.lockLost &&
        _status.windowFound &&
        _status.windowState != 'minimized';
    return SizedBox(
      height: 30,
      child: Row(
        children: [
          Expanded(
            child: _button(
              label: locked ? 'Unlock' : 'Lock',
              icon: locked ? Icons.lock_open : Icons.lock_outline,
              colour: locked ? _kBlue : const Color(0xFF2A3040),
              onTap: (locked || _status.lockLost)
                  ? () => _send({'action': 'unlock_window'})
                  : (canLock ? () => _send({'action': 'lock_window'}) : null),
            ),
          ),
          const SizedBox(width: 5),
          Expanded(
            child: _button(
              label: _overlayLocked ? 'Pinned' : 'Overlay',
              icon: _overlayLocked ? Icons.push_pin : Icons.push_pin_outlined,
              colour: _overlayLocked
                  ? _kBlue.withValues(alpha: 0.85)
                  : const Color(0xFF2A3040),
              onTap: _toggleOverlayLock,
            ),
          ),
          const SizedBox(width: 5),
          Expanded(
            flex: 2,
            child: _button(
              label: _active ? 'STOP' : 'Activate',
              icon: _active ? Icons.stop_rounded : Icons.play_arrow_rounded,
              colour: _active ? const Color(0xFFB91C1C) : const Color(0xFF15803D),
              onTap: _active
                  ? () {
                      _send({'action': 'stop'});
                      setState(() => _active = false);
                    }
                  : (_canActivate
                      ? () {
                          _send({'action': 'start_monitoring'});
                          setState(() => _active = true);
                        }
                      : null),
            ),
          ),
        ],
      ),
    );
  }

  Widget _button({
    required String label,
    required IconData icon,
    required Color colour,
    required VoidCallback? onTap,
  }) {
    final enabled = onTap != null;
    return Opacity(
      opacity: enabled ? 1 : 0.45,
      child: GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTap: onTap,
        child: Container(
          height: 30,
          alignment: Alignment.center,
          decoration: BoxDecoration(
            color: colour,
            borderRadius: BorderRadius.circular(7),
          ),
          child: Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Icon(icon, size: 12, color: Colors.white),
              const SizedBox(width: 4),
              Flexible(
                child: Text(
                  label,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 10.5,
                    fontWeight: FontWeight.w700,
                    color: Colors.white,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _settings() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _sliderRow('Opacity', _opacity, 0.35, 1.0, (v) => _setOpacity(v)),
        const SizedBox(height: 4),
        SizedBox(
          height: 22,
          child: Row(
            children: [
              const Text('Click-through',
                  style: TextStyle(fontSize: 9.5, color: Color(0xFFB9C2D4))),
              const SizedBox(width: 6),
              GestureDetector(
                onTap: () => _setClickThrough(!_clickThrough),
                child: Container(
                  width: 30,
                  height: 16,
                  padding: const EdgeInsets.all(2),
                  decoration: BoxDecoration(
                    color: _clickThrough
                        ? _kAmber.withValues(alpha: 0.85)
                        : const Color(0xFF2A3040),
                    borderRadius: BorderRadius.circular(8),
                  ),
                  child: AnimatedAlign(
                    duration: const Duration(milliseconds: 120),
                    alignment: _clickThrough
                        ? Alignment.centerRight
                        : Alignment.centerLeft,
                    child: Container(
                      width: 12,
                      height: 12,
                      decoration: const BoxDecoration(
                        color: Colors.white,
                        shape: BoxShape.circle,
                      ),
                    ),
                  ),
                ),
              ),
              const Spacer(),
              Text(
                _clickThrough ? 'Ctrl+Alt+O to release' : 'pass clicks to game',
                style: const TextStyle(fontSize: 8, color: _kDim),
              ),
            ],
          ),
        ),
        const SizedBox(height: 4),
        _sliderRow('Sensitivity', _sensitivity, 0, 1, (v) {
          setState(() => _sensitivity = v);
          _send({'action': 'set_sensitivity', 'value': v});
        }),
        const SizedBox(height: 4),
        SizedBox(
          height: 18,
          child: Row(
            children: [
              Expanded(
                child: Text(
                  _fatalError ??
                      '${_engineReady ? _pythonUsed : 'engine off'} · '
                          '${_status.captureMethod ?? 'no capture'}',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 8,
                    color: _fatalError == null ? _kDim : _kRed,
                  ),
                ),
              ),
              _iconTap(
                icon: Icons.refresh,
                onTap: _restartEngine,
                tooltip: 'Restart engine',
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _sliderRow(
    String label,
    double value,
    double min,
    double max,
    ValueChanged<double> onChanged,
  ) {
    return SizedBox(
      height: 22,
      child: Row(
        children: [
          SizedBox(
            width: 58,
            child: Text(label,
                style:
                    const TextStyle(fontSize: 9.5, color: Color(0xFFB9C2D4))),
          ),
          Expanded(
            child: SliderTheme(
              data: SliderThemeData(
                trackHeight: 2,
                thumbShape: const RoundSliderThumbShape(enabledThumbRadius: 5),
                overlayShape: SliderComponentShape.noOverlay,
                activeTrackColor: _kBlue,
                inactiveTrackColor: const Color(0xFF2A3040),
                thumbColor: Colors.white,
              ),
              child: Slider(
                value: value,
                min: min,
                max: max,
                onChanged: onChanged,
              ),
            ),
          ),
          SizedBox(
            width: 26,
            child: Text(
              value.toStringAsFixed(2),
              textAlign: TextAlign.right,
              style: const TextStyle(fontSize: 8.5, color: _kDim),
            ),
          ),
        ],
      ),
    );
  }
}
