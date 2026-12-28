package com.nikil.pc_remote

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager

/**
 * Invisible helper for the tile and widget. Android only lets the microphone be opened while
 * the app has something on screen, so this starts the listener and closes straight away.
 */
class QuickListenActivity : Activity() {
    override fun onResume() {
        super.onResume()
        val prefs = ListenService.prefs(this)
        val ready = checkSelfPermission(Manifest.permission.RECORD_AUDIO) ==
            PackageManager.PERMISSION_GRANTED &&
            !prefs.getString("flutter.pin", null).isNullOrEmpty() &&
            !prefs.getString("flutter.address", null).isNullOrEmpty()
        if (ready) {
            startForegroundService(
                Intent(this, ListenService::class.java).setAction(ListenService.ONCE)
            )
        } else {
            // First use: the app has to ask for the PIN or microphone permission.
            startActivity(
                Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            )
        }
        finish()
    }
}
