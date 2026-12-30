# Changelog

Versions follow [Semantic Versioning](https://semver.org). The number matches `version` in
`app/pubspec.yaml`, and releases from 1.3.0 on are tagged in git.

## [1.10.0] - unreleased

### Changed
- The dashboard can be opened from a phone on the home network, with the PIN. The PC itself still
  needs none. The app has a new Dashboard button, and the web page links to it.

## [1.9.1] - 2026-12-30

### Fixed
- More ways of saying a command work without the language model, such as "turn the computer off",
  "shut the computer down", "lock it" and "can you lock my PC".
- The server starts Ollama if it is installed but not running, so loosely worded commands work.

## [1.9.0] - 2026-12-28

### Added
- Lock PC button, web page button, Quick Settings tile, widget and "lock the PC" voice command.
  Screens can't be switched while the PC is locked.

## [1.8.0] - 2026-12-28

There is no 1.7.0 release; that number was used by the early `wake-on-lan` branch.

### Added
- Dashboard history is saved to text files in `logs/` and survives restarts.
- The charts can show the last 10 minutes, hour or 24 hours.
- History tab: browse by day, and by server session within a day.
- Turn on PC (Wake-on-LAN) button, Quick Settings tile and widget.

## [1.6.0] - 2026-12-28

### Added
- Quick Settings tiles and home screen widgets for Monitors, TV, Restart, Shut down and Cancel.
  Restart and Shut down need a second tap within 5 seconds.

### Fixed
- The voice tile and notification use a plain microphone icon, which Android can tint correctly.

## [1.5.0] - 2026-12-28

### Changed
- The tile and widget now record in the background and speak the reply, without opening the app.

## [1.4.0] - 2026-12-28

### Added
- **PC Voice** Quick Settings tile and home screen widget: the mic stays off until tapped.
- The phone vibrates when it starts listening.

## [1.3.0] - 2026-12-28

First version in git.

### Added
- Restart button and "restart the PC" voice command.
- Localhost-only dashboard for CPU, memory and recent commands.

## [1.2.0] - 2026-12-28

### Added
- Hands-free mode with an offline wake phrase.

## [1.1.0] - 2026-12-28

### Added
- Offline voice commands using Whisper and Ollama on the PC.
- Optional Google Home support through Sinric Pro or openHAB.

## [1.0.0] - 2026-12-27

### Added
- Switch between monitors and TV, and shut down the PC, from an Android app or web page.
