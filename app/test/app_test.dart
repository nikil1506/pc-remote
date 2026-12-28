import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pc_remote/main.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  testWidgets('asks for the PIN on first start', (tester) async {
    SharedPreferences.setMockInitialValues({});
    tester.binding.defaultBinaryMessenger
        .setMockMethodCallHandler(voice, (MethodCall call) async => null);

    await tester.pumpWidget(const MaterialApp(home: Home()));
    await tester.pumpAndSettle();

    expect(find.text('Connect to your PC'), findsOneWidget);
  });
}
