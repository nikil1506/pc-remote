import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:pc_remote/api.dart';

void main() {
  test('sends the PIN and method, and reports server errors', () async {
    final server = await HttpServer.bind('127.0.0.1', 0);
    server.listen((request) {
      final ok = request.headers.value('x-pin') == '123';
      request.response
        ..statusCode = ok ? 200 : 401
        ..write(jsonEncode(
            ok ? {'method': request.method} : {'error': 'Wrong PIN'}))
        ..close();
    });
    final address = '127.0.0.1:${server.port}';

    expect((await Api(address, '123').call('tv', post: true))['method'], 'POST');
    await expectLater(Api(address, 'x').call('status'),
        throwsA(isA<ApiError>().having((e) => e.message, 'message', 'Wrong PIN')));
    await server.close();
  });
}
