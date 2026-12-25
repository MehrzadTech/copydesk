package pk.mehrzad.copydesk.core.capture

import kotlin.math.abs
import kotlin.math.sqrt

/**
 * Fires the shutter when the view has held still long enough and something is in it.
 * After a shot it waits for a big change (the card turned over or a new page) before it
 * can fire again, so each side is taken once.
 */
class AutoShutter(
    private val steadyMs: Long = 900,
    private val stillBelow: Double = 6.0,
    private val rearmAbove: Double = 18.0,
    private val minBrightness: Double = 35.0,
    private val minSpread: Double = 12.0,
) {
    private var prev: IntArray? = null
    private var steadySince = -1L
    private var armed = true

    @Synchronized
    fun reset() {
        prev = null
        steadySince = -1L
        armed = true
    }

    /** Call after any shot, manual or automatic. */
    @Synchronized
    fun onShot() {
        armed = false
        steadySince = -1L
    }

    /** Feed one luma grid; returns true when the shutter should fire now. */
    @Synchronized
    fun feed(grid: IntArray, timeMs: Long): Boolean {
        val last = prev
        prev = grid.copyOf()
        if (last == null || last.size != grid.size) {
            steadySince = -1L
            return false
        }
        val change = meanAbsDiff(last, grid)
        if (change > rearmAbove) armed = true
        if (change >= stillBelow) {
            steadySince = -1L
            return false
        }
        if (steadySince < 0) steadySince = timeMs
        if (!armed) return false
        if (timeMs - steadySince < steadyMs) return false
        if (mean(grid) < minBrightness || spread(grid) < minSpread) return false
        armed = false
        steadySince = -1L
        return true
    }

    companion object {
        fun meanAbsDiff(a: IntArray, b: IntArray): Double {
            var s = 0L
            for (i in a.indices) s += abs(a[i] - b[i])
            return s.toDouble() / a.size
        }

        fun mean(g: IntArray): Double = g.sum().toDouble() / g.size

        fun spread(g: IntArray): Double {
            val m = mean(g)
            var s = 0.0
            for (v in g) s += (v - m) * (v - m)
            return sqrt(s / g.size)
        }
    }
}

/** Averages a camera luma plane (Y of YUV_420_888) into a small cols × rows grid of 0..255. */
object LumaGrid {
    fun downsample(plane: ByteArray, width: Int, height: Int, rowStride: Int, cols: Int = 16, rows: Int = 12): IntArray {
        require(width > 0 && height > 0 && rowStride >= width) { "bad image size" }
        val out = IntArray(cols * rows)
        val step = maxOf(1, minOf(width / cols, height / rows) / 4)
        for (r in 0 until rows) {
            val y0 = r * height / rows
            val y1 = (r + 1) * height / rows
            for (c in 0 until cols) {
                val x0 = c * width / cols
                val x1 = (c + 1) * width / cols
                var sum = 0L
                var n = 0
                var y = y0
                while (y < y1) {
                    val base = y * rowStride
                    var x = x0
                    while (x < x1) {
                        val idx = base + x
                        if (idx < plane.size) {
                            sum += plane[idx].toInt() and 0xFF
                            n++
                        }
                        x += step
                    }
                    y += step
                }
                out[r * cols + c] = if (n == 0) 0 else (sum / n).toInt()
            }
        }
        return out
    }
}

/** Fits the guide frame inside the camera view. */
object FrameGeometry {
    data class Box(val left: Float, val top: Float, val width: Float, val height: Float)

    fun fit(viewW: Float, viewH: Float, aspect: Double, maxWidthFrac: Float = 0.86f, maxHeightFrac: Float = 0.62f): Box {
        var w = viewW * maxWidthFrac
        var h = (w / aspect).toFloat()
        val maxH = viewH * maxHeightFrac
        if (h > maxH) {
            h = maxH
            w = (h * aspect).toFloat()
        }
        return Box((viewW - w) / 2f, (viewH - h) / 2f, w, h)
    }
}
