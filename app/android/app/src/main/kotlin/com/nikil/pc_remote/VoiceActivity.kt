package com.nikil.pc_remote

import android.app.Activity
import android.content.Intent
import android.os.Bundle

/**
 * Target of the "TV Mode", "Monitor Mode" and "Shutdown PC" and "PC Voice" launcher icons. It notes the action in memory and opens the app. The action
 * is never put in an intent, so reopening from recents cannot repeat it.
 */
class VoiceActivity : Activity() {
    companion object {
        var pending: String? = null
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val fromHistory = intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0
        if (savedInstanceState == null && !fromHistory) {
            pending = when (intent.component?.className?.substringAfterLast('.')) {
                "TvMode" -> "tv"
                "MonitorMode" -> "monitors"
                "ShutdownPc" -> "shutdown"
                "PcVoice" -> "voice"
                else -> null
            }
        }
        startActivity(
            Intent(this, MainActivity::class.java).addFlags(
                Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or
                    Intent.FLAG_ACTIVITY_SINGLE_TOP
            )
        )
        finish()
    }
}
