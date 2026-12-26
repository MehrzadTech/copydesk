package pk.mehrzad.copydesk

import android.app.Application
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import pk.mehrzad.copydesk.capture.CaptureFiles
import pk.mehrzad.copydesk.core.owner.CloudApi
import pk.mehrzad.copydesk.core.owner.CloudOwnerRepository
import pk.mehrzad.copydesk.core.owner.OwnerRepository
import pk.mehrzad.copydesk.core.owner.SampleOwnerRepository
import pk.mehrzad.copydesk.core.queue.SendQueue
import pk.mehrzad.copydesk.data.OwnerAccountStore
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

    /** Owner mode: the CopyDesk cloud (copydesk-api.mehrzad.pk) after Google sign-in, or the sample-data demo. */
    val cloud = CloudApi(BuildConfig.CLOUD_URL)
    val ownerAccount = OwnerAccountStore(app)
    val cloudOwner: OwnerRepository = CloudOwnerRepository(cloud, { ownerAccount.token }, { ownerAccount.selectedShopId }, ownerAccount)
    val sampleOwner: OwnerRepository = SampleOwnerRepository()

    /** Counter mode: every PC's jobs, payments taken at the counter (queued with no internet), the shop's rates. */
    val counter = pk.mehrzad.copydesk.core.owner.CounterRepository(cloud, { ownerAccount.token }, { ownerAccount.selectedShopId },
        ownerAccount, pk.mehrzad.copydesk.core.owner.CollectQueue(ownerAccount.collectQueue))

    /** Files shared into CopyDesk from another app, waiting for the Send files screen. */
    val shared = kotlinx.coroutines.flow.MutableStateFlow<List<android.net.Uri>>(emptyList())

    /** Files picked on the Send files screen and not yet sent (kept while the person moves between screens). */
    val picked = kotlinx.coroutines.flow.MutableStateFlow<List<pk.mehrzad.copydesk.capture.PickedFile>>(emptyList())
}

class CopyDeskApp : Application() {
    lateinit var container: AppContainer
        private set

    override fun onCreate() {
        super.onCreate()
        pk.mehrzad.copydesk.ui.i18n.Lang.init(this)
        container = AppContainer(this)
        // Photos left behind by a crash or a closed app are never kept.
        container.files.purgeAll()
    }
}
