package com.nikil.pc_remote

import android.Manifest
import android.content.Intent
import android.net.Uri
import android.os.Build
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "pc_remote/voice")
            .setMethodCallHandler { call, result ->
                val service = Intent(this, ListenService::class.java)
                when (call.method) {
                    "takeAction" -> {
                        result.success(VoiceActivity.pending)
                        VoiceActivity.pending = null
                    }
                    "isListening" -> result.success(ListenService.running)
                    "startListening" -> {
                        if (Build.VERSION.SDK_INT >= 33) {
                            // Only affects whether the "listening" notification is visible.
                            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
                        }
                        startForegroundService(service)
                        result.success(null)
                    }
                    "stopListening" -> {
                        stopService(service)
                        result.success(null)
                    }
                    "openUrl" -> try {
                        startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(call.arguments as String)))
                        result.success(null)
                    } catch (e: Exception) {
                        result.error("browser", e.message, null)
                    }
                    "captureNow" -> {
                        startService(service.setAction(ListenService.CAPTURE))
                        result.success(null)
                    }
                    else -> result.notImplemented()
                }
            }
    }
}
