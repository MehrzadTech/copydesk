package pk.mehrzad.copydesk.core.queue

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import pk.mehrzad.copydesk.core.link.SendOutcome
import java.io.File
import java.util.concurrent.atomic.AtomicLong

enum class SendState { WAITING, SENDING, SENT, FAILED }

data class QueueItem(
    val id: Long,
    val file: File,
    val side: String,
    val label: String,
    val createdAt: Long,
    val state: SendState = SendState.WAITING,
    val error: String? = null,
    /** ID batch tag for the PC: "<batch>:<customer no>:<copies>[:<name>]", empty otherwise. */
    val batch: String = "",
)

/**
 * Sends photos to the PC one at a time. A photo is deleted from the phone as soon as the PC
 * accepts it; a failed photo stays in the private cache until it is retried or removed.
 */
class SendQueue(
    private val scope: CoroutineScope,
    private val send: suspend (QueueItem) -> SendOutcome,
    private val deleteFile: (File) -> Unit = { it.delete() },
    private val clock: () -> Long = System::currentTimeMillis,
    private val keepSent: Int = 30,
) {
    private val ids = AtomicLong(0)
    private val _items = MutableStateFlow<List<QueueItem>>(emptyList())
    val items: StateFlow<List<QueueItem>> = _items.asStateFlow()
    private val wake = Channel<Unit>(Channel.CONFLATED)

    init {
        scope.launch {
            for (signal in wake) drain()
        }
    }

    fun add(file: File, side: String, label: String, batch: String = ""): QueueItem {
        val item = QueueItem(ids.incrementAndGet(), file, side, label, clock(), batch = batch)
        _items.update { it + item }
        wake.trySend(Unit)
        return item
    }

    fun retry(id: Long) {
        _items.update { list -> list.map { if (it.id == id && it.state == SendState.FAILED) it.copy(state = SendState.WAITING, error = null) else it } }
        wake.trySend(Unit)
    }

    fun retryAll() {
        _items.update { list -> list.map { if (it.state == SendState.FAILED) it.copy(state = SendState.WAITING, error = null) else it } }
        wake.trySend(Unit)
    }

    /** Removes a photo that hasn't been sent and deletes its file. */
    fun discard(id: Long) {
        val gone = _items.value.filter { it.id == id && it.state != SendState.SENDING }
        gone.forEach { deleteFile(it.file) }
        _items.update { list -> list.filterNot { item -> gone.any { it.id == item.id } } }
    }

    /** Deletes every photo still waiting or failed. */
    fun discardUnsent() {
        val gone = _items.value.filter { it.state == SendState.WAITING || it.state == SendState.FAILED }
        gone.forEach { deleteFile(it.file) }
        _items.update { list -> list.filterNot { item -> gone.any { it.id == item.id } } }
    }

    fun clearSent() = _items.update { list -> list.filterNot { it.state == SendState.SENT } }

    val pendingCount: Int get() = _items.value.count { it.state == SendState.WAITING || it.state == SendState.SENDING }
    val failedCount: Int get() = _items.value.count { it.state == SendState.FAILED }

    private suspend fun drain() {
        while (true) {
            val next = _items.value.firstOrNull { it.state == SendState.WAITING } ?: return
            setState(next.id, SendState.SENDING, null)
            val outcome = try {
                send(next)
            } catch (e: Exception) {
                SendOutcome.Failed(e.message ?: "Sending failed.")
            }
            when (outcome) {
                is SendOutcome.Sent -> {
                    deleteFile(next.file)
                    setState(next.id, SendState.SENT, null)
                    trimSent()
                }
                is SendOutcome.Failed -> setState(next.id, SendState.FAILED, outcome.message)
                is SendOutcome.Expired -> {
                    // Every waiting photo would fail the same way: hold them all until re-pairing.
                    _items.update { list ->
                        list.map {
                            if (it.id == next.id || it.state == SendState.WAITING) it.copy(state = SendState.FAILED, error = outcome.message) else it
                        }
                    }
                }
            }
        }
    }

    private fun setState(id: Long, state: SendState, error: String?) =
        _items.update { list -> list.map { if (it.id == id) it.copy(state = state, error = error) else it } }

    private fun trimSent() = _items.update { list ->
        val sent = list.filter { it.state == SendState.SENT }
        if (sent.size <= keepSent) list else list - sent.take(sent.size - keepSent).toSet()
    }
}
