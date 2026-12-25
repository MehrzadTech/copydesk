package pk.mehrzad.copydesk

import android.app.Application
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import pk.mehrzad.copydesk.capture.CaptureFiles
import pk.mehrzad.copydesk.core.owner.OwnerRepository
import pk.mehrzad.copydesk.core.owner.SampleOwnerRepository
import pk.mehrzad.copydesk.core.queue.SendQueue
import pk.mehrzad.copydesk.data.Prefs
import pk.mehrzad.copydesk.link.LinkManager

/** Everything the screens share, made once per process. */
class AppContainer(app: Application) {
    val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    val prefs = Prefs(app)
    val files = CaptureFiles(app)
    val link = LinkManager(app, prefs)
    val queue = SendQueue(scope, send = { item -> link.upload(item) })

    /** Camera work runs on these for the life of the app, so a late frame never hits a closed thread. */
    val captureExecutor: ExecutorService = Executors.newSingleThreadExecutor()
    val analysisExecutor: ExecutorService = Executors.newSingleThreadExecutor()

    /** Sample data until the CopyDesk cloud account (Firebase) is connected. */
    val owner: OwnerRepository = SampleOwnerRepository()
}

class CopyDeskApp : Application() {
    lateinit var container: AppContainer
        private set

    override fun onCreate() {
        super.onCreate()
        container = AppContainer(this)
        // Photos left behind by a crash or a closed app are never kept.
        container.files.purgeAll()
    }
}
