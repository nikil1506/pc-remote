package com.nikil.pc_remote

import android.annotation.SuppressLint
import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.Context
import android.content.Intent
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService
import android.widget.RemoteViews
import android.widget.Toast
import org.json.JSONObject
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.URL
import kotlin.concurrent.thread

/* Quick Settings tiles and home screen widgets for the app's buttons. None of them open the app. */

private const val CONFIRM_MS = 5000L
private const val TAP = "com.nikil.pc_remote.TAP"

/** Restart and shut down need a second tap, like the confirmation in the app. */
private object Confirm {
    private var action = ""
    private var at = 0L

    fun needed(tapped: String): Boolean {
        if (tapped != "restart" && tapped != "shutdown") return false
        val now = SystemClock.elapsedRealtime()
        val confirmed = action == tapped && now - at < CONFIRM_MS
        action = if (confirmed) "" else tapped
        at = now
        return !confirmed
    }
}

private fun toast(context: Context, text: String) = Handler(Looper.getMainLooper()).post {
    Toast.makeText(context.applicationContext, text, Toast.LENGTH_SHORT).show()
}

private fun question(action: String) =
    if (action == "shutdown") "Tap again to shut down the PC" else "Tap again to restart the PC"

/** Wake-on-LAN. The PC is off, so this goes to the whole network rather than to the server. */
private fun wake(context: Context): String {
    val prefs = ListenService.prefs(context)
    val mac = prefs.getString("flutter.mac", null)
        ?: return "Open PC Remote once while the PC is on"
    return try {
        val address = mac.split('-', ':').map { it.toInt(16).toByte() }.toByteArray()
        require(address.size == 6)
        var packet = ByteArray(6) { 0xff.toByte() }
        repeat(16) { packet += address }
        val target = InetAddress.getByName(
            prefs.getString("flutter.broadcast", null) ?: "255.255.255.255"
        )
        DatagramSocket().use { socket ->
            socket.broadcast = true
            repeat(3) {
                socket.send(DatagramPacket(packet, packet.size, target, 9))
                Thread.sleep(100)
            }
        }
        "Wake signal sent"
    } catch (e: Exception) {
        "Couldn't send. Are you on home Wi-Fi?"
    }
}

/** Sends one button press to the PC. Blocks, so call it off the main thread. */
private fun send(context: Context, action: String): String {
    if (action == "wake") return wake(context)
    val prefs = ListenService.prefs(context)
    val address = prefs.getString("flutter.address", null)
    val pin = prefs.getString("flutter.pin", null)
    if (address.isNullOrEmpty() || pin.isNullOrEmpty()) return "Open PC Remote and connect first"
    var connection: HttpURLConnection? = null
    return try {
        connection = URL("http://$address/api/$action").openConnection() as HttpURLConnection
        // A widget tap gets about 10 seconds in total.
        connection.connectTimeout = 3000
        connection.readTimeout = 6000
        connection.requestMethod = "POST"
        connection.setRequestProperty("X-Pin", pin)
        val ok = connection.responseCode == 200
        val stream = if (ok) connection.inputStream else connection.errorStream
        val reply = JSONObject(stream.bufferedReader().use { it.readText() })
        if (!ok) reply.optString("error", "The PC refused the command")
        else when (action) {
            "tv" -> "TV mode"
            "monitors" -> "Monitor mode"
            "lock" -> "PC locked"
            "restart" -> "Restarting in ${reply.optInt("delay")} seconds"
            "shutdown" -> "Shutting down in ${reply.optInt("delay")} seconds"
            else -> "Cancelled"
        }
    } catch (e: Exception) {
        "Can't reach the PC"
    } finally {
        connection?.disconnect()
    }
}

abstract class ActionTile(private val action: String) : TileService() {
    override fun onStartListening() = update(Tile.STATE_INACTIVE)

    override fun onClick() {
        if (isLocked) unlockAndRun { press() } else press()
    }

    private fun press() {
        if (Confirm.needed(action)) {
            update(Tile.STATE_ACTIVE) // lit until confirmed or timed out
            toast(this, question(action))
            Handler(Looper.getMainLooper())
                .postDelayed({ update(Tile.STATE_INACTIVE) }, CONFIRM_MS)
            return
        }
        update(Tile.STATE_INACTIVE)
        val context = applicationContext
        thread { toast(context, send(context, action)) }
    }

    private fun update(newState: Int) {
        qsTile?.apply {
            state = newState
            updateTile()
        }
    }
}

abstract class ActionWidget(private val action: String, private val layout: Int) :
    AppWidgetProvider() {

    @SuppressLint("UnsafeProtectedBroadcastReceiver")
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != TAP) return super.onReceive(context, intent)
        if (Confirm.needed(action)) {
            toast(context, question(action))
            return
        }
        val pending = goAsync()
        thread {
            toast(context, send(context, action))
            pending.finish()
        }
    }

    override fun onUpdate(context: Context, manager: AppWidgetManager, ids: IntArray) {
        val tap = PendingIntent.getBroadcast(
            context, 0, Intent(context, javaClass).setAction(TAP), PendingIntent.FLAG_IMMUTABLE
        )
        val views = RemoteViews(context.packageName, layout)
        views.setOnClickPendingIntent(R.id.widget_button, tap)
        manager.updateAppWidget(ids, views)
    }
}

class MonitorsTile : ActionTile("monitors")
class MonitorsWidget : ActionWidget("monitors", R.layout.widget_monitors)
class TvTile : ActionTile("tv")
class TvWidget : ActionWidget("tv", R.layout.widget_tv)
class RestartTile : ActionTile("restart")
class RestartWidget : ActionWidget("restart", R.layout.widget_restart)
class ShutdownTile : ActionTile("shutdown")
class ShutdownWidget : ActionWidget("shutdown", R.layout.widget_shutdown)
class CancelTile : ActionTile("cancel")
class CancelWidget : ActionWidget("cancel", R.layout.widget_cancel)
class WakeTile : ActionTile("wake")
class WakeWidget : ActionWidget("wake", R.layout.widget_wake)
class LockTile : ActionTile("lock")
class LockWidget : ActionWidget("lock", R.layout.widget_lock)
