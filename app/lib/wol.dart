import 'dart:io';

/// Wake-on-LAN: six 0xFF bytes, then the network card's address sixteen times.
List<int> magicPacket(String mac) {
  final hex = mac.replaceAll(RegExp('[^0-9A-Fa-f]'), '');
  if (hex.length != 12) throw FormatException('Not a MAC address', mac);
  final address = [
    for (var i = 0; i < 12; i += 2) int.parse(hex.substring(i, i + 2), radix: 16)
  ];
  return [...List.filled(6, 0xff), for (var i = 0; i < 16; i++) ...address];
}

/// Broadcasts the packet a few times, since UDP can drop one.
Future<void> wakeOnLan(String mac, List<String> targets, {int port = 9}) async {
  final packet = magicPacket(mac);
  final socket = await RawDatagramSocket.bind(InternetAddress.anyIPv4, 0);
  try {
    socket.broadcastEnabled = true;
    var sent = 0;
    for (var i = 0; i < 3; i++) {
      for (final target in targets) {
        sent += socket.send(packet, InternetAddress(target), port);
      }
      await Future<void>.delayed(const Duration(milliseconds: 100));
    }
    if (sent == 0) throw const SocketException('Nothing was sent');
  } finally {
    socket.close();
  }
}
