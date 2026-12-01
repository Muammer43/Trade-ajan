package com.quantforge.ultimate

import com.quantforge.ultimate.core.util.Fmt
import com.quantforge.ultimate.core.util.arr
import com.quantforge.ultimate.core.util.dbl
import com.quantforge.ultimate.core.util.int
import com.quantforge.ultimate.core.util.obj
import com.quantforge.ultimate.core.util.points
import com.quantforge.ultimate.core.util.str
import com.quantforge.ultimate.data.jsonOf
import com.quantforge.ultimate.data.remote.QfJson
import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class CoreUtilTest {
    private val o = QfJson.parseToJsonElement("""{"a":1.5,"b":"x","n":null,"c":{"d":3},"p":[[1,2],[3,4.5],["bad"]]}""") as JsonObject

    @Test fun jsonHelpersAreNullSafe() {
        assertEquals(1.5, o.dbl("a")!!, 1e-9)
        assertEquals("x", o.str("b"))
        assertNull(o.dbl("n"))
        assertNull(o.str("missing"))
        assertEquals(3, o.obj("c").int("d"))
        assertEquals(listOf(1.0 to 2.0, 3.0 to 4.5), o.arr("p").points())
        assertEquals(0, o.arr("nope").size)
    }

    @Test fun formattersNeverInventValues() {
        assertEquals("—", Fmt.money(null))
        assertEquals("1,234.50 $", Fmt.money(1234.5))
        assertEquals("+1.50%", Fmt.signedPct(1.5))
        assertEquals("2.50%", Fmt.pctFraction(0.025))
        assertEquals("1.08912", Fmt.price(1.08912))
        assertEquals("3,649.57", Fmt.price(3649.568))
        assertEquals("+0.250R", Fmt.r(0.25))
        assertEquals("Doğrulandı", Fmt.status("validated"))
        assertEquals("Yüksek volatilite", Fmt.regime("high_volatility"))
    }

    @Test fun jsonBuilderHandlesNestedValues() {
        val j = jsonOf("x" to 1, "l" to listOf("a", "b"), "m" to mapOf("k" to true), "n" to null)
        assertEquals("""{"x":1,"l":["a","b"],"m":{"k":true},"n":null}""", j.toString())
    }
}
