import 'dart:convert';
import 'dart:io';

/// Client for the PC Remote server (server.py).
class Api {
  Api(this.address, this.pin);

  final String address; // host:port
  final String pin;

  /// Sends a WAV recording for the PC to transcribe and act on.
  Future<Map<String, dynamic>> voice(List<int> wav) =>
      call('voice', post: true, body: wav);

  Future<Map<String, dynamic>> call(String path,
      {bool post = false, List<int>? body}) async {
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 5);
    try {
      final uri = Uri.parse('http://$address/api/$path');
      final request = await (post ? client.postUrl(uri) : client.getUrl(uri));
      request.headers.set('X-Pin', pin);
      if (post) request.contentLength = body?.length ?? 0;
      if (body != null) request.add(body);
      // The first voice command can wait for the models to load.
      final response = await request.close().timeout(const Duration(seconds: 90));
      final reply = jsonDecode(await utf8.decodeStream(response))
          as Map<String, dynamic>;
      if (response.statusCode != 200) throw ApiError('${reply['error']}');
      return reply;
    } on ApiError {
      rethrow;
    } catch (_) {
      throw ApiError("Can't reach the PC. Is it on, and are you on home Wi-Fi?");
    } finally {
      client.close();
    }
  }
}

class ApiError implements Exception {
  ApiError(this.message);
  final String message;
  @override
  String toString() => message;
}
