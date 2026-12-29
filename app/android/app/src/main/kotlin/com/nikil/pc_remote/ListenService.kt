package com.nikil.pc_remote

import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.MediaRecorder
import android.media.ToneGenerator
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.IBinder
import android.speech.tts.TextToSpeech
import android.util.Log
import android.widget.Toast
import org.json.JSONObject
import org.vosk.Model
import org.vosk.Recognizer
import org.vosk.android.StorageService
import java.io.ByteArrayOutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.math.max
import kotlin.math.sqrt

/**
 * Records voice commands in the background and sends them to the PC (/api/voice).
 *
 * Hands-free: listens on the phone, offline, for the wake phrase; only the few seconds spoken
 * after it are sent. One-shot (tile and widget): records a single command, then stops, so the
 * microphone is off the rest of the time.
 */
class ListenService : Service() {
    companion object {
        private const val RATE = 16000
        private const val CHUNK = 1600 // 100 ms
        private const val CHANNEL = "listening"
        private const val NOTIFICATION = 1
        const val STOP = "com.nikil.pc_remote.STOP"
        const val CAPTURE = "com.nikil.pc_remote.CAPTURE"
        const val ONCE = "com.nikil.pc_remote.ONCE"
        private const val CANCEL = "com.nikil.pc_remote.CANCEL"

        /** True while hands-free mode is on (not during a one-shot command). */
        @Volatile
        var running = false

        /** The same file the Flutter shared_preferences plugin writes. */
        fun prefs(context: Context) =
            context.getSharedPreferences("FlutterSharedPreferences", Context.MODE_PRIVATE)
    }

    @Volatile private var active = false
    @Volatile private var captureRequested = false
    private var worker: Thread? = null
    private var model: Model? = null
    private var tts: TextToSpeech? = null

    private val phrase: String
        get() = prefs(this).getString("flutter.phrase", null)?.trim()?.lowercase()
            ?.ifEmpty { null } ?: "hey computer"

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            STOP -> {
                prefs(this).edit().putBoolean("flutter.handsFree", false).apply()
                stopSelf()
            }
            CAPTURE -> captureRequested = true
            CANCEL -> stopSelf()
            // Hands-free already holds the mic. A second tap during a one-shot changes nothing.
            ONCE -> if (running) captureRequested = true else if (!active) beginOnce()
            else -> if (!running) {
                if (active) { // hands-free was switched on during a one-shot
                    active = false
                    worker?.join(2000)
                }
                begin()
            }
        }
        return START_NOT_STICKY // Android does not allow restarting the mic from the background
    }

    private fun goForeground(text: String, oneShot: Boolean) {
        getSystemService(NotificationManager::class.java).createNotificationChannel(
            NotificationChannel(CHANNEL, "Hands-free listening", NotificationManager.IMPORTANCE_LOW)
        )
        val starting = notification(text, oneShot)
        if (Build.VERSION.SDK_INT >= 30) {
            startForeground(NOTIFICATION, starting, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
        } else {
            startForeground(NOTIFICATION, starting)
        }
    }

    /** Records one command and stops. Needs no speech model on the phone. */
    private fun beginOnce() {
        goForeground("Listening…", oneShot = true)
        active = true
        val ready = CountDownLatch(1)
        tts?.shutdown()
        tts = TextToSpeech(this) { ready.countDown() }
        worker = Thread {
            var record: AudioRecord? = null
            val beeper = ToneGenerator(AudioManager.STREAM_MUSIC, 80)
            try {
                record = microphone().apply { startRecording() }
                beep(beeper, record)
                val audio = command(record, 200.0)
                if (audio != null && active) {
                    show("Thinking…", oneShot = true)
                    val reply = send(audio)
                    ready.await(3, TimeUnit.SECONDS) // speech engine start-up
                    toast(reply)
                    say(reply, record)
                } else if (active) {
                    toast("I didn't hear anything")
                }
            } catch (e: Exception) {
                Log.e("PCRemote", "Command failed", e)
                toast("Couldn't use the microphone")
            } finally {
                record?.release()
                beeper.release()
                // Unless hands-free took over in the meantime, we are done.
                Handler(Looper.getMainLooper()).post { if (!running) stopSelf() }
            }
        }.apply { start() }
    }

    private fun toast(text: String) = Handler(Looper.getMainLooper()).post {
        Toast.makeText(applicationContext, text, Toast.LENGTH_LONG).show()
    }

    private fun begin() {
        goForeground("Starting…", oneShot = false)
        active = true
        running = true
        tts?.shutdown()
        tts = TextToSpeech(this) {}
        StorageService.unpack(this, "model-en-us", "model", { loaded ->
            if (!active) {
                loaded.close()
            } else {
                model = loaded
                worker = Thread { listen(loaded) }.apply { start() }
            }
        }, { error ->
            Log.e("PCRemote", "Speech model failed to load", error)
            stopSelf()
        })
    }

    private fun notification(text: String, oneShot: Boolean = false): Notification {
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE
        )
        val stop = PendingIntent.getService(
            this, if (oneShot) 3 else 1,
            Intent(this, ListenService::class.java).setAction(if (oneShot) CANCEL else STOP),
            PendingIntent.FLAG_IMMUTABLE
        )
        return Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.tile_voice)
            .setContentTitle("PC Remote")
            .setContentText(text)
            .setContentIntent(open)
            .setOngoing(true)
            .addAction(Notification.Action.Builder(null, if (oneShot) "Cancel" else "Stop listening", stop).build())
            .build()
    }

    private fun show(text: String, oneShot: Boolean = false) =
        getSystemService(NotificationManager::class.java)
            .notify(NOTIFICATION, notification(text, oneShot))

    @SuppressLint("MissingPermission") // the app asks before starting the service
    private fun microphone(): AudioRecord {
        val minimum = AudioRecord.getMinBufferSize(
            RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT
        )
        return AudioRecord(
            MediaRecorder.AudioSource.VOICE_RECOGNITION, RATE, AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT, max(minimum, RATE * 2)
        )
    }

    private fun beep(beeper: ToneGenerator, record: AudioRecord) {
        beeper.startTone(ToneGenerator.TONE_PROP_BEEP, 150)
        skip(record, 3) // don't record our own beep
    }

    private fun listen(model: Model) {
        var record: AudioRecord? = null
        var recognizer: Recognizer? = null
        val beeper = ToneGenerator(AudioManager.STREAM_MUSIC, 80)
        try {
            val wake = phrase
            record = microphone()
            // Restricting the vocabulary to the phrase keeps this light and accurate.
            val grammar = "[${JSONObject.quote(wake)}, \"[unk]\"]"
            recognizer = Recognizer(model, RATE.toFloat(), grammar)
            record.startRecording()
            show("Say “$wake”")
            val buffer = ShortArray(CHUNK)
            var noise = 200.0
            while (active) {
                val n = record.read(buffer, 0, buffer.size)
                if (n <= 0) throw IllegalStateException("Microphone read failed ($n)")
                val heard = recognizer.acceptWaveForm(buffer, n) &&
                    JSONObject(recognizer.result).optString("text").contains(wake)
                if (!heard && !captureRequested) {
                    noise = noise * 0.95 + level(buffer, n) * 0.05
                    continue
                }
                captureRequested = false
                show("Listening…")
                beep(beeper, record)
                val audio = command(record, noise)
                if (audio != null && active) {
                    show("Thinking…")
                    say(send(audio), record)
                }
                recognizer.reset()
                show("Say “$wake”")
            }
        } catch (e: Exception) {
            Log.e("PCRemote", "Listening stopped", e)
            show("Listening stopped. Open the app to restart.")
        } finally {
            record?.release()
            recognizer?.close()
            beeper.release()
        }
    }

    private fun level(samples: ShortArray, n: Int): Double {
        var sum = 0.0
        for (i in 0 until n) sum += samples[i].toDouble() * samples[i]
        return sqrt(sum / n)
    }

    private fun skip(record: AudioRecord, chunks: Int) {
        val buffer = ShortArray(CHUNK)
        repeat(chunks) { record.read(buffer, 0, buffer.size) }
    }

    /** Records until the speaker pauses. Null if nothing louder than the room was said. */
    private fun command(record: AudioRecord, noise: Double): ByteArray? {
        val buffer = ShortArray(CHUNK)
        val pcm = ByteArrayOutputStream()
        val threshold = max(noise * 2.5, 300.0)
        var spoke = false
        var quiet = 0
        for (i in 0 until 60) { // 6 seconds at most
            val n = record.read(buffer, 0, buffer.size)
            if (n <= 0 || !active) break
            val bytes = ByteBuffer.allocate(n * 2).order(ByteOrder.LITTLE_ENDIAN)
            bytes.asShortBuffer().put(buffer, 0, n)
            pcm.write(bytes.array())
            if (level(buffer, n) > threshold) {
                spoke = true
                quiet = 0
            } else {
                quiet++
            }
            if (spoke && quiet >= 10) break
            if (!spoke && i >= 30) break
        }
        return if (spoke) wav(pcm.toByteArray()) else null
    }

    private fun wav(pcm: ByteArray): ByteArray {
        val header = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN)
        header.put("RIFF".toByteArray()).putInt(36 + pcm.size).put("WAVEfmt ".toByteArray())
        header.putInt(16).putShort(1).putShort(1).putInt(RATE).putInt(RATE * 2)
        header.putShort(2).putShort(16).put("data".toByteArray()).putInt(pcm.size)
        return header.array() + pcm
    }

    /** Sends the command to the PC and returns what to say back. */
    private fun send(audio: ByteArray): String {
        val address = prefs(this).getString("flutter.address", null) ?: ""
        val pin = prefs(this).getString("flutter.pin", null) ?: ""
        var connection: HttpURLConnection? = null
        return try {
            connection = URL("http://$address/api/voice").openConnection() as HttpURLConnection
            connection.connectTimeout = 5000
            connection.readTimeout = 90000
            connection.requestMethod = "POST"
            connection.doOutput = true
            connection.setRequestProperty("X-Pin", pin)
            connection.setRequestProperty("Content-Type", "audio/wav")
            connection.setFixedLengthStreamingMode(audio.size)
            connection.outputStream.use { it.write(audio) }
            val ok = connection.responseCode == 200
            val stream = if (ok) connection.inputStream else connection.errorStream
            val reply = JSONObject(stream.bufferedReader().use { it.readText() })
            if (!ok) reply.optString("error", "The PC refused the command")
            else when (reply.getString("action")) {
                "tv" -> "TV mode"
                "monitors" -> "Monitor mode"
                "shutdown" -> "Shutting down the PC"
                "restart" -> "Restarting the PC"
                "cancel" -> "Cancelled"
                "lock" -> "PC locked"
                else -> "Sorry, I didn't get that"
            }
        } catch (e: Exception) {
            Log.w("PCRemote", "Command not sent", e)
            "I can't reach the PC"
        } finally {
            connection?.disconnect()
        }
    }

    /** Speaks, discarding microphone audio meanwhile so the phone does not hear itself. */
    private fun say(text: String, record: AudioRecord) {
        val voice = tts ?: return
        voice.speak(text, TextToSpeech.QUEUE_FLUSH, null, "reply")
        skip(record, 5)
        var waited = 0
        while (active && voice.isSpeaking && waited++ < 50) skip(record, 1)
    }

    override fun onDestroy() {
        active = false
        running = false
        worker?.join(2000)
        model?.close()
        model = null
        tts?.shutdown()
        super.onDestroy()
    }
}
