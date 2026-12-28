package com.nikil.pc_remote

import android.annotation.SuppressLint
import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.os.Build
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService
import android.widget.RemoteViews

/*
 * One-tap ways to speak a command. The microphone stays off until one is tapped.
 * Both open the app through the "PC Voice" alias, which starts it listening.
 */

private fun voiceIntent(context: Context) = Intent()
    .setComponent(ComponentName(context, "${context.packageName}.PcVoice"))
    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)

private fun voicePendingIntent(context: Context) = PendingIntent.getActivity(
    context, 2, voiceIntent(context), PendingIntent.FLAG_IMMUTABLE
)

/** The Quick Settings tile. */
class VoiceTileService : TileService() {
    override fun onStartListening() {
        qsTile?.apply {
            state = Tile.STATE_INACTIVE
            updateTile()
        }
    }

    override fun onClick() {
        if (isLocked) unlockAndRun { open() } else open()
    }

    @SuppressLint("StartActivityAndCollapseDeprecated")
    private fun open() {
        if (Build.VERSION.SDK_INT >= 34) {
            startActivityAndCollapse(voicePendingIntent(this))
        } else {
            @Suppress("DEPRECATION")
            startActivityAndCollapse(voiceIntent(this))
        }
    }
}

/** The home screen widget. */
class VoiceWidget : AppWidgetProvider() {
    override fun onUpdate(context: Context, manager: AppWidgetManager, ids: IntArray) {
        val views = RemoteViews(context.packageName, R.layout.voice_widget)
        views.setOnClickPendingIntent(R.id.voice_widget, voicePendingIntent(context))
        manager.updateAppWidget(ids, views)
    }
}
