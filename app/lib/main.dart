import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:record/record.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'wol.dart';

const voice = MethodChannel('pc_remote/voice');

void main() => runApp(MaterialApp(
      title: 'PC Remote',
      theme: ThemeData(colorSchemeSeed: Colors.blue, brightness: Brightness.dark),
      home: const Home(),
    ));

class Home extends StatefulWidget {
  const Home({super.key});
  @override
  State<Home> createState() => _HomeState();
}

class _HomeState extends State<Home> {
  late final AppLifecycleListener _lifecycle;
  SharedPreferences? _prefs;
  String? _mode;
  String _message = '';
  bool _busy = false;
  Timer? _cancelTimer;
  AudioRecorder? _recorder; // non-null while listening
  Timer? _listenTimer;
  bool _handsFree = false;

  String get _phrase => _prefs?.getString('phrase') ?? 'hey computer';

  String get _address => _prefs?.getString('address') ?? '';
  String get _pin => _prefs?.getString('pin') ?? '';
  Api get _api => Api(_address, _pin);

  @override
  void initState() {
    super.initState();
    _lifecycle = AppLifecycleListener(onResume: _wake, onHide: _discard);
    SharedPreferences.getInstance().then((prefs) {
      _prefs = prefs;
      _wake();
    });
  }

  @override
  void dispose() {
    _lifecycle.dispose();
    _cancelTimer?.cancel();
    _discard();
    super.dispose();
  }

  /// Runs the voice icon's action if there is one, otherwise refreshes.
  Future<void> _wake() async {
    if (_prefs == null || _recorder != null) return;
    await _prefs!.reload(); // the notification's Stop button changes a setting
    final action = await voice.invokeMethod<String>('takeAction');
    if (!mounted) return;
    if (_address.isEmpty || _pin.isEmpty) return _settings();
    // Android may have closed the listener; opening the app brings it back.
    var listening = await voice.invokeMethod<bool>('isListening') ?? false;
    if (!listening && (_prefs!.getBool('handsFree') ?? false)) {
      await voice.invokeMethod('startListening');
      listening = true;
    }
    if (!mounted) return;
    setState(() => _handsFree = listening);
    if (action == 'voice') return _listen();
    await (action == null ? _refresh() : _send(action));
  }

  Future<void> _refresh() async {
    try {
      final status = await _api.call('status');
      // Remember how to switch the PC on, for when it can't be asked.
      final wake = status['wake'] as Map<String, dynamic>?;
      if (wake != null) {
        await _prefs!.setString('mac', wake['mac'] as String);
        await _prefs!.setString('broadcast', wake['broadcast'] as String);
      }
      if (!mounted) return;
      setState(() {
        _mode = status['mode'] as String?;
        _message = 'Connected to ${status['pc']}';
      });
    } on ApiError catch (e) {
      if (mounted) setState(() => _message = e.message);
    }
  }

  Future<void> _setHandsFree(bool on) async {
    if (on) {
      final recorder = AudioRecorder();
      final allowed = await recorder.hasPermission();
      await recorder.dispose();
      if (!allowed) {
        setState(() => _message = 'Allow microphone access to use hands-free.');
        return;
      }
    }
    await _prefs!.setBool('handsFree', on);
    await voice.invokeMethod(on ? 'startListening' : 'stopListening');
    if (mounted) setState(() => _handsFree = on);
  }

  /// Starts listening, or stops and sends what was said.
  Future<void> _listen() async {
    if (_recorder != null) return _finishListening();
    if (_busy) return;
    if (_handsFree) {
      // The listener already holds the microphone, so let it take the command.
      await voice.invokeMethod('captureNow');
      setState(() => _message = 'Speak after the beep');
      return;
    }
    final recorder = AudioRecorder();
    _recorder = recorder;
    try {
      if (!await recorder.hasPermission()) {
        throw ApiError('Allow microphone access to use voice commands.');
      }
      await recorder.start(
        const RecordConfig(
            encoder: AudioEncoder.wav, sampleRate: 16000, numChannels: 1),
        path: '${Directory.systemTemp.path}/command.wav',
      );
      if (!mounted || _recorder != recorder) return;
      _listenTimer = Timer(const Duration(seconds: 5), _finishListening);
      HapticFeedback.vibrate();
      setState(() => _message = 'Listening… tap again when done');
    } catch (e) {
      _discard();
      if (mounted) {
        setState(() => _message =
            e is ApiError ? e.message : "Couldn't use the microphone.");
      }
    }
  }

  void _discard() {
    _listenTimer?.cancel();
    final recorder = _recorder;
    _recorder = null;
    recorder?.cancel().whenComplete(recorder.dispose);
  }

  Future<void> _finishListening() async {
    _listenTimer?.cancel();
    final recorder = _recorder;
    if (recorder == null) return;
    _recorder = null;
    setState(() {
      _busy = true;
      _message = 'Thinking…';
    });
    try {
      final path = await recorder.stop();
      if (path == null) throw ApiError('Nothing was recorded.');
      final file = File(path);
      final audio = await file.readAsBytes();
      await file.delete();
      final reply = await _api.voice(audio);
      if (!mounted) return;
      final action = reply['action'] as String;
      final heard = 'Heard: "${reply['text']}"';
      if (action == 'none') {
        setState(() => _message = '$heard\nNo matching command.');
      } else {
        await _done(action, reply);
        if (mounted) setState(() => _message = '$heard\n$_message');
      }
    } on ApiError catch (e) {
      if (mounted) setState(() => _message = e.message);
    } finally {
      await recorder.dispose();
      if (mounted) setState(() => _busy = false);
    }
  }

  /// Updates the screen after the PC has carried out an action.
  Future<void> _done(String action, Map<String, dynamic> reply) async {
    if (!mounted) return;
    if (action == 'shutdown' || action == 'restart') {
      final delay = reply['delay'] as int;
      _cancelTimer?.cancel();
      _cancelTimer = Timer(Duration(seconds: delay), () => setState(() {}));
      final doing = action == 'restart' ? 'Restarting' : 'Shutting down';
      setState(() => _message = '$doing in $delay seconds');
    } else if (action == 'lock') {
      setState(() => _message = 'PC locked');
    } else if (action == 'cancel') {
      _cancelTimer?.cancel();
      setState(() => _message = 'Cancelled');
    } else {
      await Future<void>.delayed(const Duration(milliseconds: 1500));
      await _refresh();
    }
  }

  Future<void> _turnOn() async {
    final mac = _prefs?.getString('mac');
    if (mac == null) {
      setState(() => _message = 'Connect once while the PC is on first.');
      return;
    }
    try {
      await wakeOnLan(
          mac, [_prefs!.getString('broadcast') ?? '255.255.255.255']);
    } catch (_) {
      if (mounted) {
        setState(() => _message = "Couldn't send. Are you on home Wi-Fi?");
      }
      return;
    }
    if (mounted) setState(() => _message = 'Wake signal sent. Waiting for the PC…');
    for (var i = 0; i < 30; i++) {
      await Future<void>.delayed(const Duration(seconds: 3));
      if (!mounted) return;
      try {
        await _api.call('status');
        return _refresh();
      } on ApiError {
        // Still starting up.
      }
    }
    setState(() => _message =
        "No answer yet. If the PC is on, sign in to Windows on it.");
  }

  Future<void> _send(String action) async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _message = 'Sending…';
    });
    try {
      await _done(action, await _api.call(action, post: true));
    } on ApiError catch (e) {
      if (mounted) setState(() => _message = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// Asks first, then sends 'shutdown' or 'restart'.
  Future<void> _confirm(String action, String question, String yesLabel) async {
    final yes = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(question),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: const Text('No')),
          FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: Text(yesLabel)),
        ],
      ),
    );
    if (yes == true) await _send(action);
  }

  /// Opens the PC's dashboard in the phone's browser, which asks for the PIN once.
  Future<void> _dashboard() async {
    if (_address.isEmpty) return _settings();
    try {
      await voice.invokeMethod('openUrl', 'http://$_address/dashboard');
    } on PlatformException {
      if (mounted) setState(() => _message = "Couldn't open a browser.");
    }
  }

  Future<void> _settings() async {
    final address = TextEditingController(text: _address);
    final pin = TextEditingController(text: _pin);
    final phrase = TextEditingController(text: _phrase);
    final save = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Connect to your PC'),
        content: Column(mainAxisSize: MainAxisSize.min, children: [
          TextField(
              controller: address,
              decoration: const InputDecoration(
                  labelText: 'Address', hintText: '192.168.1.10:8765')),
          TextField(
              controller: pin,
              keyboardType: TextInputType.number,
              decoration: const InputDecoration(labelText: 'PIN')),
          TextField(
              controller: phrase,
              decoration: const InputDecoration(
                  labelText: 'Wake phrase (plain English words)')),
        ]),
        actions: [
          FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: const Text('Save')),
        ],
      ),
    );
    if (save != true) return;
    await _prefs!.setString('address', address.text.trim());
    await _prefs!.setString('pin', pin.text.trim());
    await _prefs!.setString('phrase', phrase.text.trim().toLowerCase());
    if (_handsFree) {
      // Restart so a new wake phrase takes effect.
      await voice.invokeMethod('stopListening');
      await voice.invokeMethod('startListening');
    }
    await _refresh();
  }

  Widget _button(String label, IconData icon, VoidCallback onPressed,
          {bool selected = false, Color? color}) =>
      Padding(
        padding: const EdgeInsets.only(bottom: 14),
        child: FilledButton.icon(
          style: FilledButton.styleFrom(
            minimumSize: const Size.fromHeight(72),
            backgroundColor: color ?? (selected ? Colors.blue : Colors.white12),
            foregroundColor: Colors.white,
          ),
          onPressed: _busy ? null : onPressed,
          icon: Icon(icon),
          label: Text(label, style: const TextStyle(fontSize: 18)),
        ),
      );

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('PC Remote'), actions: [
        IconButton(
            tooltip: 'Dashboard',
            onPressed: _dashboard,
            icon: const Icon(Icons.bar_chart)),
        IconButton(onPressed: _settings, icon: const Icon(Icons.settings)),
      ]),
      body: ListView(padding: const EdgeInsets.all(20), children: [
        SwitchListTile(
          title: const Text('Hands-free'),
          subtitle: Text('Listen for “$_phrase”'),
          value: _handsFree,
          onChanged: _setHandsFree,
        ),
        const SizedBox(height: 14),
        _button(_recorder == null ? 'Speak a command' : 'Stop and send',
            _recorder == null ? Icons.mic : Icons.stop, _listen,
            selected: _recorder != null),
        _button('Monitors (extend)', Icons.desktop_windows,
            () => _send('monitors'), selected: _mode == 'monitors'),
        _button('TV only', Icons.tv, () => _send('tv'),
            selected: _mode == 'tv'),
        _button('Lock PC', Icons.lock, () => _send('lock')),
        const SizedBox(height: 24),
        _button('Turn on PC', Icons.power, _turnOn,
            color: Colors.green.shade900),
        _button('Restart PC', Icons.restart_alt,
            () => _confirm('restart', 'Restart the PC?', 'Restart'),
            color: Colors.orange.shade900),
        _button(
            'Shut down PC',
            Icons.power_settings_new,
            () => _confirm('shutdown', 'Shut down the PC?', 'Shut down'),
            color: Colors.red.shade900),
        if (_cancelTimer?.isActive ?? false)
          _button('Cancel', Icons.close, () => _send('cancel')),
        Text(_message, textAlign: TextAlign.center),
      ]),
    );
  }
}
