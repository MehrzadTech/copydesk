package pk.mehrzad.copydesk.core.capture

/** The guide frame drawn over the camera, in real-world millimetres. */
enum class Frame(val widthMm: Double, val heightMm: Double, val oval: Boolean = false) {
    CARD(85.6, 54.0),
    A4(210.0, 297.0),
    PHOTO(35.0, 45.0, oval = true);

    val aspect: Double get() = widthMm / heightMm
}

/** One shot in a job. [side] is the value the desktop phone server receives. */
data class Shot(val side: String, val label: String)

enum class JobKind(
    val title: String,
    val subtitle: String,
    val emoji: String,
    val frame: Frame,
    val plan: List<Shot>,
    val repeats: Boolean,
    val tip: String,
    val autoCapture: Boolean,
) {
    ID_CARD(
        "ID card", "Front + back, true size", "\uD83D\uDCB3", Frame.CARD,
        listOf(Shot("front", "Front"), Shot("back", "Back")), repeats = false,
        tip = "Lay the card on a dark surface, fill the frame and keep the phone flat.",
        autoCapture = true,
    ),
    DOCUMENT(
        "Document pages", "Pages for scan to PDF", "\uD83D\uDCC4", Frame.A4,
        listOf(Shot("page", "Page")), repeats = true,
        tip = "Lay each page flat in good light. Turn to the next page after each shot.",
        autoCapture = true,
    ),
    PASSPORT_PHOTO(
        "Passport photo", "Face on a plain background", "\uD83E\uDDD1", Frame.PHOTO,
        listOf(Shot("photo", "Photo")), repeats = false,
        tip = "Plain white wall behind, face straight on, eyes open, no shadows.",
        autoCapture = false,
    );

    companion object {
        fun fromRoute(name: String?): JobKind = entries.firstOrNull { it.name == name } ?: ID_CARD
    }
}

/** Where the operator is in a job: front then back, page after page, or one photo. */
data class CaptureState(val kind: JobKind, val taken: Int = 0) {
    val isComplete: Boolean get() = !kind.repeats && taken >= kind.plan.size

    val current: Shot
        get() = if (kind.repeats) kind.plan[taken % kind.plan.size] else kind.plan[minOf(taken, kind.plan.size - 1)]

    /** "Front", "Back", "Page 3", "Photo". */
    val stepLabel: String
        get() = if (kind.repeats) "${current.label} ${taken + 1}" else current.label

    fun afterShot(): CaptureState = if (isComplete) this else copy(taken = taken + 1)

    fun restart(): CaptureState = copy(taken = 0)

    /** Step pills for the header: label and whether it is done / current. */
    fun steps(): List<Step> = if (kind.repeats) {
        listOf(Step("${kind.plan[0].label}s sent: $taken", done = taken > 0, current = true))
    } else {
        kind.plan.mapIndexed { i, s -> Step(s.label, done = i < taken, current = i == taken) }
    }

    data class Step(val label: String, val done: Boolean, val current: Boolean)
}
