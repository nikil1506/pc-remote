# PC Remote

Control a Windows PC from an Android phone over your home network: switch between monitors and TV,
restart, shut down, and use voice commands that run without the internet.

## What it does

- **Display switching:** extend across your monitors, or show the TV only.
- **Power:** lock, restart or shut down, with a 15 second window to cancel a restart or shutdown.
  Screens can't be switched while the PC is locked.
- **Offline voice:** the phone spots a wake phrase (Vosk); the PC transcribes the command (Whisper)
  and, for loosely worded requests, asks a local Ollama model.
- **Dashboard:** CPU, memory and recent commands at `http://localhost:8765/dashboard`. From a phone
  on the home network, open the same page on the PC's address (or tap the chart icon in the app) and
  enter the PIN.
- **Web page:** the same buttons in any phone browser.

## Dashboard history

History is kept across restarts in tab-separated text files in `logs/`: `commands.txt` (every
command, including what voice recognition heard), `sessions.txt` (server start times) and one `usage-YYYY-MM-DD.txt` per day. Nothing
is deleted automatically; a full day of readings is under 1 MB. The folder is ignored by git.

The dashboard's **History** tab lists days, with each run of the server under its day.

## Turn the PC on (Wake-on-LAN)

Enable Wake-on-LAN in the BIOS and on the wired network adapter in Windows. Open the app once
while the PC is on so it learns the adapter's address; **Turn on PC** then works when it is off.
The server starts at sign-in, so other buttons work only after Windows signs in. To have that happen
after a wake, set up automatic sign-in with Microsoft's Sysinternals Autologon. Anyone who can reach
the PC can then use it.

## Requirements

Windows 10 or 11, Python 3.10+, [Ollama](https://ollama.com), and for the app, Flutter with the
Android SDK and Java 17. An arm64 Android phone.

## Set up the PC

```powershell
python -m pip install -r requirements.txt
ollama pull qwen3.5:2b
python -c "from faster_whisper import WhisperModel; WhisperModel('small.en', download_root='models')"
copy config.example.json config.json
python -c "import display; print(display.list_displays())"
```

Put your display names from the last command into `monitors` and `tv` in `config.json`.
Leave `pin` empty to have one generated on first start. Then run:

```powershell
powershell -ExecutionPolicy Bypass -File setup.ps1
```

It starts the server now and at each sign-in, adds a firewall rule for your local subnet (admin
prompt), and prints the address and PIN.

## Build the app

```powershell
powershell -ExecutionPolicy Bypass -File get-model.ps1
cd app
flutter build apk --release --split-per-abi
```

Install `app/build/app/outputs/flutter-apk/app-arm64-v8a-release.apk` on the phone, then enter the
address and PIN. The release build is signed with a debug key: fine for personal use, not for
publishing to a store.

## Voice commands

Turn on **Hands-free**, say "hey computer", wait for the beep, then say "TV mode", "monitor mode",
"restart the PC", "shut down the PC" or "cancel". You can also tap **Speak a command**.
The wake phrase can be changed in the app's settings.

For a mic that stays off until you ask, leave Hands-free off and add the **PC Voice**
Quick Settings tile or home screen widget. One tap records a command in the background and speaks the reply.

Each button (Monitors, TV, Restart, Shut down, Cancel) also has its own tile and widget, which
work without opening the app. Restart and Shut down need a second tap.

After a phone reboot, open the app once to start listening again. Listening uses battery.

## Security

- Traffic is plain HTTP protected by a PIN. Use it only on a network you trust, and do not forward
  the port to the internet.
- The server accepts private network addresses only, and locks out repeated wrong PINs.
- `config.json` holds your PIN and any keys. It is ignored by git.

## Optional cloud voice (Google Home)

Not needed for offline use. These send commands through third-party servers.

- **Sinric Pro:** add three switches (TV Mode, Monitor Mode, PC) at sinric.pro and fill in `sinric`
  in `config.json`.
- **openHAB:** copy the files in `openhab/` into your openHAB `conf` folders, put your PIN in
  `pcremote.rules`, and link myopenhab.org in Google Home.

## Limits

- You must be signed in to Windows for the server to run.
- Tested on one PC with three displays; other setups may need changes.
