import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:pc_remote/wol.dart';

void main() {
  test('broadcasts a well-formed magic packet', () async {
    final listener = await RawDatagramSocket.bind('127.0.0.1', 0);
    final received = listener
        .where((event) => event == RawSocketEvent.read)
        .map((_) => listener.receive()!.data)
        .first;

    await wakeOnLan('01-23-45-67-89-AB', ['127.0.0.1'], port: listener.port);

    final packet = await received;
    expect(packet.length, 102);
    expect(packet.sublist(0, 6), List.filled(6, 0xff));
    expect(packet.sublist(96), [0x01, 0x23, 0x45, 0x67, 0x89, 0xab]);
    listener.close();
  });
}
